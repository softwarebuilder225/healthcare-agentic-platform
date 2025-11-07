import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete, update
from fastapi import HTTPException


from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBaseAgentResults, KnowledgeBase

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteKnowledgeBaseForm(BaseModel):
    """Request model for soft deleting or permanently deleting knowledge base entry"""
    knowledge_base_id   : int = Field(..., description="Knowledge base ID to delete")
    protocol_id         : int = Field(..., description="Protocol ID for access validation")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")
    permanent_delete    : bool = Field(False, description="If True, permanently delete; if False, soft delete (set is_active=False)")

    model_config = {
        "json_schema_extra": {
            "example": {
                "knowledge_base_id": 123,
                "protocol_id": 2,
                "user_id": 1,
                "org_id": 1,
                "permanent_delete": False
            }
        }
    }


class DeleteKnowledgeBaseResponse(BaseModel):
    """Response model for knowledge base deletion operation"""
    knowledge_base_id   : int
    protocol_id         : int
    title               : Optional[str] = None
    source_url          : Optional[str] = None
    was_active          : bool
    is_now_active       : bool


async def handler(form: DeleteKnowledgeBaseForm, db: DBSession):
    try:
        
        # Fetch knowledge base entry with protocol validation in one query
        kb_query = (
            select(KnowledgeBase, MyProtocol.id)
            .join(MyProtocol, KnowledgeBase.protocol_id == MyProtocol.id)
            .where(
                KnowledgeBase.id == form.knowledge_base_id,
                KnowledgeBase.protocol_id == form.protocol_id,
                MyProtocol.org_id == form.org_id
            )
        )
        
        result = await db.execute(kb_query)
        row = result.first()
        
        if not row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Knowledge base entry not found or access denied",
                data=None
            )
        
        knowledge_base = row[0]
        source_url = knowledge_base.source_url
        title = knowledge_base.title
        was_active = knowledge_base.is_active
        
        if form.permanent_delete:
            # Permanently delete: remove from KnowledgeBase and mark agent results as not in KB
            
            # Update KnowledgeBaseAgentResults to mark as not in KB
            await db.execute(
                update(KnowledgeBaseAgentResults)
                .where(
                    KnowledgeBaseAgentResults.protocol_id == form.protocol_id,
                    KnowledgeBaseAgentResults.url == source_url
                )
                .values(in_kb=False)
            )
            
            # Delete from KnowledgeBase
            await db.execute(
                delete(KnowledgeBase).where(
                    KnowledgeBase.id == form.knowledge_base_id,
                    KnowledgeBase.protocol_id == form.protocol_id
                )
            )
            
            await db.commit()
            logger.info(f"Successfully permanently deleted knowledge base entry {form.knowledge_base_id}")
            
            response_data = DeleteKnowledgeBaseResponse(
                knowledge_base_id=form.knowledge_base_id,
                protocol_id=form.protocol_id,
                title=title,
                source_url=source_url,
                was_active=was_active,
                is_now_active=False
            )
            
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="Knowledge base entry permanently deleted successfully",
                data=response_data.model_dump()
            )
        else:
            # Soft delete: update is_active and in_kb flags using bulk updates            
            await db.execute(
                update(KnowledgeBase)
                .where(
                    KnowledgeBase.id == form.knowledge_base_id,
                    KnowledgeBase.protocol_id == form.protocol_id
                )
                .values(is_active=False)
            )
            
            # Update KnowledgeBaseAgentResults
            await db.execute(
                update(KnowledgeBaseAgentResults)
                .where(
                    KnowledgeBaseAgentResults.protocol_id == form.protocol_id,
                    KnowledgeBaseAgentResults.url == source_url
                )
                .values(in_kb=False)
            )
            
            await db.commit()
            logger.info(f"Successfully deactivated knowledge base entry {form.knowledge_base_id}")
            
            response_data = DeleteKnowledgeBaseResponse(
                knowledge_base_id=form.knowledge_base_id,
                protocol_id=form.protocol_id,
                title=title,
                source_url=source_url,
                was_active=was_active,
                is_now_active=False
            )
            
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="Knowledge base entry deleted successfully",
                data=response_data.model_dump()
            )
        
    except Exception as e:
        logger.error(f"Error deleting knowledge base: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail="Internal Server Error while deleting knowledge base")


if __name__ == "__main__":
    import os
    from common.utils.utils_test import test_handler
    
    os.environ['TYPE'] = 'website'
    os.environ['STAGE'] = 'dev'
    
    request = DeleteKnowledgeBaseForm(
        knowledge_base_id=1,
        protocol_id=1,
        user_id=43,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)