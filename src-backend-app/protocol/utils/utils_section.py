"""
Protocol Section Agents - Specialized agents for each protocol section
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
import json

from common.models.protocol.chat_models import ConversationResponse, ConversationSummaryResponse
from common.models.protocol.section_models import (
    ObjectivesEndpointsSection, StudyDesignSection, EligibilityCriteriaSection,
    StudyInterventionSection, ScheduleActivitiesSection, StatisticalConsiderationsSection, 
    CompletenessAssessment, ObjectiveEndpoint, EndpointType, StudyType, AllocationMethod,
    BlindingType, StudyPhase, AgeRange, GatheredInformation
)

from protocol.utils.utils_knowledge_base import KnowledgeBaseService

# Dependencies for section agents
class SectionAgentDeps(BaseModel):
    db_session           : AsyncSession
    knowledge_service    : KnowledgeBaseService
    conversation_id      : int
    protocol_id          : int

    class Config:
        arbitrary_types_allowed = True

# Global variables to hold agents (lazy initialization)
_objectives_endpoints_agent         : Optional[Agent] = None
_study_design_agent                 : Optional[Agent] = None
_eligibility_criteria_agent         : Optional[Agent] = None
_study_intervention_agent           : Optional[Agent] = None
_schedule_activities_agent          : Optional[Agent] = None
_statistical_considerations_agent   : Optional[Agent] = None
_conversation_summary_agent         : Optional[Agent] = None

def get_objectives_endpoints_agent() -> Agent:
    """Get or create the objectives and endpoints agent"""
    global _objectives_endpoints_agent
    
    if _objectives_endpoints_agent is None:
        _objectives_endpoints_agent = Agent(
            model="gpt-4",
            output_type=ConversationResponse,
            system_prompt="""
            You are an expert in clinical trial objectives and endpoints.
            Help develop clear, measurable, and regulatory-compliant objectives and endpoints.
            
            Key considerations:
            - Primary objectives should be limited (typically 1-2)
            - Endpoints must be measurable and clinically meaningful
            - Align with regulatory guidance for the indication
            - Consider feasibility and timeline
            - Ensure endpoints support the study objectives
            
            Use knowledge base information about the molecule and indication to suggest
            appropriate endpoints based on clinical precedents and regulatory requirements.
            """
        )
        register_objectives_endpoints_tools(_objectives_endpoints_agent)
    
    return _objectives_endpoints_agent

def get_study_design_agent() -> Agent:
    """Get or create the study design agent"""
    global _study_design_agent
    
    if _study_design_agent is None:
        _study_design_agent = Agent(
            model="gpt-4",
            output_type=ConversationResponse,
            system_prompt="""
            You are an expert in clinical trial design methodology.
            Help develop scientifically sound and feasible study designs.
            
            Key considerations:
            - Match design to study objectives and phase
            - Consider regulatory expectations for the indication
            - Ensure appropriate control group and blinding
            - Optimize for recruitment feasibility
            - Balance scientific rigor with practical constraints
            
            Use clinical precedents from the knowledge base to suggest
            appropriate design elements.
            """
        )
        register_study_design_tools(_study_design_agent)
    
    return _study_design_agent

def get_eligibility_criteria_agent() -> Agent:
    """Get or create the eligibility criteria agent"""
    global _eligibility_criteria_agent
    
    if _eligibility_criteria_agent is None:
        _eligibility_criteria_agent = Agent(
            model="anthropic:claude-3-haiku-20240307",
            output_type=ConversationResponse,
            system_prompt="""
            You are an expert in clinical trial eligibility criteria development.
            Create criteria that ensure patient safety while enabling recruitment.
            
            Key considerations:
            - Balance inclusivity with safety
            - Follow regulatory guidance for the indication
            - Consider practical recruitment implications
            - Ensure criteria support study objectives
            - Include appropriate safety exclusions
            
            Use safety information and clinical precedents from the knowledge base
            to inform criteria development.
            """
        )
        register_eligibility_criteria_tools(_eligibility_criteria_agent)
    
    return _eligibility_criteria_agent

def get_study_intervention_agent() -> Agent:
    """Get or create the study intervention agent"""
    global _study_intervention_agent
    
    if _study_intervention_agent is None:
        _study_intervention_agent = Agent(
            model="gpt-4",
            output_type=ConversationResponse,
            system_prompt="""
            You are an expert in clinical trial intervention design.
            Help develop clear, safe, and effective intervention protocols.
            
            Key considerations:
            - Ensure appropriate dosing and administration
            - Consider safety monitoring requirements
            - Align with regulatory guidance
            - Plan for dose modifications and interruptions
            - Consider drug interactions and contraindications
            """
        )
        register_study_intervention_tools(_study_intervention_agent)
    
    return _study_intervention_agent

def get_schedule_activities_agent() -> Agent:
    """Get or create the schedule of activities agent"""
    global _schedule_activities_agent
    
    if _schedule_activities_agent is None:
        _schedule_activities_agent = Agent(
            model="gpt-4",
            output_type=ConversationResponse,
            system_prompt="""
            You are an expert in clinical trial scheduling and assessments.
            Help design comprehensive, feasible schedules of activities.
            
            Key considerations:
            - Balance comprehensive assessment with participant burden
            - Ensure appropriate safety monitoring frequency
            - Align assessment timing with endpoints
            - Consider practical logistics for sites
            - Plan for both treatment and follow-up periods
            """
        )
        register_schedule_activities_tools(_schedule_activities_agent)
    
    return _schedule_activities_agent

def get_statistical_considerations_agent() -> Agent:
    """Get or create the statistical considerations agent"""
    global _statistical_considerations_agent
    
    if _statistical_considerations_agent is None:
        _statistical_considerations_agent = Agent(
            model="gpt-4",
            output_type=ConversationResponse,
            system_prompt="""
            You are an expert in clinical trial biostatistics.
            Help develop appropriate statistical plans and sample size calculations.
            
            Key considerations:
            - Match statistical methods to study objectives and endpoints
            - Calculate appropriate sample sizes with adequate power
            - Plan for interim analyses if needed
            - Consider multiple comparisons and adjustments
            - Ensure regulatory compliance for statistical approaches
            """
        )
        register_statistical_considerations_tools(_statistical_considerations_agent)
    
    return _statistical_considerations_agent

def get_conversation_summary_agent() -> Agent:
    """Get or create the conversation summarization agent"""
    global _conversation_summary_agent
    
    if _conversation_summary_agent is None:
        _conversation_summary_agent = Agent(
            model="anthropic:claude-3-haiku-20240307",
            output_type=ConversationSummaryResponse,
            system_prompt="""
            You are an expert conversation summarization agent for clinical trial protocol development conversations.
            
            Analyze the conversation and return a structured summary with exactly these fields:

            1. **summary_type**: Choose the most appropriate type:
               - "context_window": For ongoing conversations that need context preservation
               - "session_end": For completed discussion sessions
               - "action_items": When conversation focuses on tasks/next steps
               - "user_preferences": When user expresses specific requirements/preferences

            2. **content**: A comprehensive narrative summary covering:
               - Main discussion topics and flow
               - Key decisions made or discussed
               - Important protocol details mentioned
               - Overall progress in section development

            3. **key_topics**: Array of 5-10 main topics discussed (e.g., ["Objectives", "Primary Endpoints", "Inclusion/Exclusion Criteria", "Study Design"])

            4. **important_facts**: Array of critical facts, decisions, or recommendations mentioned (e.g., ["Phase II study recommended", "Primary endpoint should be progression-free survival"])

            5. **user_preferences**: Object containing user requirements and preferences expressed:
               - study_phase: preferred study phase
               - design_preferences: design choices mentioned
               - population: target population preferences
               - timeline: timeline preferences
               - other relevant preferences
            
            Create summaries that will help maintain context in ongoing protocol development conversations.
            """
        )
    
    return _conversation_summary_agent

# Tool registration functions
def register_objectives_endpoints_tools(section_agent: Agent):
    """Register tools for objectives and endpoints agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for objectives and endpoints"""
        required_elements = ["primary_objectives", "primary_endpoints", "indication", "study_phase", "target_population"]
        
        completeness = {}
        for element in required_elements:
            completeness[element] = element in gathered_info and bool(gathered_info[element])
        
        score = sum(completeness.values()) / len(required_elements) if required_elements else 0
        missing = [k for k, v in completeness.items() if not v]
        
        return CompletenessAssessment(
            completeness=completeness,
            score=score,
            missing_elements=missing,
            ready_to_finalize=score >= 0.8,
            recommendations=[f"Please provide information about {element}" for element in missing]
        )
    
    @section_agent.tool
    async def get_knowledge_context(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for objectives and endpoints"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "objectives_endpoints"
        )
    
    @section_agent.tool
    async def suggest_primary_endpoints(
        ctx: RunContext[SectionAgentDeps],
        indication: str,
        study_phase: str
    ) -> List[str]:
        """Suggest appropriate primary endpoints based on indication and phase"""
        
        knowledge_context = await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "objectives_endpoints"
        )
        
        endpoint_suggestions = {
            "Phase I": ["Safety and tolerability", "Maximum tolerated dose", "Pharmacokinetics"],
            "Phase II": ["Efficacy signal", "Response rate", "Progression-free survival"],
            "Phase III": ["Overall survival", "Disease-free survival", "Quality of life"]
        }
        
        base_suggestions = endpoint_suggestions.get(study_phase, [])
        
        # Enhance with indication-specific suggestions from knowledge base
        if knowledge_context.get("status") == "available":
            items = knowledge_context.get("items", [])
            regulatory_endpoints = [
                item["title"] for item in items
                if "endpoint" in item["title"].lower() or "outcome" in item["title"].lower()
            ]
            base_suggestions.extend(regulatory_endpoints[:3])
        
        return base_suggestions
    
    @section_agent.tool
    async def validate_endpoint_feasibility(
        ctx: RunContext[SectionAgentDeps],
        endpoints: List[str],
        study_duration: str
    ) -> Dict[str, str]:
        """Validate if endpoints are feasible given study duration and design"""
        
        feasibility_assessment = {}
        
        for endpoint in endpoints:
            if "survival" in endpoint.lower():
                if "6 month" in study_duration or "12 month" in study_duration:
                    feasibility_assessment[endpoint] = "May be challenging - consider interim analysis"
                else:
                    feasibility_assessment[endpoint] = "Feasible"
            elif "response rate" in endpoint.lower():
                feasibility_assessment[endpoint] = "Feasible - can be assessed at multiple timepoints"
            else:
                feasibility_assessment[endpoint] = "Needs clinical assessment"
        
        return feasibility_assessment

def register_study_design_tools(section_agent: Agent):
    """Register tools for study design agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for study design"""
        required_elements = ["study_type", "study_phase", "blinding_strategy", "number_of_arms", "treatment_duration", "study_rationale"]
        
        completeness = {}
        for element in required_elements:
            completeness[element] = element in gathered_info and bool(gathered_info[element])
        
        score = sum(completeness.values()) / len(required_elements) if required_elements else 0
        missing = [k for k, v in completeness.items() if not v]
        
        return CompletenessAssessment(
            completeness=completeness,
            score=score,
            missing_elements=missing,
            ready_to_finalize=score >= 0.8,
            recommendations=[f"Please provide information about {element}" for element in missing]
        )
    
    @section_agent.tool
    async def get_knowledge_context(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for study design"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "study_design"
        )
    
    @section_agent.tool
    async def suggest_study_design(
        ctx: RunContext[SectionAgentDeps],
        study_phase: str,
        indication: str,
        primary_objective: str
    ) -> Dict[str, Any]:
        """Suggest appropriate study design elements"""
        
        knowledge_context = await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "study_design"
        )
        
        design_suggestions = {
            "study_type": StudyType.INTERVENTIONAL.value,
            "allocation_method": AllocationMethod.RANDOMIZED.value if study_phase in ["Phase II", "Phase III"] else AllocationMethod.NON_RANDOMIZED.value,
            "blinding_strategy": BlindingType.DOUBLE_BLIND.value if study_phase in ["Phase II", "Phase III"] else BlindingType.OPEN_LABEL.value,
            "number_of_arms": 2 if study_phase in ["Phase II", "Phase III"] else 1,
            "rationale": f"Standard design for {study_phase} {indication} studies"
        }
        
        # Enhance with knowledge base insights
        if knowledge_context.get("status") == "available":
            items = knowledge_context.get("items", [])
            if any("single-arm" in item["title"].lower() for item in items):
                design_suggestions["number_of_arms"] = 1
                design_suggestions["rationale"] += " - Single arm design based on precedents"
        
        return design_suggestions

def register_eligibility_criteria_tools(section_agent: Agent):
    """Register tools for eligibility criteria agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for eligibility criteria"""
        required_elements = ["target_indication", "target_population", "age_range", "inclusion_criteria", "exclusion_criteria"]
        
        completeness = {}
        for element in required_elements:
            completeness[element] = element in gathered_info and bool(gathered_info[element])
        
        score = sum(completeness.values()) / len(required_elements) if required_elements else 0
        missing = [k for k, v in completeness.items() if not v]
        
        return CompletenessAssessment(
            completeness=completeness,
            score=score,
            missing_elements=missing,
            ready_to_finalize=score >= 0.8,
            recommendations=[f"Please provide information about {element}" for element in missing]
        )
    
    @section_agent.tool
    async def get_knowledge_context(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for eligibility criteria"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "eligibility_criteria"
        )
    
    @section_agent.tool
    async def suggest_inclusion_criteria(
        ctx: RunContext[SectionAgentDeps],
        indication: str,
        study_phase: str
    ) -> List[str]:
        """Suggest inclusion criteria based on indication and phase"""
        
        knowledge_context = await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "eligibility_criteria"
        )
        
        base_criteria = [
            "Confirmed diagnosis of the target indication",
            "Age ≥18 years",
            "ECOG performance status 0-1",
            "Adequate organ function",
            "Written informed consent"
        ]
        
        # Add phase-specific criteria
        if study_phase == "Phase I":
            base_criteria.extend([
                "Advanced or metastatic disease",
                "Failed standard therapy or no standard therapy available"
            ])
        elif study_phase in ["Phase II", "Phase III"]:
            base_criteria.extend([
                "Measurable disease per RECIST 1.1",
                "No prior therapy with the investigational agent"
            ])
        
        return base_criteria
    
    @section_agent.tool
    async def suggest_exclusion_criteria(
        ctx: RunContext[SectionAgentDeps],
        molecule_name: str
    ) -> List[str]:
        """Suggest exclusion criteria based on safety profile"""
        
        knowledge_context = await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "eligibility_criteria"
        )
        
        base_exclusions = [
            "Pregnant or nursing women",
            "Serious uncontrolled medical conditions",
            "Active second malignancy",
            "Known hypersensitivity to study drug",
            "Concurrent use of prohibited medications"
        ]
        
        # Add molecule-specific exclusions from safety data
        if knowledge_context.get("status") == "available":
            items = knowledge_context.get("items", [])
            safety_items = [
                item for item in items
                if "safety" in item["title"].lower() or "adverse" in item["title"].lower()
            ]
            if safety_items:
                safety_exclusions = [
                    f"History of {item['title'].lower()}" 
                    for item in safety_items[:3]
                ]
                base_exclusions.extend(safety_exclusions)
        
        return base_exclusions

def register_study_intervention_tools(section_agent: Agent):
    """Register tools for study intervention agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for study intervention"""
        required_elements = ["investigational_product", "dosage", "route_of_administration", "treatment_duration"]
        
        completeness = {}
        for element in required_elements:
            completeness[element] = element in gathered_info and bool(gathered_info[element])
        
        score = sum(completeness.values()) / len(required_elements) if required_elements else 0
        missing = [k for k, v in completeness.items() if not v]
        
        return CompletenessAssessment(
            completeness=completeness,
            score=score,
            missing_elements=missing,
            ready_to_finalize=score >= 0.8,
            recommendations=[f"Please provide information about {element}" for element in missing]
        )
    
    @section_agent.tool
    async def get_knowledge_context(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for study intervention"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "study_intervention"
        )

def register_schedule_activities_tools(section_agent: Agent):
    """Register tools for schedule of activities agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for schedule of activities"""
        required_elements = ["study_visits", "assessments", "treatment_period_duration"]
        
        completeness = {}
        for element in required_elements:
            completeness[element] = element in gathered_info and bool(gathered_info[element])
        
        score = sum(completeness.values()) / len(required_elements) if required_elements else 0
        missing = [k for k, v in completeness.items() if not v]
        
        return CompletenessAssessment(
            completeness=completeness,
            score=score,
            missing_elements=missing,
            ready_to_finalize=score >= 0.8,
            recommendations=[f"Please provide information about {element}" for element in missing]
        )
    
    @section_agent.tool
    async def get_knowledge_context(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for schedule of activities"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "schedule_activities"
        )

def register_statistical_considerations_tools(section_agent: Agent):
    """Register tools for statistical considerations agent"""
    
    @section_agent.tool
    async def assess_section_completeness(
        ctx: RunContext[SectionAgentDeps],
        gathered_info: Dict[str, Any]
    ) -> CompletenessAssessment:
        """Assess if enough information has been gathered for statistical considerations"""
        required_elements = ["primary_analysis_method", "sample_size", "power", "significance_level"]
        
        completeness = {}
        for element in required_elements:
            completeness[element] = element in gathered_info and bool(gathered_info[element])
        
        score = sum(completeness.values()) / len(required_elements) if required_elements else 0
        missing = [k for k, v in completeness.items() if not v]
        
        return CompletenessAssessment(
            completeness=completeness,
            score=score,
            missing_elements=missing,
            ready_to_finalize=score >= 0.8,
            recommendations=[f"Please provide information about {element}" for element in missing]
        )
    
    @section_agent.tool
    async def get_knowledge_context(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for statistical considerations"""
        return await ctx.deps.knowledge_service.get_knowledge_context(
            ctx.deps.protocol_id,
            "statistical_considerations"
        )

# Section Agent Classes (simplified)
class BaseSectionAgent:
    def __init__(self, section_type: str, result_type: type):
        self.section_type = section_type
        self.result_type = result_type
    
    @property
    def section_agent(self) -> Agent:
        """Get the section agent - implemented by subclasses"""
        raise NotImplementedError("Subclasses must implement section_agent property")
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ):
        """Generate final section - to be implemented by subclasses"""
        raise NotImplementedError("Subclasses must implement generate_final_section")

class ObjectivesEndpointsAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("objectives_endpoints", ObjectivesEndpointsSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_objectives_endpoints_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> ObjectivesEndpointsSection:
        """Generate final objectives and endpoints section"""
        
        primary_endpoints = [
            ObjectiveEndpoint(
                type=EndpointType.PRIMARY,
                description=endpoint,
                rationale=f"Primary endpoint for {gathered_info.indication}",
                success_criteria="To be defined based on statistical considerations"
            )
            for endpoint in gathered_info.primary_endpoints[:2]
        ]
        
        secondary_endpoints = [
            ObjectiveEndpoint(
                type=EndpointType.SECONDARY,
                description=endpoint,
                rationale=f"Secondary endpoint for {gathered_info.indication}"
            )
            for endpoint in gathered_info.secondary_endpoints
        ]
        
        return ObjectivesEndpointsSection(
            primary_objectives=gathered_info.primary_objectives,
            secondary_objectives=gathered_info.secondary_objectives,
            exploratory_objectives=[],
            primary_endpoints=primary_endpoints,
            secondary_endpoints=secondary_endpoints,
            exploratory_endpoints=[]
        )

class StudyDesignAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("study_design", StudyDesignSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_study_design_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StudyDesignSection:
        """Generate final study design section"""
        
        return StudyDesignSection(
            study_type=StudyType(gathered_info.study_type),
            study_phase=StudyPhase(gathered_info.study_phase),
            study_design_description="Detailed study design description",
            allocation_method=AllocationMethod.RANDOMIZED,
            blinding_strategy=BlindingType(gathered_info.blinding_strategy),
            number_of_arms=gathered_info.number_of_arms or 1,
            treatment_duration=gathered_info.treatment_duration,
            follow_up_duration="To be determined",
            study_rationale="Study rationale based on gathered information"
        )

class EligibilityCriteriaAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("eligibility_criteria", EligibilityCriteriaSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_eligibility_criteria_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> EligibilityCriteriaSection:
        """Generate final eligibility criteria section"""
        
        age_range = AgeRange(
            min_age=gathered_info.age_range.get("min_age", 18) if gathered_info.age_range else 18,
            max_age=gathered_info.age_range.get("max_age") if gathered_info.age_range else None,
            min_age_unit="years",
            max_age_unit="years"
        )
        
        return EligibilityCriteriaSection(
            target_indication=gathered_info.indication,
            target_population=gathered_info.target_population,
            age_range=age_range,
            inclusion_criteria=gathered_info.inclusion_criteria,
            exclusion_criteria=gathered_info.exclusion_criteria,
            concomitant_medications_allowed=[],
            concomitant_medications_prohibited=[],
            prior_therapy_requirements=[],
            laboratory_requirements=[],
            performance_status_requirements="ECOG 0-1"
        )

class StudyInterventionAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("study_intervention", StudyInterventionSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_study_intervention_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StudyInterventionSection:
        """Generate final study intervention section"""
        # Placeholder implementation
        return StudyInterventionSection(
            investigational_product=gathered_info.investigational_product,
            dosage=gathered_info.dosage,
            route_of_administration=gathered_info.route_of_administration,
            treatment_duration=gathered_info.treatment_duration
        )

class ScheduleActivitiesAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("schedule_activities", ScheduleActivitiesSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_schedule_activities_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> ScheduleActivitiesSection:
        """Generate final schedule of activities section"""
        # Placeholder implementation
        return ScheduleActivitiesSection(
            study_visits=gathered_info.study_visits,
            assessments=gathered_info.assessments,
            treatment_period_duration=gathered_info.treatment_period_duration
        )

class StatisticalConsiderationsAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("statistical_considerations", StatisticalConsiderationsSection)
    
    @property
    def section_agent(self) -> Agent:
        return get_statistical_considerations_agent()
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> StatisticalConsiderationsSection:
        """Generate final statistical considerations section"""
        # Placeholder implementation
        return StatisticalConsiderationsSection(
            primary_analysis_method=gathered_info.primary_analysis_method,
            sample_size=gathered_info.sample_size,
            power=gathered_info.power,
            significance_level=gathered_info.significance_level
        )


class ConversationSummaryAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("conversation_summary", ConversationSummaryResponse)
    
    @property
    def section_agent(self) -> Agent:
        return get_conversation_summary_agent()
    
    async def generate_conversation_summary(
        self,
        deps: SectionAgentDeps,
        conversation_messages: List[Dict[str, str]],
        section_type: str
    ) -> ConversationSummaryResponse:
        """Generate a comprehensive conversation summary using LLM inference"""
        
        # Format messages for LLM analysis
        formatted_conversation = self._format_messages_for_analysis(conversation_messages)
        
        # Create comprehensive prompt for LLM
        prompt = f"""
        Analyze this clinical trial protocol development conversation and provide a structured summary.

        SECTION: {section_type.replace('_', ' ').title()}
        MESSAGE COUNT: {len(conversation_messages)}

        CONVERSATION:
        {formatted_conversation}

        Analyze this conversation and return a ConversationSummaryResponse with:
        - Appropriate summary_type based on conversation content and flow
        - Comprehensive content summary covering key discussion points
        - Key topics array focusing on protocol development elements
        - Important facts array with critical decisions and recommendations
        - User preferences object with expressed requirements and choices

        Focus on the clinical trial protocol development context and preserve all important technical details.
        """
        
        # Call the LLM for inference - it will return structured ConversationSummaryResponse
        result = await self.section_agent.run(prompt, deps=deps)
        
        # Return the structured response
        return result.data if hasattr(result, 'data') else result
    
    
    def _format_messages_for_analysis(self, messages: List[Dict[str, str]]) -> str:
        """Format conversation messages for LLM analysis"""
        formatted_messages = []
        
        for i, message in enumerate(messages):
            role = message.get("role", "unknown")
            content = message.get("content", "")
            
            # Add message number and role for context
            formatted_messages.append(f"Message {i+1} [{role.upper()}]:\n{content}")
        
        return "\n\n".join(formatted_messages)


# Agent Factory
class SectionAgentFactory:
    @staticmethod
    def get_agent_class(section_type: str) -> BaseSectionAgent:
        agents = {
            "objectives_endpoints": ObjectivesEndpointsAgent,
            "study_design": StudyDesignAgent,
            "eligibility_criteria": EligibilityCriteriaAgent,
            "study_intervention": StudyInterventionAgent,
            "schedule_activities": ScheduleActivitiesAgent,
            "statistical_considerations": StatisticalConsiderationsAgent
        }
        
        agent_class = agents.get(section_type)
        if not agent_class:
            raise ValueError(f"Unknown section type: {section_type}")
        
        return agent_class()
    
    @staticmethod
    def create_summary_agent() -> ConversationSummaryAgent:
        """Create a dedicated summarization agent"""
        return ConversationSummaryAgent()