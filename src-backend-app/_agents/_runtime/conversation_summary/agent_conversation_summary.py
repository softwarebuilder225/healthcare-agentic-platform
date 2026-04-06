"""
Conversation Summary Agent - Creates summaries of protocol development conversations
"""
from _agents._base import BaseSectionAgent
from common.models.my_trials.chat_models import ConversationSummaryResponse


class ConversationSummaryAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("conversation_summary", ConversationSummaryResponse)
    
    async def register_tools(self):
        """No tools needed - agent summarizes from conversation history in system prompt"""
        pass