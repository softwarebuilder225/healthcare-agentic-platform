import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable
from common.sqlalchemy_models.my_trials._agent.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseResearchAgent
)
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub
from common.sqlalchemy_models.my_trials._agent.ctgov_embeddings import CtgovContent

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateKnowledgeBaseForm(BaseModel):
    """Request model for updating knowledge base entry tags and notes"""
    knowledge_base_id   : int = Field(..., description="Knowledge base ID to update")
    deliverable_id         : int = Field(..., description="Protocol ID for access validation")
    
    tags                : Optional[List[str]] = Field(None, description="Tags to update")
    notes               : Optional[str] = Field(None, description="Notes to update")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "knowledge_base_id": 123,
                "deliverable_id": 2,
                "tags": ["cardiology", "diabetes", "clinical-trial"],
                "notes": "Updated with additional research context and findings",
                "user_id": 1,
                "org_id": 1
            }
        }
    }


async def handler(form: UpdateKnowledgeBaseForm, db: DBSession):
    try:
        logger.info(f"Updating knowledge base {form.knowledge_base_id} for protocol {form.deliverable_id}")
        
        # Fetch knowledge base entry with protocol validation in one query
        kb_query = (
            select(KnowledgeBase, MyTrialDeliverable.id)
            .join(MyTrialDeliverable, KnowledgeBase.deliverable_id == MyTrialDeliverable.id)
            .where(
                KnowledgeBase.id == form.knowledge_base_id,
                KnowledgeBase.deliverable_id == form.deliverable_id,
                MyTrialDeliverable.org_id == form.org_id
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
    
    os.environ['STAGE'] = 'dev'
    
    request = UpdateKnowledgeBaseForm(
        knowledge_base_id=1,
        deliverable_id=1,
        tags=["sglt2-inhibitors"],
        notes="Updated with comprehensive analysis of SGLT2 inhibitor cardiovascular outcomes. Key findings from multiple RCTs included.",
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)