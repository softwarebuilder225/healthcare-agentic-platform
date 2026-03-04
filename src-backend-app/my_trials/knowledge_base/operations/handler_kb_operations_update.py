import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.knowledge_base import KnowledgeBaseAssociations
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateKnowledgeBaseForm(BaseModel):
    """Form for updating knowledge base association metadata (tags and notes)."""
    user_id: Optional[int] = Field(None, description="ID of user making the request")
    org_id: Optional[int] = Field(None, description="Organization ID")
    trial_id: int = Field(..., description="Trial ID (REQUIRED)")
    kb_id: int = Field(..., description="Knowledge Base ID to update")
    module_id: Optional[int] = Field(None, description="Module ID (if module-level)")
    deliverable_id: Optional[int] = Field(None, description="Deliverable ID (if deliverable-level)")
    section_id: Optional[int] = Field(None, description="Section ID (if section-level)")
    tags: Optional[List[str]] = Field(None, description="Tags to set (replaces existing)")
    notes: Optional[str] = Field(None, description="Notes to set (replaces existing)")
    is_kitsa_admin: bool = Field(False, description="Whether user is Kitsa admin")


async def handler(form: UpdateKnowledgeBaseForm, db: DBSession) -> StandardResponse:
    """
    Update tags and/or notes for a knowledge base association.
    
    This updates metadata at the association level (hierarchy-specific tags/notes).
    The actual KB content remains unchanged.
    
    Permission required: MEMBER access to the hierarchy level where the association exists.
    
    Args:
        form: UpdateKnowledgeBaseForm with association details and new metadata
        db: Database session
        
    Returns:
        StandardResponse indicating success or failure
    """
    try:
        # Validate that at least tags or notes is provided
        if form.tags is None and form.notes is None:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="At least one of 'tags' or 'notes' must be provided for update",
                data=None
            )
        
        # Build query to find the association based on hierarchy
        query = select(KnowledgeBaseAssociations).where(
            KnowledgeBaseAssociations.knowledge_base_id == form.kb_id,
            KnowledgeBaseAssociations.trial_id == form.trial_id
        )
        
        # Add hierarchy filters based on what's provided
        if form.section_id:
            query = query.where(
                KnowledgeBaseAssociations.section_id == form.section_id,
                KnowledgeBaseAssociations.deliverable_id == form.deliverable_id,
                KnowledgeBaseAssociations.module_id == form.module_id
            )
        elif form.deliverable_id:
            query = query.where(
                KnowledgeBaseAssociations.deliverable_id == form.deliverable_id,
                KnowledgeBaseAssociations.module_id == form.module_id,
                KnowledgeBaseAssociations.section_id.is_(None)
            )
        elif form.module_id:
            query = query.where(
                KnowledgeBaseAssociations.module_id == form.module_id,
                KnowledgeBaseAssociations.deliverable_id.is_(None),
                KnowledgeBaseAssociations.section_id.is_(None)
            )
        else:
            # Trial-level: no module/deliverable/section
            query = query.where(
                KnowledgeBaseAssociations.module_id.is_(None),
                KnowledgeBaseAssociations.deliverable_id.is_(None),
                KnowledgeBaseAssociations.section_id.is_(None)
            )
        
        result = await db.execute(query)
        association = result.scalar_one_or_none()
        
        if not association:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Knowledge base association not found",
                data=None
            )
        
        # Check permissions (unless Kitsa admin)
        if not form.is_kitsa_admin:
            checker = PermissionChecker(db)
            
            # Check permission at the appropriate hierarchy level
            has_access = False
            access_level = AccessLevel.NONE
            
            if association.section_id:
                # Section-level association
                has_access, access_level = await checker.check_section_access(
                    user_id=form.user_id,
                    org_id=form.org_id,
                    trial_id=form.trial_id,
                    module_id=association.module_id,
                    deliverable_id=association.deliverable_id,
                    section_id=association.section_id,
                    required_level=AccessLevel.MEMBER
                )
            elif association.deliverable_id:
                # Deliverable-level association
                has_access, access_level = await checker.check_deliverable_access(
                    user_id=form.user_id,
                    org_id=form.org_id,
                    trial_id=form.trial_id,
                    deliverable_id=association.deliverable_id,
                    required_level=AccessLevel.MEMBER
                )
            elif association.module_id:
                # Module-level association
                has_access, access_level = await checker.check_module_access(
                    user_id=form.user_id,
                    org_id=form.org_id,
                    trial_id=form.trial_id,
                    module_id=association.module_id,
                    required_level=AccessLevel.MEMBER
                )
            else:
                # Trial-level association
                has_access, access_level = await checker.check_trial_access(
                    user_id=form.user_id,
                    org_id=form.org_id,
                    trial_id=form.trial_id,
                    required_level=AccessLevel.MEMBER
                )
            
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Insufficient permissions to update this knowledge base entry. Required: MEMBER, Current: {access_level.value}",
                    data=None
                )
        
        # Update tags and/or notes
        if form.tags is not None:
            association.tags = form.tags
        if form.notes is not None:
            association.notes = form.notes
        
        await db.commit()
        await db.refresh(association)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Knowledge base association updated successfully",
            data={
                "association_id": association.id,
                "kb_id": form.kb_id,
                "tags": association.tags,
                "notes": association.notes
            }
        )
        
    except Exception as e:
        logger.error(f"Error updating knowledge base association: {e}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating knowledge base association: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Test update knowledge base association (section-level)
    request = UpdateKnowledgeBaseForm(
        user_id=1,
        org_id=1,
        trial_id=1,
        kb_id=456,
        module_id=10,
        deliverable_id=20,
        section_id=30,
        tags=["oncology", "phase-3", "updated"],
        notes="Updated notes for this KB entry",
        is_kitsa_admin=False
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print("Update knowledge base result:", result)
