import logging
import json
from typing import Dict
from dataclasses import dataclass, asdict

from fastapi import WebSocket

logger = logging.getLogger(__name__)


@dataclass
class Message:
    type: str
    message: str


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}

    async def connect(self, websocket: WebSocket, connection_id: str):
        try:
            await websocket.accept()
            self.active_connections[connection_id] = websocket
            
            logger.info(f"WebSocket connected: {connection_id}")
        except Exception as e:
            logger.error(f"Error connecting WebSocket {connection_id}: {e}")
            raise

    def disconnect(self, connection_id: str):
        try:
            if connection_id in self.active_connections:
                del self.active_connections[connection_id]

            logger.info(f"WebSocket disconnected: {connection_id}")
        except Exception as e:
            logger.error(f"Error disconnecting WebSocket {connection_id}: {e}")

    async def send_message(self, connection_id: str, message: Message):
        """Send message to a specific connection"""
        if connection_id in self.active_connections:
            try:
                await self.active_connections[connection_id].send_text(json.dumps(asdict(message)))
            except Exception as e:
                logger.error(f"Error sending personal message to {connection_id}: {e}")
                # Remove dead connection
                await self._remove_dead_connection(connection_id)

    async def _remove_dead_connection(self, connection_id: str):
        """Remove a dead connection from all tracking"""
        if connection_id in self.active_connections:
            del self.active_connections[connection_id]
        
        # Remove from all protocol groups
        for protocol_id, connections in self.protocol_connections.items():
            if connection_id in connections:
                connections.remove(connection_id)

websocket_manager = ConnectionManager()
