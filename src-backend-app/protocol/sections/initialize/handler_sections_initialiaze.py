from typing import List, Dict, Any, Optional
from pathlib import Path
from pydantic import BaseModel, Field
import json
import logging
import os

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.sections import (
    SectionList, SectionInfo, SectionAgentRelation
)
from common.sqlalchemy_models.protocol.approval import (
    WorkflowDefinition, WorkflowStage, WorkflowStageInstance
)
from common.sqlalchemy_models.protocol.agent import AgentMaster
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.enum import (
    SectionType, SectionStatus, WorkflowType, WorkflowStageType, WorkflowStatus, AgentType
)
from sqlalchemy import select, func, and_

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeSectionForm(BaseModel):
    """Request model for creating protocol sections"""
    user_id: Optional[int] = Field(None, description="User ID of the person creating the section")
    org_id: Optional[int] = Field(None, description="Organization ID")
    protocol_id: int = Field(..., description="Protocol ID")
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


async def load_sections_config() -> Dict[str, Any]:
    """Load sections configuration from JSON file"""
    try:
        current_dir = Path(__file__).parent
        config_file = current_dir / "sections_init.json"
        
        with open(config_file, 'r') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded sections configuration from {config_file}")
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


async def validate_protocol_exists(db: DBSession, protocol_id: int, org_id: Optional[int] = None) -> Optional[MyProtocol]:
    """
    Validate that the protocol exists and optionally belongs to the specified organization
    Returns the protocol if valid, None otherwise
    """
    conditions = [MyProtocol.id == protocol_id]
    
    if org_id is not None:
        conditions.append(MyProtocol.org_id == org_id)
    
    query = select(MyProtocol).where(and_(*conditions))
    result = await db.execute(query)
    protocol = result.scalar_one_or_none()
    
    if not protocol:
        if org_id is not None:
            logger.error(f"Protocol {protocol_id} not found for organization {org_id}")
        else:
            logger.error(f"Protocol {protocol_id} not found")
    
    return protocol


async def check_section_exists(db: DBSession, protocol_id: int, section_type: SectionType) -> bool:
    """Check if a section already exists for this protocol and type"""
    query = select(SectionList).where(
        SectionList.protocol_id == protocol_id,
        SectionList.section_type == section_type
    )
    result = await db.execute(query)
    existing_section = result.scalar_one_or_none()
    return existing_section is not None


async def get_protocol_workflow_definition(db: DBSession, protocol_id: int) -> Optional[WorkflowDefinition]:
    """Get the workflow definition for a specific protocol"""
    query = select(WorkflowDefinition).join(
        MyProtocol, MyProtocol.workflow_definition_id == WorkflowDefinition.id
    ).where(
        MyProtocol.id == protocol_id,
        WorkflowDefinition.is_active == True
    )
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def get_workflow_stages_for_protocol(db: DBSession, protocol_id: int) -> List[WorkflowStage]:
    """Get workflow stages for a specific protocol ordered by stage_order"""
    query = select(WorkflowStage).join(
        MyProtocol, MyProtocol.workflow_definition_id == WorkflowStage.workflow_definition_id
    ).where(
        MyProtocol.id == protocol_id
    ).order_by(WorkflowStage.stage_order)
    result = await db.execute(query)
    return result.scalars().all()


async def get_agent_master(db: DBSession, agent_type: AgentType) -> Optional[AgentMaster]:
    """Get agent master by type"""
    query = select(AgentMaster).where(
        AgentMaster.agent_type == agent_type,
        AgentMaster.is_active == True
    )
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def create_section_agent_relations(
    db: DBSession,
    protocol_id: int,
    section_id: int,
    agent_assignments: List[Dict[str, Any]]
) -> List[SectionAgentRelation]:
    """Create section-agent relations based on assignments"""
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
            
        is_primary = assignment.get("is_primary", False)
        
        instance_config = {
            "agent_type": agent_type_str
        }       
        # Add any other metadata that might be needed in the future
        additional_config = assignment.get("additional_config", {})
        instance_config.update(additional_config)
            
        relation = SectionAgentRelation(
            protocol_id=protocol_id,
            section_id=section_id,
            agent_master_id=agent_master.id,
            instance_description=assignment.get("instance_description"),
            system_prompt=agent_master.default_system_prompt,
            model_id=agent_master.default_model_id,
            max_tokens=agent_master.default_max_tokens,
            temperature=agent_master.default_temperature,
            is_primary=is_primary,
            instance_config=instance_config
        )
        
        db.add(relation)
        relations.append(relation)
    
    return relations


async def create_workflow_instances_empty(
    db: DBSession,
    protocol_id: int,
    section_id: int, 
    workflow_stages: List[WorkflowStage]
) -> List[WorkflowStageInstance]:
    """Create workflow stage instances for the section with empty member lists"""
    workflow_instances = []
    
    for stage in workflow_stages:
        instance = WorkflowStageInstance(
            protocol_id=protocol_id,
            section_id=section_id,
            workflow_stage_id=stage.id,
            member_ids=[],  # Start with empty member list
            status=WorkflowStatus.NOT_STARTED,
            additional_metadata={}
        )
        
        db.add(instance)
        workflow_instances.append(instance)
    
    return workflow_instances


async def create_section_from_config(
    db: DBSession,
    form: InitializeSectionForm,
    section_definition: Dict[str, Any]
) -> Dict[str, Any]:
    """Create a complete section with all its relations"""
    
    # Validate protocol exists and belongs to organization
    protocol = await validate_protocol_exists(db, form.protocol_id, form.org_id)
    if not protocol:
        error_msg = f"Protocol {form.protocol_id}"
        if form.org_id:
            error_msg += f" not found for organization {form.org_id}"
        else:
            error_msg += " not found"
        raise ValueError(error_msg)
    
    # Check if section already exists
    section_exists = await check_section_exists(db, form.protocol_id, form.section_type)
    if section_exists:
        return {
            "section_type": form.section_type.value,
            "action": "skipped",
            "reason": "already_exists",
            "agent_relations_created": 0,
            "workflow_instances_created": 0
        }
    
    # Create the section
    new_section = SectionList(
        protocol_id=form.protocol_id,
        section_type=form.section_type,
        section_number=section_definition["section_number"],
        title=section_definition["title"],
        status=SectionStatus.NOT_STARTED,
        tags=form.tags or [],
        notes=form.notes
    )
    
    db.add(new_section)
    await db.flush()  # Get the section ID
    
    # Create section info if background provided
    if form.additional_background:
        section_info = SectionInfo(
            protocol_id=form.protocol_id,
            section_id=new_section.id,
            info_type="background",
            info_content=form.additional_background
        )
        db.add(section_info)
    
    # Create agent relations
    agent_assignments = section_definition.get("default_agent_assignments", [])
    agent_relations = await create_section_agent_relations(
        db, form.protocol_id, new_section.id, agent_assignments
    )
    
    # Get workflow stages from protocol's workflow definition and create instances with empty member lists
    workflow_stages = await get_workflow_stages_for_protocol(db, form.protocol_id)
    workflow_instances = []
    
    if workflow_stages:
        workflow_instances = await create_workflow_instances_empty(
            db, form.protocol_id, new_section.id, workflow_stages
        )
    else:
        logger.warning(f"No workflow stages found for protocol {form.protocol_id}. Section created without workflow instances.")
    
    await db.flush()
    
    return {
        "section_type": form.section_type.value,
        "action": "created",
        "section_id": new_section.id,
        "agent_relations_created": len(agent_relations),
        "workflow_instances_created": len(workflow_instances)
    }


async def handler(form: InitializeSectionForm, db: DBSession):
    """Main handler for creating protocol sections"""
    try:
        config_data = await load_sections_config()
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


if __name__ == "__main__":
    if not os.environ.get('TYPE'):
        os.environ['TYPE'] = 'website'
    from common.utils.utils_test import test_handler
    
    # Test section creation
    request = InitializeSectionForm(
        user_id=55,
        org_id=1,
        protocol_id=1,
        section_type="objectives_endpoints",
        additional_background="This section will establish primary and secondary objectives and endpoints.",
        tags=["diabetes", "phase-2"],
        notes="Objectives and endpoints definition"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("=== Create Section ===")
    print(result)