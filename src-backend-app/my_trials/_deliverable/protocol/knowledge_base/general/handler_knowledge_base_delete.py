import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete, update
from fastapi import HTTPException


from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseResearchAgent,
    KnowledgeBasePrivateDataSources,
    KnowledgeBaseResearchAgentResults
)
from common.sqlalchemy_models.ctgov import CtgovContent

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteKnowledgeBaseForm(BaseModel):
    """Request model for soft deleting or permanently deleting knowledge base entry"""
    knowledge_base_id   : int = Field(..., description="Knowledge base ID to delete")
    deliverable_id         : int = Field(..., description="Protocol ID for access validation")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")
    permanent_delete    : bool = Field(False, description="If True, permanently delete; if False, soft delete (set is_active=False)")

    model_config = {
        "json_schema_extra": {
            "example": {
                "knowledge_base_id": 123,
                "deliverable_id": 2,
                "user_id": 1,
                "org_id": 1,
                "permanent_delete": False
            }
        }
    }


class DeleteKnowledgeBaseResponse(BaseModel):
    """Response model for knowledge base deletion operation"""
    knowledge_base_id   : int
    deliverable_id         : int
    title               : Optional[str] = None
    source_url          : Optional[str] = None
    was_active          : bool
    is_now_active       : bool


async def handler(form: DeleteKnowledgeBaseForm, db: DBSession):
    try:
        
        # Fetch knowledge base entry with content details for logging
        kb_query = (
            select(
                KnowledgeBase,
                MyTrialsDeliverables.id,
                KnowledgeBaseResearchAgent.title.label('research_title'),
                KnowledgeBaseResearchAgent.source_url.label('research_url'),
                CtgovContent.trial_title.label('ctgov_trial_title'),
                CtgovContent.nct_id,
                KnowledgeBasePrivateDataSources.title.label('private_title'),
                KnowledgeBasePrivateDataSources.s3_url
            )
            .join(MyTrialsDeliverables, KnowledgeBase.deliverable_id == MyTrialsDeliverables.id)
            .outerjoin(KnowledgeBaseResearchAgent, KnowledgeBase.kb_research_agent_id == KnowledgeBaseResearchAgent.id)
            .outerjoin(CtgovContent, KnowledgeBase.ctgov_content_id == CtgovContent.id)
            .outerjoin(KnowledgeBasePrivateDataSources, KnowledgeBase.kb_private_data_sources_id == KnowledgeBasePrivateDataSources.id)
            .where(
                KnowledgeBase.id == form.knowledge_base_id,
                KnowledgeBase.deliverable_id == form.deliverable_id,
                MyTrialsDeliverables.org_id == form.org_id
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
        research_title = row[2]
        research_url = row[3]
        ctgov_trial_title = row[4]
        nct_id = row[5]
        private_title = row[6]
        s3_url = row[7]
        
        # Determine title and URL based on content type
        if knowledge_base.kb_research_agent_id:
            title = research_title
            source_url = research_url
        elif knowledge_base.ctgov_content_id:
            title = ctgov_trial_title
            source_url = None
        elif knowledge_base.kb_private_data_sources_id:
            title = private_title
            source_url = s3_url
        else:
            title = "Unknown"
            source_url = None
        
        was_active = knowledge_base.is_active
        
        if form.permanent_delete:
            # Permanently delete: remove from KnowledgeBase
            # Note: For research agent results, we need to update the in_kb flag
            
            if knowledge_base.kb_research_agent_id and research_url:
                # Update KnowledgeBaseResearchAgentResults to mark as not in KB
                await db.execute(
                    update(KnowledgeBaseResearchAgentResults)
                    .where(
                        KnowledgeBaseResearchAgentResults.deliverable_id == form.deliverable_id,
                        KnowledgeBaseResearchAgentResults.url == research_url
                    )
                    .values(in_kb=False)
                )
            
            # Delete from KnowledgeBase (content tables are NOT deleted as they're shared)
            await db.execute(
                delete(KnowledgeBase).where(
                    KnowledgeBase.id == form.knowledge_base_id,
                    KnowledgeBase.deliverable_id == form.deliverable_id
                )
            )
            
            await db.commit()
            logger.info(f"Successfully permanently deleted knowledge base entry {form.knowledge_base_id}")
            
            response_data = DeleteKnowledgeBaseResponse(
                knowledge_base_id=form.knowledge_base_id,
                deliverable_id=form.deliverable_id,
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
            # Soft delete: update is_active flag           
            await db.execute(
                update(KnowledgeBase)
                .where(
                    KnowledgeBase.id == form.knowledge_base_id,
                    KnowledgeBase.deliverable_id == form.deliverable_id
                )
                .values(is_active=False)
            )
            
            if knowledge_base.kb_research_agent_id and research_url:
                # Update KnowledgeBaseResearchAgentResults
                await db.execute(
                    update(KnowledgeBaseResearchAgentResults)
                    .where(
                        KnowledgeBaseResearchAgentResults.deliverable_id == form.deliverable_id,
                        KnowledgeBaseResearchAgentResults.url == research_url
                    )
                    .values(in_kb=False)
                )
            
            await db.commit()
            logger.info(f"Successfully deactivated knowledge base entry {form.knowledge_base_id}")
            
            response_data = DeleteKnowledgeBaseResponse(
                knowledge_base_id=form.knowledge_base_id,
                deliverable_id=form.deliverable_id,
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
        deliverable_id=1,
        user_id=43,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)