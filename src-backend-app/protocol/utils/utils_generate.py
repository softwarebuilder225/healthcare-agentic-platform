"""
Document Generation Agent for Protocol Word Documents - Database-Driven Configuration
"""
import os
import json
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime
from pathlib import Path
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from docx import Document
from docx.shared import Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE

from protocol._agents._base import BaseSectionAgent, SectionAgentDeps
from protocol._agents._agent_config import AgentConfigManager, AgentConfigurationError
from common.models.protocol.section_models import GatheredInformation

logger = logging.getLogger(__name__)


class DocumentGenerationDeps(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    
    db_session: AsyncSession
    template_directory: str
    output_directory: str


class DocumentSection(BaseModel):
    section_name: str
    content: Dict[str, Any]
    template_mapping: Dict[str, str]


class DocumentGenerationAgent(BaseSectionAgent):
    """Document generation agent using database-driven configuration"""
    
    def __init__(self):
        super().__init__("document_generation", str)
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for document generation"""
        return [
            "protocol_sections",
            "template_id",
            "output_format",
            "document_metadata"
        ]
    
    async def _register_section_tools(self):
        """Register document generation tools"""
        
        @self._agent_instance.tool(
            description="Format objectives and endpoints section for Word document"
        )
        async def format_objectives_endpoints(
            ctx: RunContext[SectionAgentDeps],
            section_data: Dict[str, Any] = Field(description="Section data to format")
        ) -> str:
            """Format objectives and endpoints section for Word document"""
            
            formatted_text = "# STUDY OBJECTIVES AND ENDPOINTS\n\n"
            
            # Primary Objectives
            formatted_text += "## Primary Objectives\n"
            for i, objective in enumerate(section_data.get("primary_objectives", []), 1):
                formatted_text += f"{i}. {objective}\n"
            
            # Secondary Objectives
            if section_data.get("secondary_objectives"):
                formatted_text += "\n## Secondary Objectives\n"
                for i, objective in enumerate(section_data.get("secondary_objectives", []), 1):
                    formatted_text += f"{i}. {objective}\n"
            
            # Primary Endpoints
            formatted_text += "\n## Primary Endpoints\n"
            for i, endpoint in enumerate(section_data.get("primary_endpoints", []), 1):
                formatted_text += f"{i}. {endpoint.get('description', '')}\n"
                if endpoint.get('rationale'):
                    formatted_text += f"   Rationale: {endpoint['rationale']}\n"
            
            # Secondary Endpoints
            if section_data.get("secondary_endpoints"):
                formatted_text += "\n## Secondary Endpoints\n"
                for i, endpoint in enumerate(section_data.get("secondary_endpoints", []), 1):
                    formatted_text += f"{i}. {endpoint.get('description', '')}\n"
                    if endpoint.get('rationale'):
                        formatted_text += f"   Rationale: {endpoint['rationale']}\n"
            
            return formatted_text
        
        @self._agent_instance.tool(
            description="Format study design section for Word document"
        )
        async def format_study_design(
            ctx: RunContext[SectionAgentDeps],
            section_data: Dict[str, Any] = Field(description="Section data to format")
        ) -> str:
            """Format study design section for Word document"""
            
            formatted_text = "# STUDY DESIGN\n\n"
            
            # Study Overview
            formatted_text += f"## Study Overview\n"
            formatted_text += f"This is a {section_data.get('study_type', '')} "
            formatted_text += f"{section_data.get('study_phase', '')} study with a "
            formatted_text += f"{section_data.get('blinding_strategy', '')} design.\n\n"
            
            # Design Details
            formatted_text += f"**Study Type:** {section_data.get('study_type', '')}\n"
            formatted_text += f"**Study Phase:** {section_data.get('study_phase', '')}\n"
            formatted_text += f"**Allocation:** {section_data.get('allocation_method', '')}\n"
            formatted_text += f"**Blinding:** {section_data.get('blinding_strategy', '')}\n"
            formatted_text += f"**Number of Arms:** {section_data.get('number_of_arms', '')}\n"
            formatted_text += f"**Treatment Duration:** {section_data.get('treatment_duration', '')}\n"
            formatted_text += f"**Follow-up Duration:** {section_data.get('follow_up_duration', '')}\n\n"
            
            # Study Rationale
            if section_data.get('study_rationale'):
                formatted_text += f"## Study Rationale\n{section_data['study_rationale']}\n\n"
            
            return formatted_text
        
        @self._agent_instance.tool(
            description="Format eligibility criteria section for Word document"
        )
        async def format_eligibility_criteria(
            ctx: RunContext[SectionAgentDeps],
            section_data: Dict[str, Any] = Field(description="Section data to format")
        ) -> str:
            """Format eligibility criteria section for Word document"""
            
            formatted_text = "# SUBJECT ELIGIBILITY CRITERIA\n\n"
            
            # Target Population
            formatted_text += f"## Target Population\n"
            formatted_text += f"{section_data.get('target_population', '')}\n\n"
            
            # Age Range
            age_range = section_data.get('age_range', {})
            if age_range:
                min_age = age_range.get('min_age', '')
                max_age = age_range.get('max_age', '')
                if min_age and max_age:
                    formatted_text += f"**Age Range:** {min_age} to {max_age} years\n\n"
                elif min_age:
                    formatted_text += f"**Minimum Age:** {min_age} years\n\n"
            
            # Inclusion Criteria
            formatted_text += "## Inclusion Criteria\n"
            formatted_text += "Subjects must meet all of the following criteria to be eligible for study participation:\n\n"
            for i, criterion in enumerate(section_data.get('inclusion_criteria', []), 1):
                formatted_text += f"{i}. {criterion}\n"
            
            # Exclusion Criteria
            formatted_text += "\n## Exclusion Criteria\n"
            formatted_text += "Subjects meeting any of the following criteria will be excluded from study participation:\n\n"
            for i, criterion in enumerate(section_data.get('exclusion_criteria', []), 1):
                formatted_text += f"{i}. {criterion}\n"
            
            return formatted_text
        
        @self._agent_instance.tool(
            description="Format study intervention section for Word document"
        )
        async def format_study_intervention(
            ctx: RunContext[SectionAgentDeps],
            section_data: Dict[str, Any] = Field(description="Section data to format")
        ) -> str:
            """Format study intervention section for Word document"""
            
            formatted_text = "# STUDY INTERVENTION\n\n"
            
            # Investigational Product
            ip = section_data.get('investigational_product', {})
            if ip:
                formatted_text += "## Investigational Product\n"
                formatted_text += f"**Name:** {ip.get('name', '')}\n"
                formatted_text += f"**Type:** {ip.get('type', '')}\n"
                formatted_text += f"**Description:** {ip.get('description', '')}\n"
                if ip.get('dosage'):
                    formatted_text += f"**Dosage:** {ip['dosage']}\n"
                if ip.get('route_of_administration'):
                    formatted_text += f"**Route:** {ip['route_of_administration']}\n"
                formatted_text += "\n"
            
            # Treatment Arms
            if section_data.get('treatment_arms'):
                formatted_text += "## Treatment Arms\n"
                for i, arm in enumerate(section_data['treatment_arms'], 1):
                    formatted_text += f"### Arm {i}: {arm.get('arm_name', '')}\n"
                    formatted_text += f"{arm.get('arm_description', '')}\n\n"
                    
                    if arm.get('interventions'):
                        for intervention in arm['interventions']:
                            formatted_text += f"- {intervention.get('name', '')}"
                            if intervention.get('dosage'):
                                formatted_text += f" ({intervention['dosage']})"
                            formatted_text += "\n"
                    formatted_text += "\n"
            
            # Dose Rationale
            if section_data.get('dose_rationale'):
                formatted_text += f"## Dose Rationale\n{section_data['dose_rationale']}\n\n"
            
            return formatted_text
        
        @self._agent_instance.tool(
            description="Create schedule of activities table for Word document"
        )
        async def create_schedule_table(
            ctx: RunContext[SectionAgentDeps],
            section_data: Dict[str, Any] = Field(description="Schedule data to format")
        ) -> str:
            """Create schedule of activities table"""
            
            formatted_text = "# SCHEDULE OF ACTIVITIES\n\n"
            
            # Study Periods
            formatted_text += "## Study Periods\n"
            for period in section_data.get('study_periods', []):
                formatted_text += f"- {period}\n"
            formatted_text += "\n"
            
            # Visit Schedule
            if section_data.get('study_visits'):
                formatted_text += "## Visit Schedule\n\n"
                formatted_text += "| Visit | Timing | Procedures |\n"
                formatted_text += "|-------|--------|------------|\n"
                
                for visit in section_data['study_visits']:
                    visit_name = visit.get('visit_name', '')
                    timing = visit.get('timing', '')
                    procedures = ', '.join(visit.get('procedures', []))
                    formatted_text += f"| {visit_name} | {timing} | {procedures} |\n"
            
            return formatted_text

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> str:
        """Generate complete document from protocol sections"""
        return "Document generation completed successfully."


class DocumentGenerationService:
    """Service for generating protocol documents with database-driven agent configuration"""
    
    def __init__(
        self,
        db_session: AsyncSession,
        template_directory: str,
        output_directory: str
    ):
        self.db_session = db_session
        self.template_directory = template_directory
        self.output_directory = output_directory
        self._agent_instance = None
    
    async def _get_configured_agent(self) -> tuple[Agent, SectionAgentDeps]:
        """Get document generation agent with database configuration"""
        try:
            from protocol.utils.utils_knowledge_base import KnowledgeBaseService
            from protocol._agents._base import create_agent_with_config
            
            # Create knowledge service (required for agent dependencies)
            knowledge_service = KnowledgeBaseService(self.db_session, user_id=1, protocol_id=None)
            
            # Create agent with database configuration
            agent_class = DocumentGenerationAgent()
            agent, deps = await create_agent_with_config(
                agent_class=agent_class,
                db_session=self.db_session,
                protocol_id=1,  # Use default protocol or make configurable
                section_id=1,   # Use appropriate section ID
                conversation_id=1,  # Use appropriate conversation ID
                knowledge_service=knowledge_service
            )
            
            return agent, deps
            
        except AgentConfigurationError as e:
            logger.error(f"Document generation agent configuration error: {e}")
            raise
        except Exception as e:
            logger.error(f"Error getting document generation agent: {e}")
            raise AgentConfigurationError(f"Failed to configure document generation agent: {str(e)}")
    
    async def generate_protocol_document(
        self,
        protocol_id: str,
        template_id: str,
        sections_to_include: List[str] = None
    ) -> str:
        """Generate a complete protocol Word document"""
        
        try:
            # Get configured agent
            agent, deps = await self._get_configured_agent()
            
            # Get all approved sections
            approved_sections = await self._get_approved_sections(protocol_id)
            
            # Load template
            template_path = os.path.join(self.template_directory, f"{template_id}.docx")
            doc = Document(template_path) if os.path.exists(template_path) else Document()
            
            # Protocol header information
            await self._add_protocol_header(doc, protocol_id)
            
            # Add each section using the configured agent
            for section in approved_sections:
                await self._add_section_to_document(doc, section, agent, deps)
            
            # Save document
            output_filename = f"protocol_{protocol_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
            output_path = os.path.join(self.output_directory, output_filename)
            
            doc.save(output_path)
            
            # Save generation record
            await self._save_generation_record(protocol_id, template_id, output_path)
            
            return output_path
            
        except Exception as e:
            logger.error(f"Error generating protocol document: {e}")
            raise
    
    async def _get_approved_sections(self, protocol_id: str) -> List[Dict[str, Any]]:
        """Get all approved sections for a protocol"""
        
        # Mock implementation - replace with actual imports and queries
        return [
            {
                "section_type": "objectives_endpoints",
                "content": {"primary_objectives": ["Sample objective"], "primary_endpoints": []},
                "created_at": datetime.now()
            }
        ]
    
    async def _add_protocol_header(self, doc: Document, protocol_id: str):
        """Add protocol header information"""
        
        # Mock protocol data - replace with actual database query
        protocol_data = {
            "title": "Sample Protocol",
            "molecule_name": "Sample Molecule",
            "indication": "Sample Indication",
            "study_phase": "Phase II",
            "sponsor": "Sample Sponsor"
        }
        
        # Title page
        title_paragraph = doc.add_paragraph()
        title_run = title_paragraph.add_run(protocol_data["title"])
        title_run.bold = True
        title_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        
        # Protocol information
        doc.add_paragraph()
        doc.add_paragraph(f"Investigational Product: {protocol_data['molecule_name']}")
        doc.add_paragraph(f"Indication: {protocol_data['indication']}")
        doc.add_paragraph(f"Study Phase: {protocol_data['study_phase']}")
        doc.add_paragraph(f"Sponsor: {protocol_data['sponsor']}")
        doc.add_paragraph(f"Protocol Version: 1.0")
        doc.add_paragraph(f"Date: {datetime.now().strftime('%B %d, %Y')}")
        
        # Page break
        doc.add_page_break()
    
    async def _add_section_to_document(
        self,
        doc: Document,
        section: Dict[str, Any],
        agent: Agent,
        deps: SectionAgentDeps
    ):
        """Add a formatted section to the document using database-configured agent"""
        
        section_type = section["section_type"]
        content = section["content"]
        
        try:
            # Use the configured agent with proper model from database
            if section_type == "objectives_endpoints":
                formatted_content = await agent.run(
                    f"Format objectives and endpoints section: {json.dumps(content)}",
                    deps=deps
                )
            elif section_type == "study_design":
                formatted_content = await agent.run(
                    f"Format study design section: {json.dumps(content)}",
                    deps=deps
                )
            elif section_type == "eligibility_criteria":
                formatted_content = await agent.run(
                    f"Format eligibility criteria section: {json.dumps(content)}",
                    deps=deps
                )
            elif section_type == "study_intervention":
                formatted_content = await agent.run(
                    f"Format study intervention section: {json.dumps(content)}",
                    deps=deps
                )
            elif section_type == "schedule_activities":
                formatted_content = await agent.run(
                    f"Create schedule table: {json.dumps(content)}",
                    deps=deps
                )
            else:
                formatted_content = f"# {section_type.upper()}\n\n{json.dumps(content, indent=2)}"
            
            # Convert markdown-style formatting to Word formatting
            content_str = formatted_content.data if hasattr(formatted_content, 'data') else str(formatted_content)
            self._add_formatted_text_to_doc(doc, content_str)
            
        except Exception as e:
            logger.error(f"Error formatting section {section_type}: {e}")
            # Fallback formatting
            fallback_content = f"# {section_type.upper()}\n\n{json.dumps(content, indent=2)}"
            self._add_formatted_text_to_doc(doc, fallback_content)
        
        # Add page break between major sections
        doc.add_page_break()
    
    def _add_formatted_text_to_doc(self, doc: Document, text: str):
        """Convert markdown-style text to Word document formatting"""
        
        lines = text.split('\n')
        
        for line in lines:
            if line.startswith('# '):
                # Main heading
                heading = doc.add_heading(line[2:], level=1)
            elif line.startswith('## '):
                # Sub heading
                heading = doc.add_heading(line[3:], level=2)
            elif line.startswith('### '):
                # Sub-sub heading
                heading = doc.add_heading(line[4:], level=3)
            elif line.startswith('**') and line.endswith('**'):
                # Bold text
                paragraph = doc.add_paragraph()
                run = paragraph.add_run(line[2:-2])
                run.bold = True
            elif line.startswith('|') and '|' in line[1:]:
                # Table row - simplified table handling
                # In a real implementation, you'd build proper tables
                doc.add_paragraph(line)
            elif line.strip():
                # Regular paragraph
                doc.add_paragraph(line)
            else:
                # Empty line
                doc.add_paragraph()
    
    async def _save_generation_record(
        self,
        protocol_id: str,
        template_id: str,
        output_path: str
    ):
        """Save document generation record to database"""
        
        # Mock implementation - replace with actual database operations
        logger.info(f"Saved generation record: {protocol_id} -> {output_path}")
    
    async def get_available_templates(self) -> List[Dict[str, Any]]:
        """Get list of available document templates"""
        
        # Mock implementation - replace with actual database queries
        return [
            {
                "id": "standard",
                "name": "Standard Protocol Template",
                "description": "Standard clinical trial protocol template"
            }
        ]


async def get_document_service(db: AsyncSession) -> DocumentGenerationService:
    """Factory function to create document generation service"""
    return DocumentGenerationService(
        db_session=db,
        template_directory="/app/templates",
        output_directory="/app/outputs"
    )