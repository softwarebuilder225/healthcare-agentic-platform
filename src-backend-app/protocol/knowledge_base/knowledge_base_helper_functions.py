import re
import uuid
import urllib.parse
from typing import Dict, List
from pydantic_ai import Agent
from tqdm import tqdm
from pydantic_ai.models.openai import OpenAIResponsesModel, OpenAIResponsesModelSettings
from openai.types.responses import WebSearchToolParam
from concurrent.futures import ThreadPoolExecutor, as_completed
from protocol.utils.util_embed import OpenAIEmbedder
from protocol._agents._base import SectionAgentDeps

from common.db.dependencies import DBSession


class KnowledgeBaseHelper:
    def __init__(self, db_session: DBSession, knowledge_base_deps: SectionAgentDeps = None):
        """Initialize the KnowledgeBaseService with database session and dependencies."""
        self.db_session = db_session
        self.knowledge_base_deps = knowledge_base_deps or SectionAgentDeps()

        # Initialize OpenAI web search model
        self.openai_model_settings = OpenAIResponsesModelSettings(
            max_tokens=8000,
            openai_builtin_tools=[WebSearchToolParam(type='web_search_preview')]
        )
        self.openai_model = OpenAIResponsesModel('gpt-4o')
        self.embedder = OpenAIEmbedder()

    def batch_summary(self, urls: List[str]) -> Dict[str, str]:
        """Convert a list of URLs to summaries."""
        summary_dict = {}
        with ThreadPoolExecutor(max_workers=5) as executor:
            future_to_url = {executor.submit(self._generate_summary_from_url, url): url for url in urls}
            for future in tqdm(as_completed(future_to_url), total=len(urls)):
                try:
                    summary_dict[future_to_url[future]] = future.result()
                except Exception as e:
                    summary_dict[future_to_url[future]] = f"Error fetching {future_to_url[future]}: {str(e)}"
        return summary_dict

    def _sanitize_text(self, text: str) -> str:
        """
        Clean text data to prevent database encoding errors.
        
        This removes problematic characters that PostgreSQL UTF-8 encoding can't handle.
        """
        if not text:
            return text
            
        # Remove null bytes and other control characters
        # \x00-\x1F covers control characters (including null bytes)
        # \x7F is the DEL character
        sanitized = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
        
        # Optional: Replace multiple whitespace with single space
        sanitized = re.sub(r'\s+', ' ', sanitized).strip()
        
        return sanitized

    def generate_source_id_from_url(self, url: str) -> str:
        """
        Generate a consistent, deterministic UUID from a URL.
        """
        if not url:
            raise ValueError("URL cannot be empty for web search source_id")

        # Normalize the URL: lowercase, strip whitespace, and sanitize
        clean_url = self._sanitize_text(url.strip().lower())
        parsed = urllib.parse.urlparse(clean_url)
        normalized_url = f"{parsed.netloc}{parsed.path}".rstrip('/')

        # Generate a UUID5 using the URL namespace and normalized URL
        source_id = str(uuid.uuid5(uuid.NAMESPACE_URL, normalized_url))

        return source_id[0:8]

    def _generate_summary_from_url(self, url: str) -> str:
        """
        Generate AI summary of research from web URLs using OpenAI web search.
        """
        summary_agent = Agent(
            model=self.openai_model,
            model_settings=self.openai_model_settings,
            output_type=str,
            system_prompt="""
            Analyze the research findings available at the provided URL and create a comprehensive summary
            that will be useful for protocol development. Focus on:
            - Key clinical findings
            - Safety considerations
            - Regulatory requirements
            - Gaps in current knowledge
            - Recommendations for protocol design
            """
        )

        result = summary_agent.run_sync(
            f"Summarize the research findings from this URL:\n{url}"
        )

        return result.output