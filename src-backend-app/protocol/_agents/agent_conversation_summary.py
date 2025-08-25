"""
Conversation Summary Agent - Handles conversation summarization
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import CompletenessAssessment, GatheredInformation
from common.models.protocol.chat_models import ConversationSummaryResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class ConversationSummaryAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("conversation_summary", ConversationSummaryResponse)  # Returns structured summaries

    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return ["key_topics", "important_facts", "user_preferences"]
    
    async def register_tools(self):
        """Register section-specific tools for conversation summarization with logging"""
        
        async def extract_key_decisions(
            ctx: RunContext[SectionAgentDeps],
            conversation_messages: List[Dict[str, Any]] = Field(description="List of conversation messages")
        ) -> Dict[str, Any]:
            """Extract key decisions and action items from conversation"""
            # Placeholder implementation - would use NLP to extract key points
            decisions = []
            action_items = []
            
            for message in conversation_messages:
                content = message.get('content', '')
                if 'decided' in content.lower() or 'agreed' in content.lower():
                    decisions.append(content[:100] + "...")
                if 'need to' in content.lower() or 'should' in content.lower():
                    action_items.append(content[:100] + "...")
            
            return {
                "key_decisions": decisions[:5],  # Top 5 decisions
                "action_items": action_items[:5],  # Top 5 action items
                "conversation_length": len(conversation_messages),
                "summary_confidence": 0.8
            }

        async def generate_conversation_summary(
            ctx: RunContext[SectionAgentDeps],
            conversation_messages: List[Dict[str, Any]] = Field(description="List of conversation messages"),
            summary_type: str = Field(description="Type of summary: 'brief', 'detailed', or 'highlights'", default="brief")
        ) -> Dict[str, Any]:
            """Generate different types of conversation summaries"""
            
            if not conversation_messages:
                return {
                    "summary": "No conversation messages to summarize",
                    "summary_type": summary_type,
                    "message_count": 0,
                    "topics_covered": [],
                    "confidence": 0.0
                }
            
            # Extract topics and themes
            topics = set()
            user_messages = []
            agent_responses = []
            
            for message in conversation_messages:
                content = message.get('content', '')
                role = message.get('role', '')
                
                if role == 'user':
                    user_messages.append(content)
                elif role == 'agent':
                    agent_responses.append(content)
                
                # Simple topic extraction based on keywords
                if 'objective' in content.lower():
                    topics.add('study_objectives')
                if 'endpoint' in content.lower():
                    topics.add('endpoints')
                if 'patient' in content.lower() or 'subject' in content.lower():
                    topics.add('patient_population')
                if 'dose' in content.lower() or 'treatment' in content.lower():
                    topics.add('intervention')
            
            # Generate summary based on type
            if summary_type == "brief":
                summary = f"Conversation included {len(user_messages)} user inputs and {len(agent_responses)} agent responses, covering topics: {', '.join(list(topics)[:3])}"
            elif summary_type == "detailed":
                summary = f"Detailed conversation analysis: {len(conversation_messages)} total messages exchanged. Key topics discussed include {', '.join(list(topics))}. The conversation appears to focus on protocol development."
            else:  # highlights
                summary = f"Conversation highlights: Main topics were {', '.join(list(topics)[:5])}. Most active discussion around protocol elements."
            
            return {
                "summary": summary,
                "summary_type": summary_type,
                "message_count": len(conversation_messages),
                "topics_covered": list(topics),
                "user_message_count": len(user_messages),
                "agent_response_count": len(agent_responses),
                "confidence": 0.85
            }

        async def extract_protocol_insights(
            ctx: RunContext[SectionAgentDeps],
            conversation_messages: List[Dict[str, Any]] = Field(description="List of conversation messages")
        ) -> Dict[str, Any]:
            """Extract protocol-specific insights from conversation"""
            
            insights = {
                "protocol_elements_discussed": [],
                "user_preferences": [],
                "areas_needing_clarification": [],
                "completed_sections": [],
                "next_steps": []
            }
            
            for message in conversation_messages:
                content = message.get('content', '').lower()
                
                # Detect protocol elements
                if 'objective' in content:
                    insights["protocol_elements_discussed"].append("objectives")
                if 'endpoint' in content:
                    insights["protocol_elements_discussed"].append("endpoints")
                if 'eligibility' in content or 'inclusion' in content or 'exclusion' in content:
                    insights["protocol_elements_discussed"].append("eligibility_criteria")
                if 'intervention' in content or 'treatment' in content:
                    insights["protocol_elements_discussed"].append("intervention")
                if 'statistical' in content or 'sample size' in content:
                    insights["protocol_elements_discussed"].append("statistics")
                
                # Detect user preferences
                if 'prefer' in content or 'want' in content or 'would like' in content:
                    insights["user_preferences"].append(content[:50] + "...")
                
                # Detect unclear areas
                if 'unclear' in content or 'not sure' in content or 'question' in content:
                    insights["areas_needing_clarification"].append(content[:50] + "...")
                
                # Detect next steps
                if 'next' in content or 'should we' in content or 'need to' in content:
                    insights["next_steps"].append(content[:50] + "...")
            
            # Remove duplicates
            for key in insights:
                if isinstance(insights[key], list):
                    insights[key] = list(set(insights[key]))
            
            return insights

        # Register tools with automatic logging
        # self._register_tool_with_logging(extract_key_decisions)
        # self._register_tool_with_logging(generate_conversation_summary)
        # self._register_tool_with_logging(extract_protocol_insights)

    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of conversation summary content"""
        required_elements = self._get_required_elements()
        missing_elements = []
        present_elements = []
        
        content_lower = content.lower()
        for element in required_elements:
            element_check = element.replace("_", " ")
            if element_check in content_lower:
                present_elements.append(element)
            else:
                missing_elements.append(element)
        
        completeness_score = len(present_elements) / len(required_elements)
        
        return CompletenessAssessment(
            is_complete=completeness_score >= 0.8,
            completeness_score=completeness_score,
            missing_elements=missing_elements,
            suggestions=[
                f"Add {element.replace('_', ' ')}" for element in missing_elements
            ] if missing_elements else ["Summary appears complete"]
        )

    async def extract_information(self, content: str) -> GatheredInformation:
        """Extract structured information from conversation summary content"""
        return GatheredInformation(
            extracted_data={"summary_content": content},
            confidence_score=0.7,
            sources=["conversation_analysis"],
            key_insights=["Conversation summary generated"]
        )

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to conversation summary content"""
        suggestions = []
        content_lower = content.lower()
        
        if len(content.split()) < 20:
            suggestions.append("Provide a more detailed summary")
        
        if 'decision' not in content_lower:
            suggestions.append("Include key decisions made during the conversation")
        
        if 'action' not in content_lower:
            suggestions.append("Highlight action items and next steps")
        
        if 'topic' not in content_lower and 'discuss' not in content_lower:
            suggestions.append("Summarize main topics discussed")
        
        if not suggestions:
            suggestions.append("Summary looks comprehensive")
        
        return suggestions

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate conversation summary content"""
        validation_results = {
            "is_valid": True,
            "issues": [],
            "warnings": [],
            "score": 0.0
        }
        
        if len(content.strip()) < 10:
            validation_results["issues"].append("Summary is too short")
            validation_results["is_valid"] = False
        
        if len(content.split()) < 15:
            validation_results["warnings"].append("Summary could be more detailed")
        
        # Calculate score
        score = 1.0
        score -= len(validation_results["issues"]) * 0.4
        score -= len(validation_results["warnings"]) * 0.1
        validation_results["score"] = max(0.0, score)
        
        return validation_results

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> str:
        """Generate conversation summary"""
        data = gathered_info.extracted_data if gathered_info.extracted_data else {}
        summary = data.get("summary_content", "Conversation summary: Key points and decisions from the discussion.")
        return summary