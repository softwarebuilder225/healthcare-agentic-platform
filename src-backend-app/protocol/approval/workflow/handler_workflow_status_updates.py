import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from regex import F
from sqlalchemy import select, and_, or_, func, desc
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import SectionList
from common.sqlalchemy_models.protocol.approval import (
    SectionContentVersion, 
    WorkflowStageInstance, 
    SectionEventLog,
    WorkflowDefinition,
    WorkflowStage,
    SectionCommentAnchor,
    SectionContentComment
)
from common.sqlalchemy_models.protocol.enum import (
    ContentVersionStatus, 
    WorkflowStatus, 
    WorkflowAction, 
    WorkflowStageType,
    WorkflowType,
    SectionStatus,
    CommentType
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# Request Models
class WorkflowStatusUpdateForm(BaseModel):
    """Single form to handle all workflow status updates"""
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID")
    action              : str = Field(..., description="Workflow action to perform")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    comments            : Optional[str] = Field(None, description="Optional comments")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user performing action")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 4,
                "section_id": 1,
                "content_version_id": 1,
                "user_id": 123,
                "action": "submit_for_review",
                "comments": "Initial submission for review"
            }
        }
    }


# Helper Functions
async def _validate_protocol_section(db: DBSession, org_id: int, protocol_id: int, section_id: int):
    """Validate that protocol and section exist and belong to organization"""
    protocol_query = select(MyProtocol).where(
        MyProtocol.id == protocol_id,
        MyProtocol.org_id == org_id
    )
    protocol_result = await db.execute(protocol_query)
    protocol = protocol_result.scalar_one_or_none()
    
    if not protocol:
        return None, None, "Protocol not found or access denied"
    
    section_query = select(SectionList).where(
        SectionList.id == section_id,
        SectionList.protocol_id == protocol_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return protocol, None, "Protocol section not found or access denied"
    
    return protocol, section, None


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


async def _get_workflow_stage_by_type(db: DBSession, section_id: int, stage_type: WorkflowStageType):
    """Get workflow stage ID for a specific stage type in a section"""
    try:
        query = select(WorkflowStage.id).select_from(
            WorkflowStageInstance
        ).join(
            WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            and_(
                WorkflowStageInstance.section_id == section_id,
                WorkflowStage.stage_type == stage_type
            )
        ).limit(1)
        
        result = await db.execute(query)
        stage_id = result.scalar_one_or_none()
        
        return stage_id
        
    except Exception as e:
        logger.error(f"Error getting workflow stage for type {stage_type.value}: {str(e)}")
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
                # NOTE: why don't we have to copy feedbacks but comments only?
                # SectionContentComment.comment_type == CommentType.COMMENT  # Only copy comment anchors, not feedback anchors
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
    current_stage_type: WorkflowStageType
):
    """
    Update is_current status for workflow stage instances
    Set the specified stage as current and all others as not current
    
    Args:
        db: Database session
        section_id: Section ID
        current_stage_type: The stage type to set as current
    """
    try:
        # Get all workflow stage instances for this section
        query = select(WorkflowStageInstance).join(
            WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            WorkflowStageInstance.section_id == section_id
        )
        
        result = await db.execute(query)
        instances = result.scalars().all()
        
        for instance in instances:
            # Check the stage type through the relationship
            stage_query = select(WorkflowStage).where(
                WorkflowStage.id == instance.workflow_stage_id
            )
            stage_result = await db.execute(stage_query)
            stage = stage_result.scalar_one()
            
            # Set is_current based on whether this is the current stage
            instance.is_current = (stage.stage_type == current_stage_type)
        
        logger.info(f"Updated workflow stage current status for section {section_id}, current stage: {current_stage_type.value}")
        
    except Exception as e:
        logger.error(f"Error updating workflow stage current status: {str(e)}")
        raise


async def _update_workflow_stage_instances(
    db: DBSession, 
    section_id: int, 
    stage_type: WorkflowStageType,
    new_status: WorkflowStatus,
    user_id: Optional[int] = None,
    set_as_current: bool = False
):
    """
    Update workflow stage instances for a specific stage type
    
    Args:
        db: Database session
        section_id: Section ID
        stage_type: Workflow stage type to update (AUTHOR, REVIEW, APPROVE)
        new_status: New workflow status to set
        user_id: Optional - check if user is in member_ids before updating
        set_as_current: Whether to set this stage as the current stage
    """
    # Query to get workflow stage instances for specific stage type
    query = select(WorkflowStageInstance).join(
        WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
    ).where(
        and_(
            WorkflowStageInstance.section_id == section_id,
            WorkflowStage.stage_type == stage_type
        )
    )
    
    # If user_id is provided, only update instances where user is a member
    if user_id:
        query = query.where(WorkflowStageInstance.member_ids.contains([user_id]))
    
    result = await db.execute(query)
    instances = result.scalars().all()
    
    updated_instances = []
    for instance in instances:
        instance.status = new_status
        updated_instances.append(instance)
    
    # Update current stage status if requested
    if set_as_current:
        await _update_workflow_stage_current_status(db, section_id, stage_type)
    
    return updated_instances


async def _create_event_log(
    db: DBSession, 
    section_id: int, 
    content_version_id: int,
    action: WorkflowAction,
    user_id: int,
    from_stage_type: Optional[WorkflowStageType] = None,
    to_stage_type: Optional[WorkflowStageType] = None,
    from_status: Optional[WorkflowStatus] = None,
    to_status: Optional[WorkflowStatus] = None,
    comments: Optional[str] = None,
    action_metadata: Optional[dict] = None
):
    """Create workflow audit history entry"""
    # Get stage IDs if stage types are provided
    from_stage_id = None
    to_stage_id = None
    
    if from_stage_type:
        from_stage_id = await _get_workflow_stage_by_type(db, section_id, from_stage_type)
    
    if to_stage_type:
        to_stage_id = await _get_workflow_stage_by_type(db, section_id, to_stage_type)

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


async def _check_all_approvers_approved(db: DBSession, section_id: int):
    """Check if all approvers have approved the content"""
    try:
        query = select(WorkflowStageInstance).join(
            WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            and_(
                WorkflowStageInstance.section_id == section_id,
                WorkflowStage.stage_type == WorkflowStageType.APPROVE
            )
        )
        
        result = await db.execute(query)
        approve_instances = result.scalars().all()
        
        if not approve_instances:
            logger.warning(f"No approvers found for section {section_id}")
            return False
        
        approved_count = sum(1 for inst in approve_instances if inst.status == WorkflowStatus.APPROVED)
        total_approvers = len(approve_instances)
        
        logger.info(f"Section {section_id}: {approved_count}/{total_approvers} approvers have approved")
        
        return approved_count == total_approvers
        
    except Exception as e:
        logger.error(f"Error checking approvers approval status for section {section_id}: {str(e)}")
        return False


async def _check_all_reviewers_approved(db: DBSession, section_id: int):
    """Check if all reviewers have approved the content"""
    try:
        query = select(WorkflowStageInstance).join(
            WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            and_(
                WorkflowStageInstance.section_id == section_id,
                WorkflowStage.stage_type == WorkflowStageType.REVIEW
            )
        )
        
        result = await db.execute(query)
        review_instances = result.scalars().all()
        
        if not review_instances:
            logger.warning(f"No reviewers found for section {section_id}")
            return False
        
        approved_count = sum(1 for inst in review_instances if inst.status == WorkflowStatus.APPROVED)
        total_reviewers = len(review_instances)
        
        logger.info(f"Section {section_id}: {approved_count}/{total_reviewers} reviewers have approved")
        
        return approved_count == total_reviewers
        
    except Exception as e:
        logger.error(f"Error checking reviewer approval status for section {section_id}: {str(e)}")
        return False


async def _get_user_action_permissions(db: DBSession, user_id: int, section_id: int) -> List[str]:
    """Get all workflow stage types (roles) assigned to a user for a specific section"""
    try:
        allowed_actions = set()

        ROLE_ACTION_MAPPING = {
            'author': [
                'submit_for_review'
            ],
            'review': [
                'submit_for_approval',
                'request_changes',
                'reject'
            ],
            'approve': [
                'approve',
                'reject', 
                'request_changes'
            ]
        }

        query = select(WorkflowStage.stage_type).select_from(
            WorkflowStageInstance
        ).join(
            WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            and_(
                WorkflowStageInstance.section_id == section_id,
                WorkflowStageInstance.member_ids.contains([user_id])
            )
        ).distinct()
        
        result = await db.execute(query)
        stage_types = result.scalars().all()
        
        roles = [stage_type.value for stage_type in stage_types]
        
        for role in roles:
            if role in ROLE_ACTION_MAPPING:
                allowed_actions.update(ROLE_ACTION_MAPPING[role])
        
        return sorted(list(allowed_actions))
        
    except Exception as e:
        logger.error(f"Error getting action permissions for user {user_id} in section {section_id}: {str(e)}")
        return []


# Main Handler Function
async def handler(form: WorkflowStatusUpdateForm, db: DBSession):
    """Single handler for all workflow status updates with content versioning"""
    try:
        # Validate Protocol and Section
        protocol, section, error = await _validate_protocol_section(
            db, form.org_id, form.protocol_id, form.section_id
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
        
        # Define valid actions from enum
        valid_actions = [action.value for action in WorkflowAction]

        if form.action not in valid_actions:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid action. Must be one of: {valid_actions}",
                data=None
            )
        
        # Convert action to enum
        if isinstance(form.action, str):
            try:
                user_action = WorkflowAction(form.action)
            except ValueError:
                raise Exception(f"Invalid status action: {form.action}")
        else:
            user_action = form.action

        # Check if the user is assigned to this section's workflow
        user_workflow_query = select(WorkflowStageInstance).where(
            WorkflowStageInstance.section_id == form.section_id,
            WorkflowStageInstance.member_ids.contains([form.user_id])
        )

        user_workflow_result = await db.execute(user_workflow_query)
        user_workflow_instance = user_workflow_result.all()
        if not user_workflow_instance:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"User is not assigned to this section's workflow",
                data=None
            )
        
        # Get user assigned role permissions and validate
        user_assigned_permissions = await _get_user_action_permissions(db, form.user_id, form.section_id)
        if user_action.value not in user_assigned_permissions:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"User does not have role permission to perform this action",
                data=None
            )
        
        # Initialize variables for response
        new_content_version = None
        
        # Process action based on type
        if user_action == WorkflowAction.SUBMIT_FOR_REVIEW:
            # Initial submission for review
            if content_version.status not in [ContentVersionStatus.DRAFT]:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content cannot be submitted from status: {content_version.status.value}",
                    data=None
                )
            
            # Create new content version for review stage
            new_content_version = await _create_new_content_version(
                db=db,
                current_version=content_version,
                new_status=ContentVersionStatus.SUBMITTED,
                version_name="Submitted for Review"
            )
            
            # Copy comment anchors to new version
            await _copy_comment_anchors(db, content_version.id, new_content_version.id)

            # Update section status to in review
            section.status = SectionStatus.IN_REVIEW

            # Update submitter instance to complete
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.AUTHOR,
                new_status=WorkflowStatus.COMPLETED,
                user_id=form.user_id
            )
            
            # Update all reviewer workflow instances to pending review and set as current
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.REVIEW,
                new_status=WorkflowStatus.PENDING_REVIEW,
                set_as_current=True
            )
            
            # Create history
            await _create_event_log(
                db=db,
                section_id=form.section_id,
                content_version_id=new_content_version.id,
                action=WorkflowAction.SUBMIT_FOR_REVIEW,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.AUTHOR,
                to_stage_type=WorkflowStageType.REVIEW,
                from_status=WorkflowStatus.NOT_STARTED,
                to_status=WorkflowStatus.PENDING_REVIEW,
                comments=form.comments
            )
            
            response_data = {
                "action": form.action,
                "content_status": new_content_version.status.value,
                "content_version_id": new_content_version.id,
                "workflow_status": WorkflowStatus.PENDING_REVIEW.value,
                "message": "Content submitted for review, all reviewers notified"
            }
            
        elif user_action == WorkflowAction.SUBMIT_FOR_APPROVAL:
            # Reviewer approves content
            if content_version.status not in [ContentVersionStatus.DRAFT, ContentVersionStatus.SUBMITTED]:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content cannot be reviewed from status: {content_version.status.value}",
                    data=None
                )
            
            # Update this reviewer's workflow instance status
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.REVIEW,
                new_status=WorkflowStatus.APPROVED,
                user_id=form.user_id
            )

            # Move to pending final approval
            workflow_status = WorkflowStatus.PENDING_APPROVAL
            
            # Check if all reviewers have approved
            all_approved = await _check_all_reviewers_approved(db, form.section_id)

            # Create new content version for approval stage
            new_content_version = await _create_new_content_version(
                db=db,
                current_version=content_version,
                new_status=ContentVersionStatus.SUBMITTED,
                version_name="Ready for Final Approval"
            )
            
            # Copy comment anchors to new version
            await _copy_comment_anchors(db, content_version.id, new_content_version.id)
            
            # Update all final approval workflow instances to pending approval and set as current
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.APPROVE,
                new_status=WorkflowStatus.PENDING_APPROVAL,
                set_as_current=True
            )
            
            # Create history
            await _create_event_log(
                db=db,
                section_id=form.section_id,
                content_version_id=new_content_version.id,
                action=WorkflowAction.SUBMIT_FOR_APPROVAL,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.REVIEW,
                to_stage_type=WorkflowStageType.APPROVE,
                from_status=WorkflowStatus.PENDING_REVIEW,
                to_status=WorkflowStatus.PENDING_APPROVAL,
                comments=form.comments,
                action_metadata={"all_reviewers_approved": all_approved}
            )
            
            response_data = {
                "action": form.action,
                "content_status": new_content_version.status.value,
                "content_version_id": new_content_version.id,
                "workflow_status": workflow_status.value,
                "all_reviewers_approved": all_approved,
                "message": "content submitted for final approval, all approvers notified"
            }

        elif user_action == WorkflowAction.REQUEST_CHANGES:
            # Changes in content requested
            if content_version.status not in [ContentVersionStatus.SUBMITTED]:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content cannot be requested for change from status: {content_version.status.value}",
                    data=None
                )
            
            # Create new content version for revision
            new_content_version = await _create_new_content_version(
                db=db,
                current_version=content_version,
                new_status=ContentVersionStatus.DRAFT,
                version_name="Revision Requested"
            )
            
            # Copy comment anchors to new version
            await _copy_comment_anchors(db, content_version.id, new_content_version.id)
            
            # Unlock the new content version for editing
            new_content_version.is_locked = False


            # Update reviewer instance to complete
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.REVIEW,
                new_status=WorkflowStatus.COMPLETED,
                user_id=form.user_id
            )
            
            # Reset workflow instance for users with initial submit task and set as current
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.AUTHOR,
                new_status=WorkflowStatus.REVISION_REQUESTED,
                set_as_current=True
            )
            
            # Create history
            await _create_event_log(
                db=db,
                section_id=form.section_id,
                content_version_id=new_content_version.id,
                action=WorkflowAction.REQUEST_CHANGES,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.REVIEW,
                to_stage_type=WorkflowStageType.AUTHOR,
                from_status=WorkflowStatus.PENDING_REVIEW,
                to_status=WorkflowStatus.REVISION_REQUESTED,
                comments=form.comments
            )
            
            response_data = {
                "action": form.action,
                "content_status": new_content_version.status.value,
                "content_version_id": new_content_version.id,
                "workflow_status": WorkflowStatus.REVISION_REQUESTED.value,
                "message": "Content returned for revisions, submitter can update and resubmit"
            }
            
        elif user_action == WorkflowAction.APPROVE:
            # Final approval
            if content_version.status not in [ContentVersionStatus.SUBMITTED]:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content cannot be finally approved from status: {content_version.status.value}",
                    data=None
                )
            
            # Update workflow instances
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.APPROVE,
                new_status=WorkflowStatus.APPROVED,
                user_id=form.user_id
            )

            # Check if all approvers have approved
            all_approvers_approved = await _check_all_approvers_approved(db, form.section_id)

            # Create final approved content version
            new_content_version = await _create_new_content_version(
                db=db,
                current_version=content_version,
                new_status=ContentVersionStatus.APPROVED,
                version_name="Final Approved Version"
            )
            
            # Copy comment anchors to new version
            await _copy_comment_anchors(db, content_version.id, new_content_version.id)
            
            # Lock the approved version
            new_content_version.is_locked = False
            
            message = "All approvers approved, Content finally approved"
            
            # Update the section status to approved
            section.status = SectionStatus.APPROVED
            
            
            # Create history
            await _create_event_log(
                db=db,
                section_id=form.section_id,
                content_version_id=new_content_version.id,
                action=WorkflowAction.APPROVE,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.APPROVE,
                to_stage_type=WorkflowStageType.APPROVE,
                from_status=WorkflowStatus.PENDING_APPROVAL,
                to_status=WorkflowStatus.APPROVED,
                comments=form.comments,
                action_metadata={"all_approvers_approved": all_approvers_approved}
            )
            
            response_data = {
                "action": form.action,
                "content_status": new_content_version.status.value,
                "content_version_id": new_content_version.id,
                "workflow_status": WorkflowStatus.APPROVED.value,
                "all_approvers_approved": all_approvers_approved,
                "message": message
            }
            
        elif user_action == WorkflowAction.REJECT:
            if content_version.status not in [ContentVersionStatus.SUBMITTED]:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content cannot be rejected from status: {content_version.status.value}",
                    data=None
                )
            
            # Create new content version for rejection
            new_content_version = await _create_new_content_version(
                db=db,
                current_version=content_version,
                new_status=ContentVersionStatus.REJECTED,
                version_name="Rejected Version"
            )
            
            # Copy comment anchors to new version
            await _copy_comment_anchors(db, content_version.id, new_content_version.id)
            
            # Lock the rejected version
            new_content_version.is_locked = False
            
            # Update workflow instances
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.REVIEW,
                new_status=WorkflowStatus.REJECTED,
                user_id=form.user_id
            )

            # Create history
            await _create_event_log(
                db=db,
                section_id=form.section_id,
                content_version_id=new_content_version.id,
                action=WorkflowAction.REJECT,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.REVIEW,
                to_stage_type=WorkflowStageType.REVIEW,
                from_status=WorkflowStatus.PENDING_REVIEW,
                to_status=WorkflowStatus.REJECTED,
                comments=form.comments
            )
            
            response_data = {
                "action": form.action,
                "content_status": new_content_version.status.value,
                "content_version_id": new_content_version.id,
                "workflow_status": WorkflowStatus.REJECTED.value,
                "message": "Content rejected, submitter can revise and resubmit"
            }
        
        # Commit all changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Workflow action '{form.action}' completed successfully",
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
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    print("\n=== Test: Final Approval ===")
    final_request = WorkflowStatusUpdateForm(
        org_id=1,
        protocol_id=2,
        section_id=10,
        content_version_id=4,
        user_id=4,
        action="approve",
        comments="All looks good to me. Approving the content."
    )
    result = test_handler(handler, final_request, stage='dev')
    print("Final approval result:", result)