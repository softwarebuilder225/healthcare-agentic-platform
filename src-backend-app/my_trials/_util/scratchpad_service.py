"""
Shared working memory (scratchpad) for agents within a conversation or job.

Redis-first design — same pattern as conversation messages:
  - During conversation: Redis is the source of truth (zero DB latency)
  - After streaming: background task persists to DB for durability
  - On Redis TTL expiry: DB fallback, re-warm Redis on first read

Redis key: {conv:<scope_id>}:scratchpad (Hash, same hash tag as meta/messages)

Predefined key conventions:
  design_decisions     — trial design choices made during conversation
  user_preferences     — stated user constraints/preferences
  gathered_evidence    — KB search results worth remembering
  open_questions       — unresolved items
  current_plan         — active plan for complex queries
  section_dependencies — cross-section references
  trial_parameters     — canonical trial parameter registry
"""
import json
import logging
from typing import Any, Dict, Optional

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from common.sqlalchemy_models.my_trials._agent.agent import AgentScratchpad

logger = logging.getLogger(__name__)

REDIS_SCRATCHPAD_TTL = 7 * 24 * 60 * 60  # 7 days — same as conversation cache


class ScratchpadService:
    """
    Redis-first scratchpad for agent working memory.

    Reads and writes go to Redis only during the conversation (zero DB latency).
    DB persistence is handled by persist_to_db() called from _bg_persist_turn.
    DB fallback on Redis miss (e.g., after TTL expiry).
    """

    def __init__(
        self,
        db_session: AsyncSession,
        scope_type: str,
        scope_id: int,
    ):
        self.db_session = db_session
        self.scope_type = scope_type
        self.scope_id = scope_id
        self._redis_client = None

    @property
    def _redis_key(self) -> str:
        """Use same hash tag as conversation cache for Redis Cluster slot alignment."""
        return f"{{conv:{self.scope_id}}}:scratchpad"

    async def _get_redis(self):
        if self._redis_client is None:
            try:
                from common.cache.redis_config import get_redis_client
                self._redis_client = await get_redis_client()
            except Exception as e:
                logger.warning(f"Redis unavailable for scratchpad: {e}")
                self._redis_client = False
        return self._redis_client if self._redis_client is not False else None

    async def get(self, key: str) -> Optional[Any]:
        """Read a single key. Redis first, DB fallback."""
        try:
            redis = await self._get_redis()
            if redis:
                raw = await redis.hget(self._redis_key, key)
                if raw:
                    return json.loads(raw)
        except Exception as e:
            logger.warning(f"Redis scratchpad GET failed for '{key}': {e}")

        # DB fallback (Redis miss — TTL expired or cold start)
        stmt = select(AgentScratchpad.value).where(
            AgentScratchpad.scope_type == self.scope_type,
            AgentScratchpad.scope_id == self.scope_id,
            AgentScratchpad.key == key,
        )
        result = await self.db_session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is not None:
            # Re-warm Redis
            try:
                redis = await self._get_redis()
                if redis:
                    await redis.hset(self._redis_key, key, json.dumps(row))
                    await redis.expire(self._redis_key, REDIS_SCRATCHPAD_TTL)
            except Exception:
                pass
        return row

    async def set(self, key: str, value: Any, written_by: str) -> None:
        """Write a key to Redis only. DB persist happens in background via persist_to_db()."""
        json_value = value if isinstance(value, dict) else {"value": value}

        try:
            redis = await self._get_redis()
            if redis:
                await redis.hset(self._redis_key, key, json.dumps(json_value))
                await redis.expire(self._redis_key, REDIS_SCRATCHPAD_TTL)
        except Exception as e:
            logger.warning(f"Redis scratchpad SET failed for '{key}': {e}")

    async def delete(self, key: str) -> None:
        """Remove a key from Redis. DB cleanup happens in background via persist_to_db()."""
        try:
            redis = await self._get_redis()
            if redis:
                await redis.hdel(self._redis_key, key)
        except Exception as e:
            logger.warning(f"Redis scratchpad DELETE failed for '{key}': {e}")

    async def get_all(self) -> Dict[str, Any]:
        """Read all keys. Redis first, DB fallback."""
        try:
            redis = await self._get_redis()
            if redis:
                raw_hash = await redis.hgetall(self._redis_key)
                if raw_hash:
                    return {
                        k.decode() if isinstance(k, bytes) else k:
                        json.loads(v.decode() if isinstance(v, bytes) else v)
                        for k, v in raw_hash.items()
                    }
        except Exception as e:
            logger.warning(f"Redis scratchpad GETALL failed: {e}")

        # DB fallback
        stmt = select(AgentScratchpad.key, AgentScratchpad.value).where(
            AgentScratchpad.scope_type == self.scope_type,
            AgentScratchpad.scope_id == self.scope_id,
        )
        result = await self.db_session.execute(stmt)
        entries = {row.key: row.value for row in result.all()}
        if entries:
            # Re-warm Redis
            try:
                redis = await self._get_redis()
                if redis:
                    mapping = {k: json.dumps(v) for k, v in entries.items()}
                    await redis.hset(self._redis_key, mapping=mapping)
                    await redis.expire(self._redis_key, REDIS_SCRATCHPAD_TTL)
            except Exception:
                pass
        return entries

    async def get_summary(self) -> str:
        """Formatted string of all scratchpad entries for injection into agent context."""
        entries = await self.get_all()
        if not entries:
            return ""

        parts = ["=== WORKING MEMORY (SCRATCHPAD) ==="]
        for key, value in entries.items():
            label = key.replace("_", " ").title()
            if isinstance(value, dict) and "value" in value and len(value) == 1:
                parts.append(f"\n**{label}:** {value['value']}")
            elif isinstance(value, list):
                parts.append(f"\n**{label}:**")
                for item in value:
                    parts.append(f"  - {item}")
            elif isinstance(value, dict):
                parts.append(f"\n**{label}:**")
                for k, v in value.items():
                    parts.append(f"  {k}: {v}")
            else:
                parts.append(f"\n**{label}:** {value}")

        return "\n".join(parts)

    async def persist_to_db(self, db_session: AsyncSession) -> None:
        """
        Persist current Redis scratchpad state to DB for durability.

        Called from _bg_persist_turn after streaming completes — same pattern
        as conversation messages. Uses the background task's own DB session.
        """
        entries = await self.get_all()
        if not entries:
            return

        for key, value in entries.items():
            row = {
                "scope_type": self.scope_type,
                "scope_id": self.scope_id,
                "key": key,
                "value": value,
                "written_by": "persist",
            }
            stmt = insert(AgentScratchpad).values(row).on_conflict_do_update(
                constraint="uq_scratchpad_entry",
                set_={
                    "value": value,
                    "written_by": "persist",
                    "version": AgentScratchpad.version + 1,
                },
            )
            await db_session.execute(stmt)

        logger.info("Scratchpad persisted to DB: %d entries for %s:%d",
                     len(entries), self.scope_type, self.scope_id)


# ---------------------------------------------------------------------------
# Auto-Insights: post-turn conversation learning
# ---------------------------------------------------------------------------

class ConversationInsights(BaseModel):
    """Structured insights extracted from a single conversation turn."""
    user_preferences: list[str] = []
    design_decisions: list[str] = []
    open_questions: list[str] = []
    should_update: bool = False


_INSIGHTS_SYSTEM_PROMPT = (
    "You analyze a conversation turn between a user and a regulatory document AI assistant. "
    "Extract any NEW user preferences, design decisions, or open questions from this exchange.\n\n"
    "Rules:\n"
    "- Only set should_update=true if there is genuinely new, noteworthy information.\n"
    "- Do NOT repeat what is already in the existing scratchpad (provided below).\n"
    "- Be concise — each insight should be one sentence.\n"
    "- user_preferences: how the user wants things done (conservative criteria, specific endpoints, etc.)\n"
    "- design_decisions: concrete choices made (randomization ratio, dosing, visit schedule, etc.)\n"
    "- open_questions: unresolved items the user hasn't decided yet\n"
    "- Most turns won't have noteworthy insights — return should_update=false for routine Q&A."
)


async def extract_conversation_insights(
    scope_type: str,
    scope_id: int,
    user_message: str,
    agent_response: str,
) -> None:
    """
    Background post-turn analysis using a lightweight model.

    Creates its own independent DB session (the request's session is dead by now).
    Reads the latest exchange + current scratchpad state, extracts new insights,
    and merges them into the scratchpad (Redis only — DB persist happens separately).
    """
    from _agents._constants import AUTO_INSIGHTS_ENABLED, MODEL_INSIGHTS_PATH
    if not AUTO_INSIGHTS_ENABLED:
        return

    try:
        from pydantic_ai import Agent
        from common.utils.util_ml import get_bedrock_model_config
        from common.db.multi_db_session import get_multi_db_session

        async with get_multi_db_session("portal") as db_session:
            scratchpad = ScratchpadService(db_session, scope_type, scope_id)

            current_state = await scratchpad.get_all()
            current_summary = ""
            if current_state:
                parts = []
                for key, value in current_state.items():
                    parts.append(f"{key}: {json.dumps(value)}")
                current_summary = "\n".join(parts)

            prompt = (
                f"=== EXISTING SCRATCHPAD ===\n{current_summary or '(empty)'}\n\n"
                f"=== LATEST EXCHANGE ===\n"
                f"User: {user_message}\n\n"
                f"Assistant: {agent_response[:2000]}\n\n"
                f"Extract any new insights."
            )

            is_bedrock, bedrock_model = get_bedrock_model_config(MODEL_INSIGHTS_PATH)
            model = bedrock_model if is_bedrock else MODEL_INSIGHTS_PATH

            extractor = Agent(
                model=model,
                output_type=ConversationInsights,
                system_prompt=_INSIGHTS_SYSTEM_PROMPT,
                retries=1,
            )

            result = await extractor.run(prompt)
            insights = result.output

            if not insights.should_update:
                return

            for key in ('user_preferences', 'design_decisions', 'open_questions'):
                new_items = getattr(insights, key, [])
                if not new_items:
                    continue

                existing = await scratchpad.get(key)
                existing_list = existing if isinstance(existing, list) else []

                for item in new_items:
                    item_lower = item.lower()
                    if not any(item_lower in ex.lower() or ex.lower() in item_lower for ex in existing_list):
                        existing_list.append(item)

                await scratchpad.set(key, existing_list, written_by="auto_insights")

        logger.info("Auto-insights: merged %d preferences, %d decisions, %d questions",
                     len(insights.user_preferences), len(insights.design_decisions), len(insights.open_questions))

    except Exception as exc:
        logger.warning("Auto-insights extraction failed: %s", exc)
