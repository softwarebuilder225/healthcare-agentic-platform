import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, or_, func
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import ProtocolSections
from common.sqlalchemy_models.protocol.approval import (
    SectionContentVersion, 
    WorkflowStageInstance, 
    SectionAuditHistory,
    WorkflowDefinition,
    WorkflowStage
)
from common.sqlalchemy_models.protocol.enum import (
    ContentVersionStatus, 
    WorkflowStatus, 
    WorkflowAction, 
    ContentLockStatus,
    WorkflowStageType,
    WorkflowType,
    SectionStatus
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ========================================
# Request Models
# ========================================

class WorkflowStatusUpdateForm(BaseModel):
    """Single form to handle all workflow status updates"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID")
    user_id             : int = Field(..., description="ID of user performing action")
    action              : str = Field(..., description="Workflow action to perform")
    comments            : Optional[str] = Field(None, description="Optional comments")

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


# ========================================
# Helper Functions
# ========================================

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
    
    section_query = select(ProtocolSections).where(
        ProtocolSections.id == section_id,
        ProtocolSections.protocol_id == protocol_id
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
        # Get workflow definition through section's workflow instances
        query = select(WorkflowStage.id).select_from(
            WorkflowStageInstance
        ).join(
            WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            and_(
                WorkflowStageInstance.section_id == section_id,
                WorkflowStage.stage_type == stage_type
            )
        ).limit(1)  # Assuming one stage per type per section
        
        result = await db.execute(query)
        stage_id = result.scalar_one_or_none()
        
        return stage_id
        
    except Exception as e:
        logger.error(f"Error getting workflow stage for type {stage_type.value}: {str(e)}")
        return None

async def _create_audit_history(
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

    history_entry = SectionAuditHistory(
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
    db.add(history_entry)
    return history_entry


async def _update_workflow_stage_instances(
    db: DBSession, 
    section_id: int, 
    stage_type: WorkflowStageType,
    new_status: WorkflowStatus,
    assignee_id: Optional[int] = None
):
    """
    Update workflow stage instances for a specific stage type only
    
    Args:
        db: Database session
        section_id: Section ID
        stage_type: Workflow stage type to update (INITIAL_SUBMIT, REVIEW, APPROVE)
        new_status: New workflow status to set
        assignee_id: Optional - update only for specific assignee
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
    
    if assignee_id:
        query = query.where(WorkflowStageInstance.assignee_id == assignee_id)
    
    result = await db.execute(query)
    instances = result.scalars().all()
    
    updated_instances = []
    for instance in instances:
        instance.status = new_status
        updated_instances.append(instance)
    
    return updated_instances

async def _check_all_approvers_approved(db: DBSession, section_id: int):
    """Check if all reviewers have approved the content
    Args:
        db: Database session
        section_id: Section ID to check
    Returns:
        bool: True if all reviewers with REVIEW stage type have APPROVED status, False otherwise
    """
    try:
        # Get all workflow stage instances for REVIEW stage type only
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
        
        # If no reviewers are assigned, return False
        if not approve_instances:
            logger.warning(f"No approvers found for section {section_id}")
            return False
        
        # Count how many reviewers have approved
        approved_count = sum(1 for inst in approve_instances if inst.status == WorkflowStatus.APPROVED)
        total_reviewers = len(approve_instances)
        
        logger.info(f"Section {section_id}: {approved_count}/{total_reviewers} approvers have approved")
        
        # All reviewers must have approved status
        return approved_count == total_reviewers
        
    except Exception as e:
        logger.error(f"Error checking approvers approval status for section {section_id}: {str(e)}")
        return False


async def _check_all_reviewers_approved(db: DBSession, section_id: int):
    """Check if all reviewers have approved the content
    Args:
        db: Database session
        section_id: Section ID to check
    Returns:
        bool: True if all reviewers with REVIEW stage type have APPROVED status, False otherwise
    """
    try:
        # Get all workflow stage instances for REVIEW stage type only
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
        
        # If no reviewers are assigned, return False
        if not review_instances:
            logger.warning(f"No reviewers found for section {section_id}")
            return False
        
        # Count how many reviewers have approved
        approved_count = sum(1 for inst in review_instances if inst.status == WorkflowStatus.APPROVED)
        total_reviewers = len(review_instances)
        
        logger.info(f"Section {section_id}: {approved_count}/{total_reviewers} reviewers have approved")
        
        # All reviewers must have approved status
        return approved_count == total_reviewers
        
    except Exception as e:
        logger.error(f"Error checking reviewer approval status for section {section_id}: {str(e)}")
        return False


async def _get_user_action_permissions(db: DBSession, user_id: int, section_id: int) -> List[str]:
    """
    Get all workflow stage types (roles) assigned to a user for a specific section
    
    Args:
        db: Database session
        user_id: ID of the user
        section_id: ID of the section
        
    Returns:
        List of role strings (e.g., ['initial_submit', 'review', 'approve'])
    """
    try:
        allowed_actions = set()

        # Define the mapping of workflow stage types to allowed actions
        ROLE_ACTION_MAPPING = {
            'initial_submit': [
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

        # Query to get all workflow stage instances for the user in this section
        query = select(WorkflowStage.stage_type).select_from(
            WorkflowStageInstance
        ).join(
            WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
        ).where(
            and_(
                WorkflowStageInstance.section_id == section_id,
                WorkflowStageInstance.assignee_id == user_id
            )
        ).distinct()
        
        result = await db.execute(query)
        stage_types = result.scalars().all()
        
        # Convert enum values to strings
        roles = [stage_type.value for stage_type in stage_types]
        
        for role in roles:
            if role in ROLE_ACTION_MAPPING:
                allowed_actions.update(ROLE_ACTION_MAPPING[role])
        
        # Convert back to sorted list for consistent output
        return sorted(list(allowed_actions))
        
    except Exception as e:
        logger.error(f"Error getting action permissions for user {user_id} in section {section_id}: {str(e)}")
        return []



######################################################################
####################### Main Handler Function ########################
######################################################################
async def handler(form: WorkflowStatusUpdateForm, db: DBSession):
    """Single handler for all workflow status updates"""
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
        
        # Ensure action is properly converted to enum object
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
            WorkflowStageInstance.assignee_id == form.user_id
        )

        user_workflow_result = await db.execute(user_workflow_query)
        user_workflow_instance = user_workflow_result.scalar_one_or_none()
        if not user_workflow_instance:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"User is not assigned to this section's workflow",
                data=None
            )
        
        # Get user assigned role permissions in the section workflow and validate
        user_assigned_permissions = await _get_user_action_permissions(db, form.user_id, form.section_id)
        if user_action.value not in user_assigned_permissions:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"User does not have role permission to perform this action",
                data=None
            )
        
        # Process action based on type
        if user_action == WorkflowAction.SUBMIT_FOR_REVIEW:
            # Initial submission for review
            if content_version.status not in [ContentVersionStatus.DRAFT, ContentVersionStatus.AI_GENERATED]:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content cannot be submitted from status: {content_version.status.value}",
                    data=None
                )
            
            if content_version.lock_status == ContentLockStatus.LOCKED:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Content version is locked and cannot be submitted",
                    data=None
                )
            
            # Update content version
            content_version.status = ContentVersionStatus.SUBMITTED
            content_version.lock_status = ContentLockStatus.LOCKED

            # update section status to in review
            section.status = SectionStatus.IN_REVIEW

            # Update submitter instance to complete
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.INITIAL_SUBMIT,
                new_status=WorkflowStatus.COMPLETED,
                assignee_id=form.user_id
            )
            
            # Update all reviewer workflow instances to pending review
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.REVIEW,
                new_status=WorkflowStatus.PENDING_REVIEW
            )
            
            # Create history
            await _create_audit_history(
                db=db,
                section_id=form.section_id,
                content_version_id=form.content_version_id,
                action=WorkflowAction.SUBMIT_FOR_REVIEW,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.INITIAL_SUBMIT,
                to_stage_type=WorkflowStageType.REVIEW,
                from_status=WorkflowStatus.NOT_STARTED,
                to_status=WorkflowStatus.PENDING_REVIEW,
                comments=form.comments
            )
            
            response_data = {
                "action": form.action,
                "content_status": content_version.status.value,
                "workflow_status": WorkflowStatus.PENDING_REVIEW.value,
                "message": "Content submitted for review, all reviewers notified"
            }
            
        elif user_action == WorkflowAction.SUBMIT_FOR_APPROVAL:
            # Reviewer approves content
            if content_version.status not in  [ContentVersionStatus.SUBMITTED, ContentVersionStatus.IN_REVIEW]:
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
                assignee_id=form.user_id
            )
            
            # Check if all reviewers have approved
            all_approved = await _check_all_reviewers_approved(db, form.section_id)
            
            if all_approved:
                # Move to pending final approval
                content_version.status = ContentVersionStatus.IN_REVIEW
                workflow_status = WorkflowStatus.PENDING_APPROVAL
                message = "All reviewers approved, ready for final approval"

                # Update all final approval workflow instances to pending approval
                await _update_workflow_stage_instances(
                    db=db,
                    section_id=form.section_id,
                    stage_type=WorkflowStageType.APPROVE,
                    new_status=WorkflowStatus.PENDING_APPROVAL
                )
            else:
                workflow_status = WorkflowStatus.UNDER_REVIEW
                message = "Review approved, waiting for other reviewers"
            
            # Create history
            await _create_audit_history(
                db=db,
                section_id=form.section_id,
                content_version_id=form.content_version_id,
                action=WorkflowAction.SUBMIT_FOR_APPROVAL,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.REVIEW,
                to_stage_type=WorkflowStageType.APPROVE,
                from_status=WorkflowStatus.PENDING_REVIEW,
                to_status=workflow_status,
                comments=form.comments,
                action_metadata={"all_reviewers_approved": all_approved}
            )
            
            response_data = {
                "action": form.action,
                "content_status": content_version.status.value,
                "workflow_status": workflow_status.value,
                "all_reviewers_approved": all_approved,
                "message": message
            }

        
        elif user_action == WorkflowAction.REQUEST_CHANGES:
            # changes in content requested
            if content_version.status not in [ContentVersionStatus.DRAFT, ContentVersionStatus.SUBMITTED, ContentVersionStatus.IN_REVIEW]:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content cannot be requested for change from status: {content_version.status.value}",
                    data=None
                )
            
            # Update content version
            content_version.status = ContentVersionStatus.DRAFT
            
            # Reset workflow instance for users with initial submit task
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.INITIAL_SUBMIT,
                new_status=WorkflowStatus.IN_PROGRESS
            )

            # Update submitter instance to complete
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.REVIEW,
                new_status=WorkflowStatus.COMPLETED,
                assignee_id=form.user_id
            )
            
            # Create history
            await _create_audit_history(
                db=db,
                section_id=form.section_id,
                content_version_id=form.content_version_id,
                action=WorkflowAction.REQUEST_CHANGES,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.REVIEW,
                to_stage_type=WorkflowStageType.INITIAL_SUBMIT,
                from_status=WorkflowStatus.PENDING_REVIEW,
                to_status=WorkflowStatus.IN_PROGRESS,
                comments=form.comments
            )
            
            response_data = {
                "action": form.action,
                "content_status": content_version.status.value,
                "workflow_status": WorkflowStatus.NOT_STARTED.value,
                "message": "Content returned for revisions, submitter can update and resubmit"
            }
            
        elif user_action ==  WorkflowAction.APPROVE:
            # Final approval
            if content_version.status not in [ContentVersionStatus.SUBMITTED, ContentVersionStatus.IN_REVIEW]:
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
                assignee_id=form.user_id
            )

            # Check if all reviewers have approved
            all_approved = await _check_all_approvers_approved(db, form.section_id)

            if all_approved:
                # Move to pending final approval
                content_version.status = ContentVersionStatus.APPROVED
                message = "All approvers approved, Content finally approved"

                # update the section status to approved
                section.status = SectionStatus.APPROVED

            else:
                workflow_status = WorkflowStatus.UNDER_REVIEW
                message = "Approved, waiting for other approvers"
            
            # Create history
            await _create_audit_history(
                db=db,
                section_id=form.section_id,
                content_version_id=form.content_version_id,
                action=WorkflowAction.APPROVE,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.REVIEW,
                to_stage_type=WorkflowStageType.APPROVE,
                from_status=WorkflowStatus.PENDING_REVIEW,
                to_status=WorkflowStatus.APPROVED,
                comments=form.comments
            )
            
            response_data = {
                "action": form.action,
                "content_status": content_version.status.value,
                "workflow_status": WorkflowStatus.APPROVED.value,
                "all_approvers_approved": all_approved,
                "message": message
            }
            
        elif user_action ==  WorkflowAction.REJECT:
            if content_version.status not in  [ContentVersionStatus.SUBMITTED, ContentVersionStatus.IN_REVIEW]:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Content cannot be finally rejected from status: {content_version.status.value}",
                    data=None
                )
            
            # Update content version
            content_version.status = ContentVersionStatus.REJECTED
            
            # update workflow instances
            await _update_workflow_stage_instances(
                db=db,
                section_id=form.section_id,
                stage_type=WorkflowStageType.REVIEW,
                new_status=WorkflowStatus.REJECTED,
                assignee_id=form.user_id
            )

            # Create history
            await _create_audit_history(
                db=db,
                section_id=form.section_id,
                content_version_id=form.content_version_id,
                action=WorkflowAction.REJECT,
                user_id=form.user_id,
                from_stage_type=WorkflowStageType.REVIEW,
                to_stage_type=WorkflowStageType.APPROVE,
                from_status=WorkflowStatus.PENDING_REVIEW,
                to_status=WorkflowStatus.REJECTED,
                comments=form.comments
            )
            
            response_data = {
                "action": form.action,
                "content_status": content_version.status.value,
                "workflow_status": WorkflowStatus.NOT_STARTED.value,
                "message": "Content finally rejected, submitter can revise and resubmit"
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
    
    # Test 1: Submit for review
    # print("=== Test 1: Submit for Review ===")
    # submit_request = WorkflowStatusUpdateForm(
    #     org_id=1,
    #     protocol_id=4,
    #     section_id=1,
    #     content_version_id=1,
    #     user_id=8,
    #     action="submit_for_review",
    #     comments="Initial submission for review"
    # )
    # result = test_handler(handler, submit_request, stage='dev')
    # print("Submit result:", result)
    
    # # Test 2: Reviewer approves
    # print("\n=== Test 2: Reviewer Approves ===")
    # approve_request = WorkflowStatusUpdateForm(
    #     org_id=1,
    #     protocol_id=4,
    #     section_id=1,
    #     content_version_id=1,
    #     user_id=11,
    #     action="submit_for_approval",
    #     comments="Content looks good"
    # )
    # result = test_handler(handler, approve_request, stage='dev')
    # print("Approve result:", result)
    
    # # Test 3: Request changes
    # print("\n=== Test 3: Request Changes ===")
    # changes_request = WorkflowStatusUpdateForm(
    #     org_id=1,
    #     protocol_id=4,
    #     section_id=1,
    #     content_version_id=1,
    #     user_id=11,
    #     action="request_changes",
    #     comments="Please add more details in section 2"
    # )
    # result = test_handler(handler, changes_request, stage='dev')
    # print("Request changes result:", result)
    
    # # Test 4: Final approval  
    print("\n=== Test 4: Final Approval ===")
    final_request = WorkflowStatusUpdateForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1,
        user_id=10,
        action="approve",
        comments="Final approval granted"
    )
    result = test_handler(handler, final_request, stage='dev')
    print("Final approval result:", result)