"""
Chat handlers - Orchestration layer for complex operations
Use this only if you need to orchestrate multiple services or add request/response transformation
"""
from typing import Dict, Any
from common.db.dependencies import DBSession
from common.models.protocol.chat_models import StartConversationRequest, SendMessageRequest
from protocol.utils.utils_chat import ConversationManager

async def handle_start_conversation(
    request: StartConversationRequest,
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for starting conversation - adds any orchestration logic
    For simple cases, routes can call utils directly
    """
    manager = ConversationManager(db)
    conversation_id = await manager.start_conversation(request)
    
    # Add any additional orchestration here (notifications, logging, etc.)
    
    return {
        "conversation_id": conversation_id,
        "protocol_id": request.protocol_id,
        "section_type": request.section_type,
        "status": "started"
    }

async def handle_send_message(
    request: SendMessageRequest,
    db: DBSession
) -> Dict[str, Any]:
    """Handler for sending messages - adds any orchestration logic"""
    manager = ConversationManager(db)
    response = await manager.send_message(request)
    
    # Add any additional orchestration here
    
    return response.model_dump() if hasattr(response, 'model_dump') else response