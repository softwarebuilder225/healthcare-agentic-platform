from ast import stmt
import asyncio
from datetime import  datetime, timezone
import os
import traceback
from common.db.dependencies import DBSession
from common.utils.util_general import get_ssm_parameter_value
from protocol._agents.agent_knowledge_base import KnowledgeBaseAgent,KnowledgeBaseDeps,KnowledgeSearchResult
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBaseAgentResults,KnowledgeBaseAgentSummaries
from sqlalchemy import select,text
from sqlalchemy.dialects.postgresql import insert


class KnowledgeBaseService:
    def __init__(self, db_session: DBSession, knowledge_base_deps: KnowledgeBaseDeps):
        self.db_session = db_session
        self.agent = KnowledgeBaseAgent().agent
        # Update the existing knowledge_base_deps with values from SSM if not already set
        if not getattr(knowledge_base_deps, "perplexity_api_key", None):
            knowledge_base_deps.perplexity_api_key = get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/perplexity/api_key')
        if not getattr(knowledge_base_deps, "openai_api_key", None):
            knowledge_base_deps.openai_api_key = get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/openai/api_key')

        self.knowledge_base_deps = knowledge_base_deps

    async def fetch_knowledge_base(self,query: str, deps: KnowledgeBaseDeps) -> KnowledgeSearchResult:
        """Get knowledge from a query using the knowledge agent"""
        response = await self.agent.run(query, deps=deps)
        if not response:
            raise ValueError("No results found for the query")
        
        # Save the search results to the database
        await self._save_search_results(response.output)

        return response

    async def _save_search_results(self, search_results: KnowledgeSearchResult):

        """Save search results to the database"""
        results = [result for result in search_results.perplexity_results]
        summary_stmt = insert(KnowledgeBaseAgentSummaries).values(
            protocol_id=self.knowledge_base_deps.protocol_id,
            summary=search_results.summary,
        )
        summary_stmt = summary_stmt.on_conflict_do_nothing(index_elements=['protocol_id', 'summary'])
        summary_stmt = summary_stmt.returning(KnowledgeBaseAgentSummaries)
        row = await self.db_session.execute(summary_stmt)
        summary_id = row.scalar_one().id
        for result in results:
            for item in result.results:
                # Save each result
                result_stmt = insert(KnowledgeBaseAgentResults).values(
                    protocol_id=self.knowledge_base_deps.protocol_id,
                    title=item.title,
                    url=item.url,
                    date=datetime.strptime(item.date, "%Y-%m-%d").replace(tzinfo=timezone.utc),
                    summary_id=summary_id
                )
                result_stmt = result_stmt.on_conflict_do_nothing(index_elements=['protocol_id', 'url', 'summary_id'])
                await self.db_session.execute(result_stmt)
        await self.db_session.commit()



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