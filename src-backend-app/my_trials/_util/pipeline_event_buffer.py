"""
Redis List-backed event buffer for in-flight pipeline events.

Mirrors ``ChatEventBuffer`` exactly — while a pipeline stage is running,
every event emitted by ``PipelineEventWriter`` is also appended here.
On stage completion (after the sorted-set write), the buffer is cleared.
If the client disconnects mid-stage, the reconnect handler replays
the buffered events so the user sees zero gap.

Key schema:  pipeline:stream:{job_id}
TTL:         1 hour (covers any realistic pipeline stage)
"""
import json
import logging
from typing import List

logger = logging.getLogger(__name__)


class PipelineEventBuffer:
    """Push-only Redis List wrapper for in-flight pipeline event replay."""

    def __init__(self, redis_client, job_id: int, ttl_seconds: int = 3600):
        self._redis = redis_client
        self._key = f"pipeline:stream:{job_id}"
        self._ttl = ttl_seconds

    async def push(self, event: dict) -> None:
        """Append one event to the buffer and refresh the TTL."""
        try:
            await self._redis.rpush(self._key, json.dumps(event))
            await self._redis.expire(self._key, self._ttl)
        except Exception as exc:
            logger.warning("PipelineEventBuffer.push failed for key=%s: %s", self._key, exc)

    async def get_all(self) -> List[dict]:
        """Return all buffered events in insertion order."""
        try:
            raw_items = await self._redis.lrange(self._key, 0, -1)
            return [json.loads(item) for item in raw_items]
        except Exception as exc:
            logger.warning("PipelineEventBuffer.get_all failed for key=%s: %s", self._key, exc)
            return []

    async def clear(self) -> None:
        """Delete the buffer (call after stage completes or pipeline ends)."""
        try:
            await self._redis.delete(self._key)
        except Exception as exc:
            logger.warning("PipelineEventBuffer.clear failed for key=%s: %s", self._key, exc)
