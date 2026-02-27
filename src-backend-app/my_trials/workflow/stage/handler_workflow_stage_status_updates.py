import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, or_, func, desc
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialSection, MyTrialStage
from common.sqlalchemy_models.my_trials._main.approval import (
    SectionContentVersion, 
    SectionEventLog,
    SectionCommentAnchor,
    SectionContentComment
)
from common.sqlalchemy_models.my_trials._main.enum import (
    ContentVersionStatus, 
    WorkflowStatus,
    WorkflowStageType,
    WorkflowType,
    SectionStatus,
    CommentType,
    AccessLevel
)
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# Request Models
class WorkflowActionData(BaseModel):
    """Structure for workflow action data"""
    stage_id            : int = Field(..., description="Target stage ID")
    stage_name          : str = Field(..., description="Target stage name")
    label               : str = Field(..., description="Action label")


class WorkflowStatusUpdateForm(BaseModel):
    """Single form to handle all workflow status updates"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID")
    workflow_action     : Dict[str, WorkflowActionData] = Field(..., description="Workflow action object")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    comments            : Optional[str] = Field(None, description="Optional comments")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "deliverable_id": 4,
                "section_id": 1,
                "content_version_id": 1,
                "user_id": 123,
                "workflow_action": {
                    "forward_stage": {
                        "stage_id": 2,
                        "stage_name": "Review",
                        "label": "Send for Review"
                    }
                },
                "comments": "Initial submission for review"
            }
        }
    }


# Helper Functions
async def _validate_deliverable_section(db: DBSession, org_id: int, deliverable_id: int, section_id: int):
    """Validate that deliverable and section exist"""
    deliverable_query = select(MyTrialDeliverable).where(
        MyTrialDeliverable.id == deliverable_id
    )
    deliverable_result = await db.execute(deliverable_query)
    deliverable = deliverable_result.scalar_one_or_none()
    
    if not deliverable:
        return None, None, "Deliverable not found or access denied"
    
    section_query = select(MyTrialSection).where(
        MyTrialSection.id == section_id,
        MyTrialSection.deliverable_id == deliverable_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return deliverable, None, "Deliverable section not found or access denied"
    
    return deliverable, section, None


async def _validate_content_version(db: DBSession, content_version_id: int, section_id: int):
    """Get and validate content version"""
    version_query = select(SectionContentVersion).where(
        SectionContentVersion.id == content_version_id,
        SectionContentVersion.section_id == section_id
    )
    version_result = await db.execute(version_query)
    version = version_result.scalar_one_or_none()
    
    if not version:
        return None, "Content version not found"
    
    return version, None


async def _get_workflow_stage_by_id(db: DBSession, stage_id: int):
    """Get workflow stage by ID"""
    try:
        query = select(MyTrialStage).where(MyTrialStage.id == stage_id)
        result = await db.execute(query)
        stage = result.scalar_one_or_none()
        return stage
    except Exception as e:
        logger.error(f"Error getting workflow stage by ID {stage_id}: {str(e)}")
        return None


async def _get_current_workflow_stage(db: DBSession, section_id: int):
    """Get the current active workflow stage for a section"""
    try:
        query = select(MyTrialStage).where(
            and_(
                MyTrialStage.section_id == section_id,
                MyTrialStage.status == WorkflowStatus.IN_PROGRESS.value
            )
        )
        
        result = await db.execute(query)
        current_stage = result.scalar_one_or_none()
        
        return current_stage
        
    except Exception as e:
        logger.error(f"Error getting current workflow stage for section {section_id}: {str(e)}")
        return None


async def _create_new_content_version(
    db: DBSession, 
    current_version: SectionContentVersion,
    new_status: ContentVersionStatus,
    version_name: Optional[str] = None
) -> SectionContentVersion:
    """
    Create a new content version based on the current version
    
    Args:
        db: Database session
        current_version: Current content version to copy from
        new_status: Status for the new version
        version_name: Optional name for the new version
        
    Returns:
        New SectionContentVersion instance
    """
    try:
        # Set current version as not current
        current_version.is_current = False
        
        # Calculate new version number
        new_version_number = round(current_version.version_number + 0.1, 1)
        
        # Create new version
        new_version = SectionContentVersion(
            section_id=current_version.section_id,
            version_number=new_version_number,
            version_name=version_name or f"Version {new_version_number}",
            content=current_version.content,  # Copy content
            is_current=True,
            status=new_status,
            is_locked=False,
            locked_by=None
        )
        
        db.add(new_version)
        await db.flush()  # Get the ID
        
        logger.info(f"Created new content version {new_version.id} (v{new_version_number}) for section {current_version.section_id}")
        
        return new_version
        
    except Exception as e:
        logger.error(f"Error creating new content version: {str(e)}")
        raise


async def _copy_comment_anchors(
    db: DBSession,
    from_version_id: int,
    to_version_id: int
) -> int:
    """
    Copy comment anchors from one content version to another
    
    Args:
        db: Database session
        from_version_id: Source content version ID
        to_version_id: Target content version ID
        
    Returns:
        Number of anchors copied
    """
    try:
        # Get comment anchors from the source version, but only for comments (not feedback)
        source_anchors_query = select(SectionCommentAnchor).join(
            SectionContentComment, SectionCommentAnchor.comment_id == SectionContentComment.id
        ).where(
            and_(
                SectionCommentAnchor.content_version_id == from_version_id,
                SectionContentComment.comment_type == CommentType.COMMENT  # Only copy comment anchors, not feedback anchors
            )
        )

        result = await db.execute(source_anchors_query)
        source_anchors = result.scalars().all()
        
        copied_count = 0
        
        for anchor in source_anchors:
            # Create a new anchor for the new version
            new_anchor = SectionCommentAnchor(
                comment_id=anchor.comment_id,
                content_version_id=to_version_id,
                absolute_start=anchor.absolute_start,
                absolute_end=anchor.absolute_end,
                highlighted_text=anchor.highlighted_text,
                content_reference=anchor.content_reference,
                status=anchor.status,
                confidence_score=anchor.confidence_score,
                last_verified_at=datetime.now(timezone.utc),
                position_history=anchor.position_history
            )
            
            db.add(new_anchor)
            copied_count += 1
        
        logger.info(f"Copied {copied_count} comment anchors from version {from_version_id} to version {to_version_id}")
        
        return copied_count
        
    except Exception as e:
        logger.error(f"Error copying comment anchors: {str(e)}")
        return 0


async def _update_workflow_stage_current_status(
    db: DBSession,
    section_id: int,
    current_stage_id: int
):
    """
    Update status for workflow stages
    Set the specified stage as in_progress and all others accordingly
    
    Args:
        db: Database session
        section_id: Section ID
        current_stage_id: The stage ID to set as current (in_progress)
    """
    try:
        # Get all workflow stages for this section ordered by sequence
        query = select(MyTrialStage).where(
            MyTrialStage.section_id == section_id
        ).order_by(MyTrialStage.sequence_order)
        
        result = await db.execute(query)
        stages = result.scalars().all()
        
        current_stage_found = False
        for stage in stages:
            if stage.id == current_stage_id:
                stage.status = WorkflowStatus.IN_PROGRESS.value
                current_stage_found = True
            elif not current_stage_found:
                # Stages before current should be completed
                stage.status = WorkflowStatus.COMPLETED.value
            else:
                # Stages after current should be not_started
                stage.status = WorkflowStatus.NOT_STARTED.value

        logger.info(f"Updated workflow stage statuses for section {section_id}, current stage: {current_stage_id}")
        
    except Exception as e:
        logger.error(f"Error updating workflow stage status: {str(e)}")
        raise


async def _update_workflow_stage_instances(
    db: DBSession, 
    section_id: int, 
    stage_id: int,
    new_status: WorkflowStatus,
    user_id: Optional[int] = None,
    org_id: Optional[int] = None,
    set_as_current: bool = False
):
    """
    Update workflow stage for a specific stage
    
    Args:
        db: Database session
        section_id: Section ID
        stage_id: Stage ID to update
        new_status: New workflow status to set
        user_id: Optional - check if user has access before updating using PermissionChecker
        org_id: Optional - required if user_id is provided
        set_as_current: Whether to set this stage as the current stage
    """
    # Get the stage
    query = select(MyTrialStage).where(
        and_(
            MyTrialStage.section_id == section_id,
            MyTrialStage.id == stage_id
        )
    )
    
    result = await db.execute(query)
    stage = result.scalar_one_or_none()
    
    if not stage:
        return None
    
    # If user_id is provided, verify user has access to this stage using PermissionChecker
    if user_id and org_id:
        # Get section info for PermissionChecker
        section_query = select(MyTrialSection).where(MyTrialSection.id == section_id)
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if section:
            checker = PermissionChecker(db)
            has_access, _ = await checker.check_stage_access(
                user_id=user_id,
                org_id=org_id,
                trial_id=section.trial_id,
                section_id=section_id,
                stage_id=stage_id,
                required_level=AccessLevel.MEMBER
            )
            
            if not has_access:
                logger.warning(f"User {user_id} does not have access to stage {stage_id}")
                return None
    
    # Update stage status
    stage.status = new_status.value
    
    # Update current stage status if requested
    if set_as_current:
        await _update_workflow_stage_current_status(db, section_id, stage_id)

    return [stage]  # Return list for consistency with old API


async def _create_event_log(
    db: DBSession, 
    section_id: int, 
    content_version_id: int,
    action: str,
    user_id: int,
    from_stage_id: Optional[int] = None,
    to_stage_id: Optional[int] = None,
    from_status: Optional[WorkflowStatus] = None,
    to_status: Optional[WorkflowStatus] = None,
    comments: Optional[str] = None,
    action_metadata: Optional[dict] = None
):
    """Create workflow audit history entry"""
    log_entry = SectionEventLog(
        section_id=section_id,
        content_version_id=content_version_id,
        action=action,
        user_id=user_id,
        from_stage_id=from_stage_id,
        to_stage_id=to_stage_id,
        from_status=from_status,
        to_status=to_status,
        comments=comments,
        action_metadata=action_metadata
    )
    db.add(log_entry)
    return log_entry


async def _get_user_workflow_permissions(db: DBSession, user_id: int, org_id: int, section: MyTrialSection) -> Dict[str, Any]:
    """Get user's workflow stage assignments and available actions using PermissionChecker"""
    try:
        # Get current workflow stage
        current_stage = await _get_current_workflow_stage(db, section.id)
        
        if not current_stage:
            return {"error": "No current workflow stage found"}
        
        # Use PermissionChecker to validate stage access
        checker = PermissionChecker(db)
        has_access, access_level = await checker.check_stage_access(
            user_id=user_id,
            org_id=org_id,
            trial_id=section.trial_id,
            section_id=section.id,
            stage_id=current_stage.id,
            required_level=AccessLevel.MEMBER
        )
        
        if not has_access:
            return {"error": "User is not assigned to the current workflow stage"}
        
        # Get all stage permissions for this section using PermissionChecker
        stage_perms = await checker.get_section_stage_permissions(
            user_id=user_id,
            org_id=org_id,
            trial_id=section.trial_id,
            section_id=section.id
        )
        
        # Get stage details for stages user has access to
        stage_ids = list(stage_perms.keys())
        if stage_ids:
            user_stages_query = select(MyTrialStage).where(
                and_(
                    MyTrialStage.section_id == section.id,
                    MyTrialStage.id.in_(stage_ids)
                )
            )
            result = await db.execute(user_stages_query)
            user_stage_assignments = result.scalars().all()
        else:
            user_stage_assignments = []
        
        # Get available actions from current stage's workflow_actions
        available_actions = current_stage.workflow_actions or {}
        
        return {
            "current_stage": current_stage,
            "user_assignments": user_stage_assignments,
            "available_actions": available_actions,
            "user_in_current_stage": True,
            "access_level": access_level
        }
        
    except Exception as e:
        logger.error(f"Error getting user workflow permissions: {str(e)}")
        return {"error": str(e)}


def _determine_workflow_action_type(workflow_action: Dict[str, Any]) -> tuple:
    """Determine the type of workflow action and extract details"""
    if "forward_stage" in workflow_action.keys():
        return "forward_stage", workflow_action["forward_stage"]
    elif "backward_stage" in workflow_action.keys():
        return "backward_stage", workflow_action["backward_stage"]
    elif "current_stage" in workflow_action.keys():
        return "current_stage", workflow_action["current_stage"]
    else:
        return None, None


# Main Handler Function
async def handler(form: WorkflowStatusUpdateForm, db: DBSession):
    """Single handler for all workflow status updates with dynamic workflow actions"""
    try:
        # Validate Deliverable and Section
        deliverable, section, error = await _validate_deliverable_section(
            db, form.org_id, form.deliverable_id, form.section_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )
        
        # Validate Content Version
        content_version, error = await _validate_content_version(
            db, form.content_version_id, form.section_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )
        
        # Get user workflow permissions and validate
        user_permissions = await _get_user_workflow_permissions(db, form.user_id, form.org_id, section)
        if "error" in user_permissions:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=user_permissions["error"],
                data=None
            )
        
        current_stage = user_permissions["current_stage"]
        available_actions = user_permissions["available_actions"]
        
        # Determine workflow action type
        action_type, action_data = _determine_workflow_action_type(form.workflow_action)
        if not action_type:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Invalid workflow action format",
                data=None
            )

        # Validate that the requested action is available
        if action_type not in available_actions.keys():
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Action '{action_type}' is not available for current stage '{current_stage.stage_name}'",
                data=None
            )
        
        # Validate that the target stage ID matches what's defined in available actions
        expected_stage_id = available_actions[action_type].get("stage_id")
        if expected_stage_id != action_data.stage_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid target stage ID. Expected {expected_stage_id} but got {action_data.stage_id} for action '{action_type}'",
                data=None
            )
        
        # Get target stage
        target_stage = await _get_workflow_stage_by_id(db, action_data.stage_id)
        if not target_stage:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Target stage with ID {action_data.stage_id} not found",
                data=None
            )

        # Initialize variables for response
        new_content_version = None
        response_message = ""
        
        # Process action based on type
        if action_type == "forward_stage":
            # Create new content version
            new_content_version = await _create_new_content_version(
                db=db,
                current_version=content_version,
                new_status=ContentVersionStatus.SUBMITTED,
                version_name=f"Forwarded to {target_stage.stage_name}"
            )

            # Copy comment anchors to new version
            await _copy_comment_anchors(db, content_version.id, new_content_version.id)

            # Update current stage to completed
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_id=current_stage.id,
                new_status=WorkflowStatus.COMPLETED,
                user_id=form.user_id,
                org_id=form.org_id
            )
            
            # Update target stage to in progress and set as current
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_id=target_stage.id,
                new_status=WorkflowStatus.IN_PROGRESS,
                org_id=form.org_id,
                set_as_current=True
            )
            
            # Update section status based on target stage
            if target_stage.stage_type == WorkflowStageType.REVIEW or target_stage.stage_type == WorkflowStageType.APPROVE:
                section.status = SectionStatus.IN_REVIEW
            
            # Create history
            await _create_event_log(
                db=db,
                section_id=form.section_id,
                content_version_id=new_content_version.id,
                action= action_data.label,
                user_id=form.user_id,
                from_stage_id=current_stage.id,
                to_stage_id=target_stage.id,
                from_status=WorkflowStatus.IN_PROGRESS,
                to_status=WorkflowStatus.IN_PROGRESS,
                comments=form.comments
            )
            
            response_message = f"Content forwarded to {target_stage.stage_name} stage"
            
        elif action_type == "backward_stage":
            if target_stage.stage_type == WorkflowStageType.AUTHOR:
                # If returning to author, set status to DRAFT
                new_status = ContentVersionStatus.DRAFT
            elif target_stage.stage_type == WorkflowStageType.REVIEW:
                if content_version.status == ContentVersionStatus.APPROVED:
                    return StandardResponse(
                        status=ResponseStatus.ERROR,
                        message=f"Cannot return approved content to review stage",
                        data=None
                    )
                new_status = ContentVersionStatus.SUBMITTED
                
            # Create new content version for revision
            new_content_version = await _create_new_content_version(
                db=db,
                current_version=content_version,
                new_status=new_status,
                version_name=f"Returned to {target_stage.stage_name}"
            )
            
            # Copy comment anchors to new version
            await _copy_comment_anchors(db, content_version.id, new_content_version.id)
            
            # Update current stage to completed (they completed their review/rejection)
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_id=current_stage.id,
                new_status=WorkflowStatus.PENDING,
                user_id=form.user_id,
                org_id=form.org_id
            )
            
            # Update target stage to in progress and set as current
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_id=target_stage.id,
                new_status=WorkflowStatus.IN_PROGRESS,
                org_id=form.org_id,
                set_as_current=True
            )
            
            # Update section status based on target stage
            if target_stage.stage_type == WorkflowStageType.AUTHOR:
                section.status = SectionStatus.DRAFT
            elif target_stage.stage_type == WorkflowStageType.REVIEW:
                section.status = SectionStatus.IN_REVIEW
            
            # Create history
            await _create_event_log(
                db=db,
                section_id=form.section_id,
                content_version_id=new_content_version.id,
                action= action_data.label,
                user_id=form.user_id,
                from_stage_id=current_stage.id,
                to_stage_id=target_stage.id,
                from_status=WorkflowStatus.PENDING,
                to_status=WorkflowStatus.IN_PROGRESS,
                comments=form.comments
            )
            
            response_message = f"Content returned to {target_stage.stage_name} stage for revision"
            
        elif action_type == "current_stage":    
            if target_stage.id == current_stage.id:
                if target_stage.stage_type == WorkflowStageType.APPROVE and action_data.label.lower() == "approve":
                    # Final approval
                    new_content_version = await _create_new_content_version(
                        db=db,
                        current_version=content_version,
                        new_status=ContentVersionStatus.APPROVED,
                        version_name="Final Approved Version"
                    )
                    
                    # Copy comment anchors to new version
                    await _copy_comment_anchors(db, content_version.id, new_content_version.id)
                    
                    # Update current stage to approved
                    await _update_workflow_stage_instances(
                        db=db,
                        section_id=form.section_id,
                        stage_id=current_stage.id,
                        new_status=WorkflowStatus.COMPLETED,
                        user_id=form.user_id,
                        org_id=form.org_id
                    )
                    
                    section.status = SectionStatus.APPROVED
                    response_message = "Content fully approved and finalized"
                    
                    # Create history
                    await _create_event_log(
                        db=db,
                        section_id=form.section_id,
                        content_version_id=new_content_version.id,
                        action= action_data.label,
                        user_id=form.user_id,
                        from_stage_id=current_stage.id,
                        to_stage_id=current_stage.id,
                        from_status=WorkflowStatus.IN_PROGRESS,
                        to_status=WorkflowStatus.COMPLETED,
                        comments=form.comments
                    )
        
        # Commit all changes
        await db.commit()
        
        response_data = {
            "action_type": action_type,
            "action_label": action_data.label,
            "content_status": new_content_version.status.value if new_content_version else content_version.status.value,
            "content_version_id": new_content_version.id if new_content_version else content_version.id,
            "current_stage": current_stage.stage_name,
            "target_stage": target_stage.stage_name,
            "section_status": section.status.value,
            "message": response_message
        }
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Workflow action completed successfully",
            data=response_data
        )
        
    except Exception as e:
        logger.error(f"Error processing workflow action: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error processing workflow action: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # print("\n=== Test: Forward Stage Action ===")
    # forward_request = WorkflowStatusUpdateForm(
    #     org_id=1,
    #     deliverable_id=1,
    #     section_id=1,
    #     content_version_id=1,
    #     user_id=55,
    #     workflow_action={
    #         "forward_stage": {
    #             "stage_id": 2,
    #             "stage_name": "Review",
    #             "label": "Send for Review"
    #         }
    #     },
    #     comments="Submitting for review"
    # )
    # result = test_handler(handler, forward_request, stage='dev')
    # print("Forward stage result:", result)


    print("\n=== Test: Backward Stage Action ===")
    forward_request = WorkflowStatusUpdateForm(
        org_id=1,
        deliverable_id=17,
        section_id=1,
        content_version_id=1,
        user_id=1,
        workflow_action={
            "backward_stage": {
                "stage_id": 1,
                "stage_name": "Author",
                "label": "Send Back to Author"
            }
        },
        comments="Requesting for revisions from author"
    )
    result = test_handler(handler, forward_request, stage='dev',db='t')
    print("Backward stage result:", result)


    # print("\n=== Test: Approve Action ===")
    # approve_request = WorkflowStatusUpdateForm(
    #     org_id=1,
    #     deliverable_id=6,
    #     section_id=10,
    #     content_version_id=121,
    #     user_id=43,
    #     workflow_action={
    #         "current_stage": {
    #             "stage_id": 3,
    #             "stage_name": "Author",
    #             "label": "Approve"
    #         }
    #     },
    #     comments="Content looks good, approving"
    # )
    # result = test_handler(handler, approve_request, stage='dev')
    # print("Approve result:", result)