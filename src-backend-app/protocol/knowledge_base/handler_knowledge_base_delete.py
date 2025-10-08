import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBaseAgentResults, KnowledgeBase

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteKnowledgeBaseForm(BaseModel):
    """Request model for soft deleting knowledge base entry"""
    knowledge_base_id   : int = Field(..., description="Knowledge base ID to delete")
    protocol_id         : int = Field(..., description="Protocol ID for access validation")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "knowledge_base_id": 123,
                "protocol_id": 2,
                "user_id": 1,
                "org_id": 1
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
        logger.info(f"Soft deleting knowledge base {form.knowledge_base_id} for protocol {form.protocol_id}")
        
        # First verify protocol exists and belongs to organization
        protocol_query = select(MyProtocol).where(
            MyProtocol.id == form.protocol_id,
            MyProtocol.org_id == form.org_id
        )
        protocol_result = await db.execute(protocol_query)
        protocol = protocol_result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        # Find the knowledge base entry by ID and protocol_id
        kb_query = select(KnowledgeBase).where(
            KnowledgeBase.id == form.knowledge_base_id,
            KnowledgeBase.protocol_id == form.protocol_id
        )
        
        result = await db.execute(kb_query)
        knowledge_base = result.scalar_one_or_none()


        if not knowledge_base:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Knowledge base entry not found or access denied",
                data=None
            )

        # Check if already deactivated
        was_active = knowledge_base.is_active
        if not was_active:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Knowledge base entry is already inactive",
                data=None
            )
        kbar_query = select(KnowledgeBaseAgentResults).where(
            KnowledgeBaseAgentResults.protocol_id == form.protocol_id,
            KnowledgeBaseAgentResults.url == knowledge_base.source_url
        )

        result = await db.execute(kbar_query)
        knowledge_base_agent_results = result.scalars().all()
        # Soft delete by setting is_active to False

        knowledge_base.is_active = False
        for result in knowledge_base_agent_results:
            result.in_kb = False
        
        # Commit changes
        await db.commit()

        logger.info(f"Successfully deleted(deactivated) knowledge base entry {form.knowledge_base_id}")

        # Create response data
        response_data = DeleteKnowledgeBaseResponse(
            knowledge_base_id=form.knowledge_base_id,
            protocol_id=form.protocol_id,
            title=knowledge_base.title,
            source_url=knowledge_base.source_url,
            was_active=was_active,
            is_now_active=False
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Knowledge base entry deleted successfully",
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
        knowledge_base_id=40,
        protocol_id=1,
        user_id=43,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)