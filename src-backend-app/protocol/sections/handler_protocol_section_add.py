import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from sqlalchemy import select, update, delete, desc, asc, func

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import (
    MyProtocol, ProtocolTrialInfo
)
from common.sqlalchemy_models.protocol.sections import (
    ProtocolSections, ProtocolSectionInfo
)
from common.sqlalchemy_models.protocol.enum import (
    SectionType, SectionStatus, WorkflowType, WorkflowStageType, WorkflowStatus
)
from common.sqlalchemy_models.protocol.approval import (
    WorkflowDefinition, WorkflowStage, WorkflowStageInstance
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class WorkflowAssignment(BaseModel):
    """Assignment details for workflow stages"""
    submit_member_ids       : List[int] = Field(..., description="User IDs for initial submit stage")
    review_member_ids       : List[int] = Field(..., description="User IDs for review stage")
    approval_member_ids     : List[int] = Field(..., description="User IDs for final approval stage")

class CreateSectionForm(BaseModel):
    """Request model for creating a new protocol section"""
    
    user_id                 : int = Field(..., description="User ID of the person creating the section")
    org_id                  : int = Field(..., description="Organization ID")
    protocol_id             : int = Field(..., description="Protocol ID")
    section_type            : SectionType = Field(..., description="Section Type")

    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # Addition section information
    additional_background   : Optional[str] = Field(None, description="Additional background information")

    # Workflow assignments
    workflow_assignments    : WorkflowAssignment = Field(..., description="Workflow stage assignments")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "protocol_id": 1,
                "section_type": "eligibility_criteria",
                "addition_background": "Previous studies have shown...",
                "tags": ["oncology", "breast-cancer", "phase-3"],
                "notes": "Initial protocol draft",
                "workflow_assignments": {
                    "submit_member_ids": [101],
                    "review_member_ids": [102, 103],
                    "approval_member_ids": [104],
                }

            }
        }
    }


class WorkflowInstanceResponse(BaseModel):
    """Response model for workflow instance"""
    id: int
    workflow_stage_id: int
    stage_name: str
    stage_type: str
    member_ids: List[int]
    status: str

class ProtocolSectionResponse(BaseModel):
    """Response model for a protocol section"""
    id                      : int
    protocol_id             : int
    status                  : str
    created_at              : str

    # protocol section info
    section_info              : Optional[Dict[str, Any]] = None

    # workflow instances assigned
    workflow_instances      : List[WorkflowInstanceResponse] = Field(default_factory=list)

async def get_protocol(db_session: DBSession, protocol_id: int) -> Optional[MyProtocol]:
    """Get protocol by ID"""
    stmt = select(MyProtocol).where(MyProtocol.id == protocol_id)
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()

async def check_existing_section(db_session: DBSession, protocol_id: int, section_type: SectionType) -> Optional[ProtocolSections]:
    """Check if a section of this type already exists for the protocol"""
    stmt = select(ProtocolSections).where(
        ProtocolSections.protocol_id == protocol_id,
        ProtocolSections.section_type == section_type
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()

def generate_section_number(section_type: SectionType) -> str:
    """Generate section number based on section type"""
    # This is a simple implementation - you might want to make this more sophisticated
    section_mapping = {
        SectionType.OBJECTIVES_ENDPOINTS: "1.0",
        SectionType.STUDY_DESIGN: "2.0",
        SectionType.ELIGIBILITY_CRITERIA: "3.0",
        SectionType.STUDY_INTERVENTION: "4.0",
        SectionType.SCHEDULE_ACTIVITIES: "5.0",
        SectionType.STATISTICAL_CONSIDERATIONS: "6.0"
    }
    return section_mapping.get(section_type, "7.0")

def generate_section_title(section_type: SectionType) -> str:
    """Generate default title based on section type"""
    title_mapping = {
        SectionType.OBJECTIVES_ENDPOINTS: "Objectives and Endpoints",
        SectionType.STUDY_DESIGN: "Study Design",
        SectionType.ELIGIBILITY_CRITERIA: "Eligibility Criteria",
        SectionType.STUDY_INTERVENTION: "Study Intervention",
        SectionType.SCHEDULE_ACTIVITIES: "Schedule of Activities",
        SectionType.STATISTICAL_CONSIDERATIONS: "Statistical Considerations"
    }
    return title_mapping.get(section_type, "Protocol Section")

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

async def create_workflow_instances(
    db_session: DBSession,
    section_id: int,
    workflow_stages: List[WorkflowStage],
    assignments: WorkflowAssignment
) -> List[WorkflowStageInstance]:
    """Create workflow stage instances for the section"""
    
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
        if member_ids:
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


async def handler(form: CreateSectionForm, db: DBSession):
    try:

        # Validate protocol exists
        protocol = await get_protocol(db, form.protocol_id)
        if not protocol:
            raise Exception("Protocol not found")
        
        # Ensure section_type is properly converted to enum object
        if isinstance(form.section_type, str):
            try:
                section_type = SectionType(form.section_type)
            except ValueError:
                raise Exception(f"Invalid Section type: {form.section_type}")
        else:
            section_type = form.section_type
        
        # Check if the section type already exists for this protocol
        existing_section = await check_existing_section(db, form.protocol_id, section_type)
        if existing_section:
            raise Exception(f"Section of type '{section_type.value}' already exists for this protocol")
        
        # Get default workflow definition
        workflow_definition = await get_default_workflow_definition(db)
        if not workflow_definition:
            raise Exception("No default workflow definition found")
        
        # Get workflow stages
        workflow_stages = await get_workflow_stages(db, workflow_definition.id)
        if not workflow_stages:
            raise Exception("No workflow stages found for the workflow definition")
        
        print(f"found {len(workflow_stages)} workflow stages")
        
        # Generate section number and title
        section_number = generate_section_number(section_type)
        section_title = generate_section_title(section_type)

        # Create the protocol section
        new_protocol_section = ProtocolSections(
            protocol_id             = form.protocol_id,
            section_type            = section_type,
            section_number          = section_number,
            title                   = section_title,
            status                  = SectionStatus.NOT_STARTED,
            tags                    = form.tags or [],
            notes                   = form.notes,
        )
        
        db.add(new_protocol_section)
        await db.flush()  # Flush to get the ID

        print(f"created section with id: {new_protocol_section.id}")

        # Create section info if additional background is provided
        section_info_dict = None
        if form.additional_background:
            section_info = ProtocolSectionInfo(
                protocol_id=form.protocol_id,
                section_id=new_protocol_section.id,
                info_type="background",
                info_content=form.additional_background,
            )
            db.add(section_info)
            
            section_info_dict = {
                "info_type": section_info.info_type,
                "info_content": section_info.info_content
            }

        # Create workflow instances
        workflow_instances = await create_workflow_instances(
            db, new_protocol_section.id, workflow_stages, form.workflow_assignments
        )
        
        await db.flush()  # Flush to get workflow instance IDs
        
        print(f"created {len(workflow_instances)} workflow instances")
        
        # Commit all changes
        await db.commit()

        # Refresh to get all data
        await db.refresh(new_protocol_section)
        for instance in workflow_instances:
            await db.refresh(instance)
        
        # Prepare workflow instance responses
        workflow_responses = []
        for instance in workflow_instances:
            # Get stage info
            stage = next((s for s in workflow_stages if s.id == instance.workflow_stage_id), None)
            if stage:
                workflow_responses.append(WorkflowInstanceResponse(
                    id=instance.id,
                    workflow_stage_id=instance.workflow_stage_id,
                    stage_name=stage.stage_name,
                    stage_type=stage.stage_type.value,
                    member_ids=instance.member_ids,
                    status=instance.status.value
                ))

        # Prepare response
        response = ProtocolSectionResponse(
            id=new_protocol_section.id,
            protocol_id=new_protocol_section.protocol_id,
            status=new_protocol_section.status.value,
            created_at=new_protocol_section.created_at.isoformat(),
            section_info=section_info_dict,
            workflow_instances=workflow_responses
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Protocol section created successfully with {len(workflow_instances)} workflow assignments",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error creating protocol section: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error creating protocol section: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # request = CreateSectionForm(
    #     user_id=1,
    #     org_id=1,
    #     protocol_id=4,
    #     section_type="statistical_considerations",
    #     additional_background="This section will outline the statistical analysis plan, sample size calculations, power analysis, and methods for handling missing data and interim analyses.",
    #     tags=["oncology", "phase-3"],
    #     notes="Statistical methodology and analysis plan",
    #     workflow_assignments={
    #         "submit_member_ids": [8],
    #         "review_member_ids": [9, 10],
    #         "approval_member_ids": [11],
    #     }
    # )
    
    # result = test_handler(handler, request, stage='dev')
    # print(result)


    # # OBJECTIVES_ENDPOINTS
    # request_objectives = CreateSectionForm(
    #     user_id=1,
    #     org_id=1,
    #     protocol_id=4,
    #     section_type="objectives_endpoints",
    #     additional_background="This section will define the primary and secondary objectives for the clinical trial, along with corresponding endpoints to measure efficacy and safety outcomes.",
    #     tags=["oncology", "phase-3"],
    #     notes="Initial section creation for protocol feasibility review"
    #     workflow_assignments={
    #         "submit_member_ids": [8],
    #         "review_member_ids": [9, 10],
    #         "approval_member_ids": [11],
    #     }    
    # )

    # # STUDY_DESIGN
    # request_study_design = CreateSectionForm(
    #     user_id=1,
    #     org_id=1,
    #     protocol_id=4,
    #     section_type="study_design",
    #     additional_background="This section will outline the overall study design including randomization strategy, blinding procedures, study phases, and treatment allocation methodology.",
    #     tags=["oncology", "phase-3"],
    #     notes="Study design framework and methodology"
    #     workflow_assignments={
    #         "submit_member_ids": [8],
    #         "review_member_ids": [9, 10],
    #         "approval_member_ids": [11],
    #     }
    # )

    # ELIGIBILITY_CRITERIA
    request = CreateSectionForm(
        user_id=1,
        org_id=1,
        protocol_id=4,
        section_type="eligibility_criteria",
        additional_background="This section will establish inclusion and exclusion criteria for patient enrollment, defining the target population and screening requirements for study participation.",
        tags=["oncology", "phase-3"],
        notes="Patient selection and enrollment criteria",
        workflow_assignments={
                "submit_member_ids": [8],
                "review_member_ids": [9, 10],
                "approval_member_ids": [11]
            }
    )

    # # STUDY_INTERVENTION
    # request_intervention = CreateSectionForm(
    #     user_id=1,
    #     org_id=1,
    #     protocol_id=4,
    #     section_type="study_intervention",
    #     additional_background="This section will detail the investigational treatment, dosing regimens, administration procedures, and any concomitant medications or interventions.",
    #     tags=["oncology", "phase-3"],
    #     notes="Treatment protocol and intervention details"
    #     workflow_assignments={
    #         "submit_member_ids": [8],
    #         "review_member_ids": [9, 10],
    #         "approval_member_ids": [11],
    #     }
    # )

    # # SCHEDULE_ACTIVITIES
    # request_schedule = CreateSectionForm(
    #     user_id=1,
    #     org_id=1,
    #     protocol_id=4,
    #     section_type="schedule_activities",
    #     additional_background="This section will provide a comprehensive timeline of all study visits, assessments, procedures, and data collection points throughout the trial duration.",
    #     tags=["oncology", "phase-3"],
    #     notes="Study timeline and visit schedule"
    #     workflow_assignments={
    #         "submit_member_ids": [8],
    #         "review_member_ids": [9, 10],
    #         "approval_member_ids": [11],
    #     }
    # )

    # # STATISTICAL_CONSIDERATIONS
    # request_statistical = CreateSectionForm(
    #     user_id=1,
    #     org_id=1,
    #     protocol_id=4,
    #     section_type="statistical_considerations",
    #     additional_background="This section will outline the statistical analysis plan, sample size calculations, power analysis, and methods for handling missing data and interim analyses.",
    #     tags=["oncology", "phase-3"],
    #     notes="Statistical methodology and analysis plan"
    #     workflow_assignments={
    #         "submit_member_ids": [8],
    #         "review_member_ids": [9, 10],
    #         "approval_member_ids": [11],
    #     }
    # )

    result = test_handler(handler, request, stage='dev')
    print(result)
