"""
Haiku-based query intent classification.

Fast pre-classification (~1s, ~$0.001) that decides whether specialist tools
and sub-agents need to be loaded for a given user message. Saves ~1-2K tokens
of tool schemas on simple Q&A turns.

Uses MODEL_CLASSIFICATION from the centralized model role registry.
"""
import logging
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import Agent

from _agents._constants import MODEL_CLASSIFICATION_PATH
from common.utils.util_ml import get_bedrock_model_config

logger = logging.getLogger(__name__)


class QueryIntent(BaseModel):
    """Result of intent classification."""
    needs_specialist: bool
    complexity: Literal['simple', 'moderate', 'complex']


_CLASSIFIER_SYSTEM_PROMPT = (
    "You classify user messages in a regulatory document writing assistant. "
    "Return needs_specialist=true ONLY when the user wants to draft, write, "
    "generate, revise, or update actual document section content. "
    "Return needs_specialist=false for questions, research, discussions, "
    "confirmations, greetings, or when the user is talking about a section "
    "without requesting a draft.\n\n"
    "Complexity guide:\n"
    "- simple: short confirmations, greetings, yes/no, single factual questions\n"
    "- moderate: research questions, explanations, comparisons, single-topic discussion\n"
    "- complex: multi-part questions, cross-section references, drafting requests"
)


async def classify_query_intent(user_message: str) -> QueryIntent:
    """
    Fast Haiku call to classify user message intent.

    Returns:
        QueryIntent with needs_specialist flag and complexity level.
        On failure, returns a safe default (needs_specialist=True, complexity='moderate')
        so all tools load as fallback.
    """
    try:
        is_bedrock, bedrock_model = get_bedrock_model_config(MODEL_CLASSIFICATION_PATH)
        model = bedrock_model if is_bedrock else MODEL_CLASSIFICATION_PATH

        classifier = Agent(
            model=model,
            output_type=QueryIntent,
            system_prompt=_CLASSIFIER_SYSTEM_PROMPT,
            retries=1,
        )

        result = await classifier.run(user_message)
        intent = result.output
        logger.debug(
            "Intent classification: needs_specialist=%s complexity=%s for '%s'",
            intent.needs_specialist, intent.complexity, user_message[:80],
        )
        return intent

    except Exception as exc:
        logger.warning("Intent classification failed, defaulting to full tools: %s", exc)
        return QueryIntent(needs_specialist=True, complexity='moderate')
