import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBase

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateKnowledgeBaseForm(BaseModel):
    """Request model for updating knowledge base entry tags and notes"""
    knowledge_base_id   : int = Field(..., description="Knowledge base ID to update")
    protocol_id         : int = Field(..., description="Protocol ID for access validation")
    
    tags                : Optional[List[str]] = Field(None, description="Tags to update")
    notes               : Optional[str] = Field(None, description="Notes to update")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "knowledge_base_id": 123,
                "protocol_id": 2,
                "tags": ["cardiology", "diabetes", "clinical-trial"],
                "notes": "Updated with additional research context and findings",
                "user_id": 1,
                "org_id": 1
            }
        }
    }


async def handler(form: UpdateKnowledgeBaseForm, db: DBSession):
    try:
        logger.info(f"Updating knowledge base {form.knowledge_base_id} for protocol {form.protocol_id}")
        
        # First verify protocol exists and belongs to organization
        # protocol_query = select(MyProtocol).where(
        #     MyProtocol.id == form.protocol_id,
        #     MyProtocol.org_id == form.org_id
        # )
        # protocol_result = await db.execute(protocol_query)
        # protocol = protocol_result.scalar_one_or_none()
        
        # if not protocol:
        #     return StandardResponse(
        #         status=ResponseStatus.ERROR,
        #         message="Protocol not found or access denied",
        #         data=None
        #     )
        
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
        
        # Track what fields are being updated
        updated_fields = []
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            knowledge_base.tags = list(set(form.tags)) if form.tags else []
            updated_fields.append("tags")
            logger.info(f"Updated tags to: {knowledge_base.tags}")
        
        # Update notes if provided
        if form.notes is not None:
            knowledge_base.notes = form.notes
            updated_fields.append("notes")
            logger.info(f"Updated notes for knowledge base {form.knowledge_base_id}")
        
        # Check if any updates were provided
        if not updated_fields:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No updates provided. Please specify tags or notes to update.",
                data=None
            )
        
        # Commit changes
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Knowledge base entry updated successfully. Updated: {', '.join(updated_fields)}",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating knowledge base: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail="Internal Server Error while updating knowledge base")


if __name__ == "__main__":
    import os
    from common.utils.utils_test import test_handler
    
    os.environ['TYPE'] = 'portal'
    os.environ['STAGE'] = 'dev'
    
    request = UpdateKnowledgeBaseForm(
        knowledge_base_id=101,
        protocol_id=1,
        tags=["sglt2-inhibitors"],
        notes="Updated with comprehensive analysis of SGLT2 inhibitor cardiovascular outcomes. Key findings from multiple RCTs included.",
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)