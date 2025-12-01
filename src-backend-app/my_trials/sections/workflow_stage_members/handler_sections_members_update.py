from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
import logging
import os

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables, MyTrialsTeamMember
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import WorkflowStageInstance, WorkflowStage
from common.sqlalchemy_models.my_trials._general.enum import WorkflowStageType
from sqlalchemy import select, and_

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class WorkflowStageMemberUpdate(BaseModel):
    """Model for updating workflow stage members"""
    stage_id: int = Field(..., description="Workflow stage instance ID")
    member_ids: List[int] = Field(..., description="List of user IDs to assign to this stage")


class UpdateWorkflowStageMembersForm(BaseModel):
    """Request model for updating workflow stage members"""
    deliverable_id: int = Field(..., description="Deliverable ID")
    section_id: int = Field(..., description="Section ID")
    stage_updates: List[WorkflowStageMemberUpdate] = Field(..., description="Stage member updates")

    user_id : Optional[int] = Field(None, description="User ID making the request")
    org_id  : Optional[int] = Field(None, description="Organization ID")


async def validate_trial_team_members(
    db: DBSession, 
    my_trials_id: int, 
    member_ids: List[int]
) -> tuple[List[int], List[int]]:
    """
    Validate that member IDs are part of the trial team
    Returns: (valid_member_ids, invalid_member_ids)
    """
    if not member_ids:
        return [], []
    
    query = select(MyTrialsTeamMember.user_id).where(
        and_(
            MyTrialsTeamMember.my_trials_id == my_trials_id,
            MyTrialsTeamMember.user_id.in_(member_ids)
        )
    )
    result = await db.execute(query)
    valid_member_ids = [row[0] for row in result.fetchall()]
    
    invalid_member_ids = [mid for mid in member_ids if mid not in valid_member_ids]
    
    return valid_member_ids, invalid_member_ids


async def get_workflow_stage_instance(
    db: DBSession,
    deliverable_id: int,
    section_id: int, 
    stage_id: int
) -> Optional[WorkflowStageInstance]:
    """Get workflow stage instance by section and stage ID"""
    query = select(WorkflowStageInstance).where(
        and_(
            WorkflowStageInstance.deliverable_id == deliverable_id,
            WorkflowStageInstance.section_id == section_id,
            WorkflowStageInstance.id == stage_id
        )
    )
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def get_workflow_stage_info(
    db: DBSession, 
    stage_instance_id: int
) -> Optional[Dict[str, Any]]:
    """Get workflow stage information including stage type"""
    query = select(
        WorkflowStageInstance.id,
        WorkflowStageInstance.member_ids,
        WorkflowStage.stage_name,
        WorkflowStage.stage_type,
        WorkflowStage.stage_order
    ).join(
        WorkflowStage, WorkflowStageInstance.workflow_stage_id == WorkflowStage.id
    ).where(
        WorkflowStageInstance.id == stage_instance_id
    )
    
    result = await db.execute(query)
    row = result.first()
    
    if row:
        return {
            "instance_id": row[0],
            "member_ids": row[1],
            "stage_name": row[2],
            "stage_type": row[3].value if row[3] else None,
            "stage_order": row[4]
        }
    return None


async def update_workflow_stage_members(
    db: DBSession,
    form: UpdateWorkflowStageMembersForm
) -> Dict[str, Any]:
    """Update workflow stage members for multiple stages"""
    
    # Verify deliverable exists and get trial_id
    deliverable_query = select(MyTrialsDeliverables).where(
        and_(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id
        )
    )
    deliverable_result = await db.execute(deliverable_query)
    deliverable = deliverable_result.scalar_one_or_none()
    
    if not deliverable:
        raise ValueError(f"Deliverable {form.deliverable_id} not found or access denied")
    
    # Verify section exists and belongs to deliverable
    section_query = select(SectionList).where(
        and_(
            SectionList.id == form.section_id,
            SectionList.deliverable_id == form.deliverable_id
        )
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        raise ValueError(f"Section {form.section_id} not found for deliverable {form.deliverable_id}")
    
    stages_updated = 0
    total_members_validated = 0
    all_invalid_members = []
    stage_details = []
    
    for stage_update in form.stage_updates:
        # Get workflow stage instance
        stage_instance = await get_workflow_stage_instance(
            db, form.deliverable_id, form.section_id, stage_update.stage_id
        )
        
        if not stage_instance:
            logger.warning(f"Workflow stage instance {stage_update.stage_id} not found for section {form.section_id}")
            stage_details.append({
                "stage_id": stage_update.stage_id,
                "action": "skipped",
                "reason": "stage_not_found",
                "members_assigned": 0
            })
            continue
        
        # Validate team members (team members are at trial level)
        valid_members, invalid_members = await validate_trial_team_members(
            db, deliverable.my_trials_id, stage_update.member_ids
        )
        
        all_invalid_members.extend(invalid_members)
        total_members_validated += len(valid_members)
        
        # Get stage information for response
        stage_info = await get_workflow_stage_info(db, stage_update.stage_id)
        
        # Update the stage instance with valid members only
        stage_instance.member_ids = valid_members
        
        stages_updated += 1
        
        stage_details.append({
            "stage_id": stage_update.stage_id,
            "stage_name": stage_info["stage_name"] if stage_info else "Unknown",
            "stage_type": stage_info["stage_type"] if stage_info else "Unknown",
            "stage_order": stage_info["stage_order"] if stage_info else 0,
            "action": "updated",
            "members_assigned": len(valid_members),
            "invalid_members_count": len(invalid_members),
            "assigned_member_ids": valid_members
        })
        
        if invalid_members:
            logger.warning(f"Invalid member IDs for stage {stage_update.stage_id}: {invalid_members}")
    
    await db.flush()
    
    # Remove duplicates from invalid members
    unique_invalid_members = list(set(all_invalid_members))
    
    return {
        "deliverable_id": form.deliverable_id,
        "section_id": form.section_id,
        "stages_updated": stages_updated,
        "members_validated": total_members_validated,
        "invalid_members": unique_invalid_members,
        "message": f"Updated {stages_updated} workflow stages with {total_members_validated} validated members",
        "stage_details": stage_details
    }


async def handler(form: UpdateWorkflowStageMembersForm, db: DBSession):
    """Main handler for updating workflow stage members"""
    try:
        logger.info(f"Updating workflow stage members for deliverable {form.deliverable_id}, section {form.section_id}")
        
        response_data = await update_workflow_stage_members(db, form)
        
        if response_data["invalid_members"]:
            message = f"Updated workflow stages with warnings. {len(response_data['invalid_members'])} invalid member IDs found."
            status = ResponseStatus.SUCCESS  # Still success, but with warnings
        else:
            message = "Workflow stage members updated successfully"
            status = ResponseStatus.SUCCESS
        
        return StandardResponse(
            status=status,
            data=response_data,
            message=message
        )
        
    except ValueError as e:
        logger.error(f"Validation error in workflow stage members update: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            data=None,
            message=f"Validation error: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error in workflow stage members update handler: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            data=None,
            message=f"Failed to update workflow stage members: {str(e)}"
        )


if __name__ == "__main__":

    from common.utils.utils_test import test_handler
    
    # API JSON format - stage_updates is already a list
    api_request_json = {
        "user_id": 1,
        "org_id": 1,
        "deliverable_id": 69,
        "section_id": 6,
        "stage_updates": [
            {
                "stage_id": 1,
                "member_ids": [1]
            },
            {
                "stage_id": 2,
                "member_ids": []
            },
            {
                "stage_id": 3,
                "member_ids": []
            }
        ]
    }

    # stage_updates is already in the correct format (list of dicts)
    request = UpdateWorkflowStageMembersForm(
        user_id=api_request_json["user_id"],
        org_id=api_request_json["org_id"],
        deliverable_id=api_request_json["deliverable_id"],
        section_id=api_request_json["section_id"],
        stage_updates=api_request_json["stage_updates"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("=== Update Workflow Stage Members ===")
    print(result)