"""
Redis List-backed event buffer for in-flight chat streaming turns.

While a streaming turn is in progress, every AG-UI event is appended to a
Redis List keyed by conversation_id.  On successful commit the list is
deleted.  If the connection drops mid-turn, a reconnecting client can call
handler_get_conversation_status which replays the buffered events so the
user does not lose the partial response.

Key schema:  chat:stream:{conversation_id}
TTL:         configurable, defaults to 1 hour (covers any realistic turn)
"""
import json
import logging
from typing import List

logger = logging.getLogger(__name__)


class ChatEventBuffer:
    """Push-only Redis List wrapper for in-flight streaming event replay."""

    def __init__(self, redis_client, conversation_id: int, ttl_seconds: int = 3600):
        self._redis = redis_client
        self._key = f"chat:stream:{conversation_id}"
        self._ttl = ttl_seconds

    async def push(self, event: dict) -> None:
        """Append one event to the buffer and refresh the TTL."""
        try:
            await self._redis.rpush(self._key, json.dumps(event))
            await self._redis.expire(self._key, self._ttl)
        except Exception as exc:
            logger.warning("ChatEventBuffer.push failed for key=%s: %s", self._key, exc)

    async def get_all(self) -> List[dict]:
        """Return all buffered events in insertion order."""
        try:
            raw_items = await self._redis.lrange(self._key, 0, -1)
            return [json.loads(item) for item in raw_items]
        except Exception as exc:
            logger.warning("ChatEventBuffer.get_all failed for key=%s: %s", self._key, exc)
            return []

    async def clear(self) -> None:
        """Delete the buffer (call after commit or after an error is handled)."""
        try:
            await self._redis.delete(self._key)
        except Exception as exc:
            logger.warning("ChatEventBuffer.clear failed for key=%s: %s", self._key, exc)
