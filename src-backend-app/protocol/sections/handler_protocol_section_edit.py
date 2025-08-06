import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import (
    ProtocolSections, ProtocolSectionInfo
)
from common.sqlalchemy_models.protocol.approval import (
    WorkflowDefinition, WorkflowStage, WorkflowStageInstance
)
from common.sqlalchemy_models.protocol.enum import (
    SectionType, SectionStatus, WorkflowType, WorkflowStageType, WorkflowStatus
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class WorkflowAssignmentUpdate(BaseModel):
    """Updated assignment details for workflow stages"""
    submit_member_ids       : List[int] = Field(..., description="User IDs for initial submit stage")
    review_member_ids       : List[int] = Field(..., description="User IDs for review stage")
    approval_member_ids     : List[int] = Field(..., description="User IDs for final approval stage")


class EditSectionForm(BaseModel):
    """Request model for editing an existing protocol section"""

    org_id                  : int = Field(..., description="Organization ID")
    user_id                 : int = Field(..., description="User ID")
    protocol_id             : int = Field(..., description="Protocol ID")
    section_id              : int = Field(..., description="Section ID to edit")
    
    # Protocol section fields
    section_type            : Optional[SectionType] = Field(None, description="Section Type")
    title                   : Optional[str] = Field(None, description="Section title")
    status                  : Optional[SectionStatus] = Field(None, description="Section status")
    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # Section information
    additional_background   : Optional[str] = Field(None, description="Additional background information")

    # Workflow assignments (optional)
    workflow_assignments    : Optional[WorkflowAssignmentUpdate] = Field(None, description="Updated workflow stage assignments")


    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "user_id": 123,
                "protocol_id": 789,
                "section_id": 101,
                "section_type": "objectives_endpoints",
                "title": "Updated Objectives and Endpoints",
                "status": "in_progress",
                "additional_background": "Updated background information for this section...",
                "tags": ["oncology", "phase-3", "updated"],
                "notes": "Updated section notes",
                "workflow_assignments": {
                    "submit_member_ids": [105],
                    "review_member_ids": [106, 107, 108],
                    "approval_member_ids": [109]
                }
            }
        }
    }

class WorkflowInstanceResponse(BaseModel):
    """Response model for workflow instance"""
    id                      : int
    workflow_stage_id       : int
    stage_name              : str
    stage_type              : str
    stage_order             : int
    member_ids              : List[int]
    status                  : str

class EditProtocolSectionResponse(BaseModel):
    """Response model for protocol section editing"""
    id                      : int
    protocol_id             : int
    section_type            : str
    title                   : str
    status                  : str
    updated_at              : str

    # Section info
    section_info            : Optional[Dict[str, Any]] = None

    # workflow instances assigned
    workflow_instances      : List[WorkflowInstanceResponse] = Field(default_factory=list)


async def get_workflow_stages_for_section(db_session: DBSession, section_id: int) -> List[WorkflowStage]:
    """Get workflow stages for existing workflow instances"""
    stages_query = select(WorkflowStage).join(
        WorkflowStageInstance, WorkflowStage.id == WorkflowStageInstance.workflow_stage_id
    ).where(
        WorkflowStageInstance.section_id == section_id
    ).order_by(WorkflowStage.stage_order).distinct()
    
    result = await db_session.execute(stages_query)
    return result.scalars().all()


async def get_default_workflow_definition(db_session: DBSession, workflow_type: WorkflowType = WorkflowType.SECTION_APPROVAL) -> Optional[WorkflowDefinition]:
    """Get the default workflow definition for section approval"""
    stmt = select(WorkflowDefinition).where(
        WorkflowDefinition.workflow_type == workflow_type,
        WorkflowDefinition.is_default == True,
        WorkflowDefinition.is_active == True
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_workflow_stages(db_session: DBSession, workflow_definition_id: int) -> List[WorkflowStage]:
    """Get workflow stages for a workflow definition, ordered by stage_order"""
    stmt = select(WorkflowStage).where(
        WorkflowStage.workflow_definition_id == workflow_definition_id
    ).order_by(WorkflowStage.stage_order)
    result = await db_session.execute(stmt)
    return result.scalars().all()


async def update_workflow_instances(
    db_session: DBSession,
    section_id: int,
    assignments: WorkflowAssignmentUpdate
) -> List[WorkflowStageInstance]:
    """Update workflow stage instances for the section"""
    
    # First, delete all existing workflow instances for this section
    delete_stmt = delete(WorkflowStageInstance).where(
        WorkflowStageInstance.section_id == section_id
    )
    await db_session.execute(delete_stmt)
    
    # Get default workflow definition and stages
    workflow_definition = await get_default_workflow_definition(db_session)
    if not workflow_definition:
        raise Exception("No default workflow definition found")
    
    workflow_stages = await get_workflow_stages(db_session, workflow_definition.id)
    if not workflow_stages:
        raise Exception("No workflow stages found for the workflow definition")
    
    # Create new workflow instances
    workflow_instances = []
    
    for stage in workflow_stages:
        member_ids = []
        
        # Determine assignees based on stage type
        if stage.stage_type == WorkflowStageType.INITIAL_SUBMIT:
            member_ids = assignments.submit_member_ids
        elif stage.stage_type == WorkflowStageType.REVIEW:
            member_ids = assignments.review_member_ids
        elif stage.stage_type == WorkflowStageType.APPROVE:
            member_ids = assignments.approval_member_ids
        
        # Create one instance per stage with all assigned members
        if member_ids:  # Only create if there are members assigned
            instance = WorkflowStageInstance(
                section_id=section_id,
                workflow_stage_id=stage.id,
                member_ids=member_ids,
                status=WorkflowStatus.NOT_STARTED,
                additional_metadata={}
            )
            db_session.add(instance)
            workflow_instances.append(instance)
    
    return workflow_instances



async def handler(form: EditSectionForm, db: DBSession):
    try:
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
        
        print("protocol found")
        # Find the existing protocol section
        section_query = select(ProtocolSections).where(
            ProtocolSections.id == form.section_id,
            ProtocolSections.protocol_id == form.protocol_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol section not found or access denied",
                data=None
            )
        print("protocol section found")
        # Check if section type change would create a duplicate
        if form.section_type is not None and form.section_type != section.section_type:
            if isinstance(form.section_type, str):
                try:
                    section_type = SectionType(form.section_type)
                except ValueError:
                    raise Exception(f"Invalid Section type: {form.section_type}")
            else:
                section_type = form.section_type

            duplicate_check_query = select(ProtocolSections).where(
                ProtocolSections.protocol_id == form.protocol_id,
                ProtocolSections.section_type == section_type,
                ProtocolSections.id != form.section_id
            )
            duplicate_result = await db.execute(duplicate_check_query)
            duplicate_section = duplicate_result.scalar_one_or_none()
            

            if duplicate_section:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Section of type '{form.section_type.value}' already exists for this protocol",
                    data=None
                )
        
        # Update protocol section fields if provided
        if form.section_type is not None:
            print("updating section type")
            # section type filter - convert strings to enum values
            if isinstance(form.section_type, str):
                try:
                    section_type = SectionType(form.section_type)
                except ValueError:
                    raise Exception(f"Invalid section status: {form.section_type}")
            else:
                section_type = form.section_type

            section.section_type = section_type
        if form.title is not None:
            section.title = form.title
        if form.status is not None:
            print("updating section status")
            # Status filter - convert strings to enum values
            if isinstance(form.status, str):
                try:
                    status = SectionStatus(form.status)
                except ValueError:
                    raise Exception(f"Invalid section status: {form.status}")
            else:
                status = form.status

            section.status = status

        if form.tags is not None:
            section.tags = form.tags
        if form.notes is not None:
            section.notes = form.notes

        # Handle workflow assignments update
        workflow_instances = []
        if form.workflow_assignments is not None:
            print("updating workflow assignments")
            workflow_instances = await update_workflow_instances(
                db, form.section_id, form.workflow_assignments
            )
            await db.flush()  # Flush to get workflow instance IDs
            print(f"updated {len(workflow_instances)} workflow instances")
        
        print("all done")
        # Handle additional background information
        if form.additional_background is not None:
            # Check if background info already exists
            info_query = select(ProtocolSectionInfo).where(
                ProtocolSectionInfo.section_id == form.section_id,
                ProtocolSectionInfo.protocol_id == form.protocol_id,
                ProtocolSectionInfo.info_type == "background"
            )
            info_result = await db.execute(info_query)
            existing_info = info_result.scalar_one_or_none()
            
            if existing_info:
                # Update existing info
                existing_info.info_content = form.additional_background
            else:
                # Create new info record
                new_info = ProtocolSectionInfo(
                    protocol_id=form.protocol_id,
                    section_id=form.section_id,
                    info_type="background",
                    info_content=form.additional_background
                )
                db.add(new_info)
        
        # Commit all changes
        await db.commit()

        # Refresh to get updated data
        await db.refresh(section)
        for instance in workflow_instances:
            await db.refresh(instance)

        # Get workflow stages if instances were updated
        workflow_responses = []
        if form.workflow_assignments is not None:
            # Get stages for response
            workflow_definition = await get_default_workflow_definition(db)
            if workflow_definition:
                workflow_stages = await get_workflow_stages(db, workflow_definition.id)
                stage_dict = {stage.id: stage for stage in workflow_stages}
                
                for instance in workflow_instances:
                    stage = stage_dict.get(instance.workflow_stage_id)
                    if stage:
                        workflow_responses.append(WorkflowInstanceResponse(
                            id=instance.id,
                            workflow_stage_id=instance.workflow_stage_id,
                            stage_name=stage.stage_name,
                            stage_type=stage.stage_type.value,
                            stage_order=stage.stage_order,
                            member_ids=instance.member_ids or [],
                            status=instance.status.value
                        ))
        
        # Prepare response with updated section info
        section_info_dict = None
        if form.additional_background is not None:
            section_info_dict = {
                "info_type": "background",
                "info_content": form.additional_background
            }
        
        response = EditProtocolSectionResponse(
            id=section.id,
            protocol_id=section.protocol_id,
            section_type=section.section_type.value,
            title=section.title,
            status=section.status.value,
            updated_at=section.updated_at.isoformat(),
            section_info=section_info_dict,
            workflow_instances=workflow_responses
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol section updated successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error updating protocol section: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating protocol section: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test edit by section ID
    request = EditSectionForm(
        org_id=1,
        user_id=1,
        protocol_id=4,
        section_id=8,
        section_type="eligibility_criteria",
        title="Updated Eligibility Criteria",
        status="not_started",
        additional_background="Updated background information for eligibility criteria.",
        tags=["oncology", "phase-3", "updated"],
        notes="Updated section with new requirements",
        workflow_assignments={
            "submit_member_ids": [8],
            "review_member_ids": [9, 10, 11],
            "approval_member_ids": [12]
        }
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Edit by ID result:", result)