from typing import List, Dict, Any, Optional
from pathlib import Path
from pydantic import BaseModel, Field
import json
import logging
import os

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialSection, MyTrialSectionContext, MyTrialDeliverable
)
from common.sqlalchemy_models.my_trials._agent.agent import SectionAgentSettings, AgentMaster
# TODO: Refactor to use MyTrialStage and RefStages instead
# from common.sqlalchemy_models.my_trials._main.approval import (
#     WorkflowDefinition, WorkflowStage, WorkflowStageInstance
# )
from common.sqlalchemy_models.my_trials._main.enum import (
    SectionStatus, SectionType, WorkflowType, WorkflowStageType, WorkflowStatus
)
from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentType
)
from sqlalchemy import select, func, and_

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeSectionForm(BaseModel):
    """Request model for creating deliverable sections"""
    user_id: Optional[int] = Field(None, description="User ID of the person creating the section")
    org_id: Optional[int] = Field(None, description="Organization ID")
    deliverable_id: int = Field(..., description="Deliverable ID")
    section_type: SectionType = Field(..., description="Section Type")
    
    tags: Optional[List[str]] = Field(None, description="Tags for categorization")
    notes: Optional[str] = Field(None, description="Additional notes")
    additional_background: Optional[str] = Field(None, description="Additional background information")


class SectionInitResponse(BaseModel):
    """Response model for section initialization"""
    sections_created: int
    agent_relations_created: int
    workflow_instances_created: int
    message: str
    details: List[Dict[str, Any]]


async def load_sections_config(deliverable_uq_id: str) -> Dict[str, Any]:
    """Load sections configuration from JSON file based on deliverable type"""
    try:
        current_dir = Path(__file__).parent
        
        # Determine which config file to load based on deliverable type
        if deliverable_uq_id == "full_protocol":
            config_file = current_dir / "sections_init_protocol.json"
        elif deliverable_uq_id == "clinical_study_report":
            config_file = current_dir / "sections_init_csr.json"
        else:
            # For other deliverable types, return empty config (no sections to initialize)
            logger.info(f"No section configuration for deliverable type: {deliverable_uq_id}")
            return {"section_definitions": []}
        
        with open(config_file, 'r') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded sections configuration from {config_file} for deliverable type {deliverable_uq_id}")
        return config_data
    
    except FileNotFoundError:
        logger.error(f"Sections configuration file not found: {config_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in sections configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading sections configuration: {str(e)}")
        raise


async def get_section_definition(config_data: Dict[str, Any], section_type: SectionType) -> Optional[Dict[str, Any]]:
    """Get section definition from config"""
    section_definitions = config_data.get("section_definitions", [])
    for definition in section_definitions:
        if definition["section_type"] == section_type.value:
            return definition
    return None


async def validate_deliverable_exists(db: DBSession, deliverable_id: int, org_id: Optional[int] = None) -> Optional[tuple[MyTrialDeliverable, str]]:
    """
    Validate that the deliverable exists and optionally belongs to the specified organization
    Returns tuple of (deliverable, deliverable_uq_id) if valid, None otherwise
    """
    conditions = [MyTrialDeliverable.id == deliverable_id]
    
    if org_id is not None:
        conditions.append(MyTrialDeliverable.org_id == org_id)
    
    query = select(MyTrialDeliverable).where(and_(*conditions))
    result = await db.execute(query)
    deliverable = result.scalar_one_or_none()
    
    if not deliverable:
        if org_id is not None:
            logger.error(f"Deliverable {deliverable_id} not found for organization {org_id}")
        else:
            logger.error(f"Deliverable {deliverable_id} not found")
        return None
    
    # Get deliverable_uq_id from the MyTrialDeliverable table
    deliverable_uq_id = deliverable.deliverable_uq_id.value
    
    return (deliverable, deliverable_uq_id)


async def check_section_exists(db: DBSession, deliverable_id: int, section_type: SectionType) -> bool:
    """Check if a section already exists for this deliverable and type"""
    query = select(MyTrialSection).where(
        MyTrialSection.deliverable_id == deliverable_id,
        MyTrialSection.section_type == section_type.value
    )
    result = await db.execute(query)
    existing_section = result.scalar_one_or_none()
    return existing_section is not None


# TODO: Refactor to use RefStages instead of deleted WorkflowDefinition
# async def get_deliverable_workflow_definition(db: DBSession, deliverable_id: int) -> Optional[WorkflowDefinition]:
#     """Get the workflow definition for a specific deliverable"""
#     query = select(WorkflowDefinition).join(
#         MyTrialDeliverable, MyTrialDeliverable.workflow_definition_id == WorkflowDefinition.id
#     ).where(
#         MyTrialDeliverable.id == deliverable_id,
#         WorkflowDefinition.is_active == True
#     )
#     result = await db.execute(query)
#     return result.scalar_one_or_none()


# TODO: Refactor to use RefStages instead of deleted WorkflowStage
# async def get_workflow_stages_for_deliverable(db: DBSession, deliverable_id: int) -> List[WorkflowStage]:
#     """Get workflow stages for a specific deliverable ordered by stage_order"""
#     query = select(WorkflowStage).join(
#         MyTrialDeliverable, MyTrialDeliverable.workflow_definition_id == WorkflowStage.workflow_definition_id
#     ).where(
#         MyTrialDeliverable.id == deliverable_id
#     ).order_by(WorkflowStage.stage_order)
#     result = await db.execute(query)
#     return result.scalars().all()


async def get_agent_master(db: DBSession, agent_type: AgentType) -> Optional[AgentMaster]:
    """Get agent master by type"""
    query = select(AgentMaster).where(
        AgentMaster.agent_type == agent_type,
        AgentMaster.is_active == True
    )
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def create_section_agent_settings(
    db: DBSession,
    deliverable_id: int,
    section_id: int,
    agent_assignments: List[Dict[str, Any]]
) -> List[SectionAgentSettings]:
    """
    Create agent settings for a section based on assignments.
    Copies default settings from AgentMaster templates.
    """
    relations = []
    
    for assignment in agent_assignments:
        agent_type_str = assignment["agent_type"]
        try:
            agent_type_enum = AgentType(agent_type_str)
        except ValueError:
            logger.warning(f"Invalid agent type: {agent_type_str}")
            continue
            
        agent_master = await get_agent_master(db, agent_type_enum)
        if not agent_master:
            logger.warning(f"No active agent master found for type: {agent_type_str}")
            continue
        
        instance_config = {
            "agent_type": agent_type_str
        }       
        # Add any other metadata that might be needed in the future
        additional_config = assignment.get("additional_config", {})
        instance_config.update(additional_config)
            
        relation = SectionAgentSettings(
            deliverable_id=deliverable_id,
            section_id=section_id,
            agent_master_id=agent_master.id,
            instance_description=assignment.get("instance_description"),
            system_prompt=agent_master.default_system_prompt,
            model_id=agent_master.default_model_id,
            max_tokens=agent_master.default_max_tokens,
            temperature=agent_master.default_temperature,
            instance_config=instance_config
        )
        
        db.add(relation)
        relations.append(relation)
    
    return relations


# TODO: Refactor to use MyTrialStage instead of deleted WorkflowStageInstance
# async def create_workflow_instances_empty(
#     db: DBSession,
#     deliverable_id: int,
#     section_id: int, 
#     workflow_stages: List[WorkflowStage]
# ) -> List[WorkflowStageInstance]:
#     """Create workflow stage instances for the section with empty member lists"""
#     workflow_instances = []
#     
#     for stage in workflow_stages:
#         instance = WorkflowStageInstance(
#             deliverable_id=deliverable_id,
#             section_id=section_id,
#             workflow_stage_id=stage.id,
#             member_ids=[],  # Start with empty member list
#             status=WorkflowStatus.NOT_STARTED,
#             additional_metadata={}
#         )
#         
#         db.add(instance)
#         workflow_instances.append(instance)
#     
#     return workflow_instances


async def create_section_from_config(
    db: DBSession,
    form: InitializeSectionForm,
    section_definition: Dict[str, Any]
) -> Dict[str, Any]:
    """Create a complete section with all its relations"""
    
    # Validate deliverable exists and belongs to organization
    validation_result = await validate_deliverable_exists(db, form.deliverable_id, form.org_id)
    if not validation_result:
        error_msg = f"Deliverable {form.deliverable_id}"
        if form.org_id:
            error_msg += f" not found for organization {form.org_id}"
        else:
            error_msg += " not found"
        raise ValueError(error_msg)
    
    deliverable, deliverable_uq_id = validation_result
    
    # Check if section already exists
    section_exists = await check_section_exists(db, form.deliverable_id, form.section_type)
    if section_exists:
        return {
            "section_type": form.section_type.value,
            "action": "skipped",
            "reason": "already_exists",
            "agent_relations_created": 0,
            "workflow_instances_created": 0
        }
    
    # Determine if this is a virtual section
    is_virtual = section_definition.get("is_virtual", False)
    
    # Create the section
    new_section = MyTrialSection(
        deliverable_id=form.deliverable_id,
        section_type=form.section_type.value,
        section_name=section_definition["title"],
        section_description=section_definition.get("description"),
        status=SectionStatus.IN_PROGRESS,
        tags=form.tags or [],
        notes=form.notes
    )
    
    db.add(new_section)
    await db.flush()  # Get the section ID
    
    # Create section context if background provided
    if form.additional_background:
        section_context = MyTrialSectionContext(
            section_id=new_section.id,
            info_type="background",
            info_content=form.additional_background
        )
        db.add(section_context)
    
    # Create agent settings
    agent_assignments = section_definition.get("default_agent_assignments", [])
    agent_relations = await create_section_agent_settings(
        db, form.deliverable_id, new_section.id, agent_assignments
    )
    
    # For virtual sections, skip workflow instance creation
    # For regular sections, create workflow instances with empty member lists
    # TODO: Refactor to use MyTrialStage instead
    workflow_instances = []
    # if not is_virtual:
    #     workflow_stages = await get_workflow_stages_for_deliverable(db, form.deliverable_id)
    #     
    #     if workflow_stages:
    #         workflow_instances = await create_workflow_instances_empty(
    #             db, form.deliverable_id, new_section.id, workflow_stages
    #         )
    #     else:
    #         logger.warning(f"No workflow stages found for deliverable {form.deliverable_id}. Section created without workflow instances.")
    
    await db.flush()
    
    return {
        "section_type": form.section_type.value,
        "action": "created",
        "section_id": new_section.id,
        "agent_relations_created": len(agent_relations),
        "workflow_instances_created": len(workflow_instances),
        "is_virtual": is_virtual
    }


async def handler(form: InitializeSectionForm, db: DBSession):
    """Main handler for creating protocol/CSR sections based on deliverable type"""
    try:
        # First validate deliverable and get its type
        validation_result = await validate_deliverable_exists(db, form.deliverable_id, form.org_id)
        if not validation_result:
            error_msg = f"Deliverable {form.deliverable_id}"
            if form.org_id:
                error_msg += f" not found for organization {form.org_id}"
            else:
                error_msg += " not found"
            return StandardResponse(
                status=ResponseStatus.ERROR,
                data=None,
                message=error_msg
            )
        
        deliverable, deliverable_uq_id = validation_result
        
        # Load appropriate config based on deliverable type
        config_data = await load_sections_config(deliverable_uq_id)
        section_definition = await get_section_definition(config_data, form.section_type)
        
        if not section_definition:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                data=None,
                message=f"Section definition not found for type: {form.section_type.value}"
            )
        
        result = await create_section_from_config(db, form, section_definition)
        
        response_data = SectionInitResponse(
            sections_created=1 if result["action"] == "created" else 0,
            agent_relations_created=result["agent_relations_created"],
            workflow_instances_created=result["workflow_instances_created"],
            message=f"Section {result['action']}: {form.section_type.value}",
            details=[result]
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            data=response_data,
            message="Section creation completed successfully"
        )
        
    except ValueError as e:
        logger.error(f"Validation error in section creation handler: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            data=None,
            message=f"Validation error: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error in section creation handler: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            data=None,
            message=f"Failed to create section: {str(e)}"
        )


async def initialize_auto_sections(
    db: DBSession,
    deliverable_id: int,
    org_id: Optional[int] = None
) -> Dict[str, Any]:
    """
    Initialize all sections marked with auto_initialize=true for a deliverable.
    This is typically called when a new deliverable is created to set up virtual sections.
    
    Args:
        db: Database session
        deliverable_id: Deliverable ID to initialize sections for
        org_id: Optional organization ID for validation
    
    Returns:
        Dict with summary of sections created
    """
    try:
        # First validate deliverable and get its type
        validation_result = await validate_deliverable_exists(db, deliverable_id, org_id)
        if not validation_result:
            error_msg = f"Deliverable {deliverable_id}"
            if org_id:
                error_msg += f" not found for organization {org_id}"
            else:
                error_msg += " not found"
            raise ValueError(error_msg)
        
        deliverable, deliverable_uq_id = validation_result
        
        # Load appropriate config based on deliverable type
        config_data = await load_sections_config(deliverable_uq_id)
        section_definitions = config_data.get("section_definitions", [])
        
        # Filter for auto-initialize sections
        auto_sections = [s for s in section_definitions if s.get("auto_initialize", False)]
        
        created_sections = []
        skipped_sections = []
        total_agents = 0
        total_workflows = 0
        
        for section_def in auto_sections:
            try:
                section_type = SectionType(section_def["section_type"])
                
                # Create form for this section
                form = InitializeSectionForm(
                    deliverable_id=deliverable_id,
                    org_id=org_id,
                    section_type=section_type,
                    notes=section_def.get("description")
                )
                
                # Create the section
                result = await create_section_from_config(db, form, section_def)
                
                if result["action"] == "created":
                    created_sections.append({
                        "section_type": result["section_type"],
                        "section_id": result["section_id"],
                        "is_virtual": result.get("is_virtual", False)
                    })
                    total_agents += result["agent_relations_created"]
                    total_workflows += result["workflow_instances_created"]
                    logger.info(f"Auto-initialized section '{section_def['title']}' for deliverable {deliverable_id}")
                else:
                    skipped_sections.append(result["section_type"])
                    
            except ValueError as e:
                logger.error(f"Invalid section type in config: {section_def.get('section_type')}: {str(e)}")
                continue
            except Exception as e:
                logger.error(f"Error auto-initializing section {section_def.get('section_type')}: {str(e)}")
                continue
        
        return {
            "sections_created": len(created_sections),
            "sections_skipped": len(skipped_sections),
            "agent_relations_created": total_agents,
            "workflow_instances_created": total_workflows,
            "created_sections": created_sections,
            "skipped_sections": skipped_sections
        }
        
    except Exception as e:
        logger.error(f"Error in initialize_auto_sections for deliverable {deliverable_id}: {str(e)}")
        raise


if __name__ == "__main__":

    from common.utils.utils_test import test_handler
    
    # Test section creation
    request = InitializeSectionForm(
        user_id=1,
        org_id=1,
        deliverable_id=42,
        section_type="objectives_endpoints",
        # additional_background="This section will establish primary and secondary objectives and endpoints.",
        # tags=["diabetes", "phase-2"],
        # notes="Objectives and endpoints definition"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("=== Create Section ===")
    print(result)