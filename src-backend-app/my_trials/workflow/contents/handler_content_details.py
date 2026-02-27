import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, desc, func

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection
# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStageInstance and WorkflowStage
from common.sqlalchemy_models.my_trials._main.approval import SectionContentVersion  # , WorkflowStageInstance, WorkflowStage
from common. sqlalchemy_models.my_trials._main.enum import ContentVersionStatus, WorkflowStageType

logger = logging.getLogger(__name__)


class GetContentForm(BaseModel):
    """Get content details for a section - either specific version or current"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    content_version_id  : Optional[int] = Field(None, description="Optional: Specific content version ID to retrieve. If not provided, returns current version.")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "description": "Get current content",
                    "value": {
                        "user_id": 1,
                        "org_id": 1,
                        "deliverable_id": 4,
                        "section_id": 1
                    }
                },
                {
                    "description": "Get specific content version",
                    "value": {
                        "user_id": 1,
                        "org_id": 1,
                        "deliverable_id": 4,
                        "section_id": 1,
                        "content_version_id": 5
                    }
                }
            ]
        }
    }


class ContentResponse(BaseModel):
    """Response model for content details"""
    id: int
    section_id: int
    deliverable_id: int
    version_number: float
    version_name: Optional[str] = None
    content: str
    is_current: bool
    status: str
    is_locked: bool
    can_edit: bool
    locked_by: Optional[int] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


async def _validate_deliverable_section(db: DBSession, org_id: int, deliverable_id: int, section_id: int):
    """Validate that deliverable and section exist and belong to organization"""
    deliverable_query = select(MyTrialDeliverable).where(
        MyTrialDeliverable.id == deliverable_id,
        MyTrialDeliverable.org_id == org_id
    )
    deliverable_result = await db.execute(deliverable_query)
    deliverable = deliverable_result.scalar_one_or_none()
    
    if not deliverable:
        return None, None, "Deliverable not found or access denied"
    
    section_query = select(SectionList).where(
        SectionList.id == section_id,
        SectionList.deliverable_id == deliverable_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return deliverable, None, "Section not found or access denied"
    
    return deliverable, section, None


async def _get_specific_content_version(db: DBSession, content_version_id: int, section_id: int):
    """Get a specific content version by ID and validate it belongs to the section"""
    version_query = select(SectionContentVersion).where(
        and_(
            SectionContentVersion.id == content_version_id,
            SectionContentVersion.section_id == section_id
        )
    )
    version_result = await db.execute(version_query)
    version = version_result.scalar_one_or_none()
    
    if not version:
        return None, f"Content version with ID {content_version_id} not found or does not belong to this section"
    
    return version, None


async def _get_current_content_version(db: DBSession, section_id: int):
    """Get the current content version for a section"""
    current_version_query = select(SectionContentVersion).where(
        and_(
            SectionContentVersion.section_id == section_id,
            SectionContentVersion.is_current == True
        )
    ).order_by(desc(SectionContentVersion.version_number)).limit(1)

    current_version_result = await db.execute(current_version_query)
    current_version = current_version_result.scalar_one_or_none()

    return current_version

async def _create_initial_content_version(db: DBSession, deliverable_id: int, section_id: int):
    """Create initial content version if none exists"""
    try:
        new_content_version = SectionContentVersion(
            section_id=section_id,
            version_number=1.0,
            version_name="Initial Draft",
            content="",  # Empty content initially
            is_current=True,
            status=ContentVersionStatus.DRAFT,
            is_locked=False,
            locked_by=None
        )
        
        db.add(new_content_version)
        await db.flush()  # To get the ID
        await db.refresh(new_content_version)

        # Update workflow stage instance to set author stage as current (only if no current stage exists)
        try:
            # First check if there's already a current stage
            current_stage_query = select(WorkflowStageInstance).where(
                WorkflowStageInstance.deliverable_id == deliverable_id,
                WorkflowStageInstance.section_id == section_id,
                WorkflowStageInstance.is_current == True
            )
            
            current_stage_result = await db.execute(current_stage_query)
            existing_current_stage = current_stage_result.scalar_one_or_none()
            
            if not existing_current_stage:
                # No current stage exists, so set author stage as current
                author_stage_query = select(WorkflowStageInstance).join(
                    WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
                ).where(
                    WorkflowStageInstance.deliverable_id == deliverable_id,
                    WorkflowStageInstance.section_id == section_id,
                    WorkflowStage.stage_type == WorkflowStageType.AUTHOR
                )
                
                author_stage_result = await db.execute(author_stage_query)
                author_stage_instance = author_stage_result.scalar_one_or_none()
                
                if author_stage_instance:
                    # Set the author stage as current
                    author_stage_instance.is_current = True
                    logger.info(f"Set author workflow stage as current for section {section_id}")
                else:
                    logger.warning(f"No author workflow stage found for section {section_id}")
            else:
                logger.info(f"Current stage already exists for section {section_id}, keeping existing stage")

        except Exception as workflow_error:
            logger.error(f"Error updating workflow stage instance: {str(workflow_error)}")

        return new_content_version, None
    
    except Exception as e:
        logger.error(f"Error creating initial content version: {str(e)}")
        return None, f"Error creating initial content version: {str(e)}"

async def _check_user_can_edit(db: DBSession, user_id: int, deliverable_id: int, section_id: int, content_version: SectionContentVersion):
    """
    Check if user can edit based on workflow stage and locking status
    
    Rules:
    - If content is locked:
      - can_edit = True if user_id == locked_by
      - can_edit = False if user_id != locked_by
    - If content is not locked:
      - can_edit = True if user is in current stage member_ids AND stage is_editable = True
      - can_edit = False otherwise
    """
    
    # If content is locked
    if content_version.is_locked:
        # User can edit only if they are the one who locked it
        return content_version.locked_by == user_id
    
    # If content is not locked, check workflow stage permissions
    current_stage_query = select(WorkflowStageInstance).where(
        and_(
            WorkflowStageInstance.deliverable_id == deliverable_id,
            WorkflowStageInstance.section_id == section_id,
            WorkflowStageInstance.is_current == True
        )
    )
    
    current_stage_result = await db.execute(current_stage_query)
    current_stage = current_stage_result.scalar_one_or_none()
    
    if not current_stage:
        # No current stage found, default to not editable
        logger.warning(f"No current workflow stage found for section {section_id}")
        return False
    
    # Check if stage is editable and user is in member_ids
    if not current_stage.is_editable:
        logger.debug(f"Current stage for section {section_id} is not editable")
        return False
    
    if user_id not in (current_stage.member_ids or []):
        logger.debug(f"User {user_id} is not in current stage member_ids for section {section_id}")
        return False
    
    return True

def _format_content_response(content_version: SectionContentVersion, deliverable_id: int, can_edit: bool) -> ContentResponse:
    """Format content version data into response model"""
    # Handle optional timestamp fields
    created_at_str = None
    updated_at_str = None
    
    if hasattr(content_version, 'created_at') and content_version.created_at:
        created_at_str = content_version.created_at.isoformat()
    if hasattr(content_version, 'updated_at') and content_version.updated_at:
        updated_at_str = content_version.updated_at.isoformat()

    return ContentResponse(
        id=content_version.id,
        section_id=content_version.section_id,
        deliverable_id=deliverable_id,
        version_number=content_version.version_number,
        version_name=content_version.version_name,
        content=content_version.content,
        is_current=content_version.is_current,
        status=content_version.status.value,
        is_locked=content_version.is_locked,
        locked_by=content_version.locked_by,
        can_edit=can_edit,
        created_at=created_at_str,
        updated_at=updated_at_str
    )


async def handler(form: GetContentForm, db: DBSession):
    """
    Get content details for a section
    - If content_version_id is provided: retrieve that specific version
    - If content_version_id is not provided: retrieve the current version
    - Creates initial content if none exists
    - Determines edit permissions based on workflow and locking rules
    """
    try:
        # Validate deliverable and section
        deliverable, section, error = await _validate_deliverable_section(
            db, form.org_id, form.deliverable_id, form.section_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        # Determine which content version to retrieve
        if form.content_version_id:
            # Get specific content version
            logger.info(f"Retrieving specific content version {form.content_version_id} for section {form.section_id}")
            
            content_version, error = await _get_specific_content_version(
                db, form.content_version_id, form.section_id
            )
            if error:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=error,
                    data=None
                )
            
            message = f"Content version {form.content_version_id} retrieved successfully"
            
        else:
            # Get current content version
            logger.info(f"Retrieving current content version for section {form.section_id}")
            
            content_version = await _get_current_content_version(db, form.section_id)
            
            if not content_version:
                # No current content exists, create initial version
                logger.info(f"No current content found for section {form.section_id}, creating initial version")
                
                content_version, error = await _create_initial_content_version(db, form.deliverable_id, form.section_id)
                if error:
                    return StandardResponse(
                        status=ResponseStatus.ERROR,
                        message=error,
                        data=None
                    )
                
                # Commit the new content version
                await db.commit()
                message = "Initial content created and retrieved successfully"
            else:
                message = "Current content retrieved successfully"

            
        # Check if user can edit based on locking and workflow rules
        can_edit = await _check_user_can_edit(db, form.user_id, form.deliverable_id, form.section_id, content_version)

        # Format response
        response = _format_content_response(content_version, form.deliverable_id, can_edit)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
    
    except Exception as e:
        logger.error(f"Error retrieving content: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving content: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test 1: Get current content
    print("=== Test 1: Get Current Content ===")
    current_content_request = GetContentForm(
        user_id=1,
        org_id=1,
        deliverable_id=2,
        section_id=14
    )
    result = test_handler(handler, current_content_request, stage='dev')
    print("Current content result:", result)
    
    # Test 2: Get specific content version
    # print("\n=== Test 2: Get Specific Content Version ===")
    # specific_content_request = GetContentForm(
    #     user_id=1,
    #     org_id=1,
    #     deliverable_id=2,
    #     section_id=10,
    #     content_version_id=6
    # )
    # result = test_handler(handler, specific_content_request, stage='dev')
    # print("Specific content result:", result)