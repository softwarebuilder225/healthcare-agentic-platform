"""
Conversation Summary Agent - Handles conversation summarization
"""
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import CompletenessAssessment, GatheredInformation
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


class ConversationSummaryAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("conversation_summary", str)  # Returns string summaries
    
    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return ["conversation_history", "key_decisions", "action_items"]
    
    async def _register_section_tools(self):
        """Register section-specific tools for conversation summarization"""
        
        @self._agent_instance.tool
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

    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ) -> str:
        """Generate conversation summary"""
        return "Conversation summary: Key points and decisions from the discussion."