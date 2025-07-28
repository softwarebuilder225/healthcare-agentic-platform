import asyncio
import os
import traceback
from common.db.dependencies import DBSession
from common.utils.util_general import get_ssm_parameter_value
from protocol._agents.agent_knowledge_base import KnowledgeBaseAgent,KnowledgeBaseDeps,KnowledgeSearchResult




class KnowledgeBaseService:
    def __init__(self, db_session: DBSession):
        self.db_session = db_session
        self.agent = KnowledgeBaseAgent().agent
        self.knowledge_base_deps = KnowledgeBaseDeps(perplexity_api_key=get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/perplexity/api_key'),
                                                     openai_api_key=get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/openai/api_key'))
    def fetch_knowledge_base(self,query: str, deps: KnowledgeBaseDeps) -> KnowledgeSearchResult:
        """Get knowledge from a query using the knowledge agent"""
        return self.agent.run(query, deps=deps)



# Only run test when file is executed directly
if __name__ == "__main__":
    # Test function for local development
    async def test_knowledge_agent():
        """Test the knowledge agent locally"""
        print("Testing Knowledge Base Agent...")
        
        # Create mock dependencies
        class MockSession:
            def add(self, item): pass
            async def commit(self): pass
            async def execute(self, stmt): 
                class MockResult:
                    def scalar_one_or_none(self): return None
                    def scalars(self): 
                        class MockScalars:
                            def all(self): return []
                        return MockScalars()
                return MockResult()
        
        deps = KnowledgeBaseDeps(perplexity_api_key=get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/perplexity/api_key'),
                                                     openai_api_key=get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/openai/api_key'))
        
        # Test the agent
        agent_service = KnowledgeBaseAgent()
        try:
            # Test getting the agent
            agent = agent_service.agent
            print("Agent created successfully!")
            agent_run= await agent.run("I need to understand the landscape of GLP-1 receptor agonists in neurodegenerative diseases, especially any existing data on liraglutide in cognitive impairment or Alzheimer's. Also find similar 505(b)(2) successful applications.",deps=deps)
            print("Agent run completed successfully!")
            print(f"usage: {agent_run.usage().__dict__}")


            print("Test completed successfully!")
        except Exception as e:
            traceback.print_exc()

            print(f"Test failed: {e}")
    os.environ['TYPE'] = 'portal'
    os.environ['STAGE'] = 'dev'
    asyncio.run(test_knowledge_agent())