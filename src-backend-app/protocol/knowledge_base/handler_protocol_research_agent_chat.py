"""
Research Agent Chat handler functions with strict configuration validation
"""
import json
import logging
import os

from typing import Dict, Any, List, AsyncGenerator
from fastapi import HTTPException
from sqlalchemy import select
    
from common.db.dependencies                 import DBSession
from common.models.api_models               import StandardResponse, ResponseStatus
from common.models.protocol.chat_models     import (SendMessageForm, EnterResearchAgentChatForm, GetResearchAgentConversationsForm,
                                                    GetConversationHistoryForm, LoadMoreMessagesForm)

from protocol.utils.utils_chat              import ConversationManager
from protocol.utils.utils_websocket         import websocket_manager, Message
from protocol._agents._base                 import AgentConfigurationError

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)


async def handler_enter_protocol_research_agent_chat(
    form: EnterResearchAgentChatForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for entering a protocol research agent chat - returns latest conversation or creates new one
    Enhanced to support force_new parameter for creating new conversations
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversation_data = await manager.get_or_create_knowledge_base_latest_conversation(
            message_limit=form.message_limit or 50,
            force_new=getattr(form, 'force_new', False),
            title=getattr(form, 'title', None)
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation started successfully",
            data=conversation_data
        )
            
    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except Exception as e:
        logger.error(f"Failed to enter section chat: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to enter section chat: {str(e)}"
        )


async def handler_get_research_agent_conversations_for_protocol(
    form: GetResearchAgentConversationsForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting all conversations for a protocol - research agent - for the sidebar
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)

        conversations = await manager.get_research_agent_conversations_for_protocol()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversations retrieved successfully",
            data=conversations
        )

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except Exception as e:
        logger.error(f"Failed to get conversations: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to get conversations: {str(e)}"
        )


async def handler_get_research_agent_conversation_history(
    form: GetConversationHistoryForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting conversation history with timestamp-based pagination
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversation_history = await manager.get_research_agent_conversation_history(
            conversation_id=form.conversation_id,
            limit=form.limit or 50,
            before_timestamp=form.before_timestamp,
            include_metadata=form.include_metadata
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation history retrieved successfully",
            data=conversation_history
        )

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except Exception as e:
        logger.error(f"Failed to get conversation history: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to get conversation history: {str(e)}"
        )

### Send Message Handler
async def handler_research_agent_send_message(
    form: SendMessageForm, 
    db: DBSession,
    connection_id: str,
) -> Dict[str, Any]:
    """
    Handler for sending a message
    """
    await websocket_manager.send_message(connection_id, Message(type='status', message='processing'))
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        response = await manager.send_research_agent_message(form)
        
        await websocket_manager.send_message(connection_id, Message(type='data', message=json.dumps(response)))

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        await websocket_manager.send_message(
            connection_id,
            Message(
                type='error',
                message=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
            )
        )

    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        await websocket_manager.send_message(
            connection_id,
            Message(
                type='error',
                message=f"Failed to send message: {str(e)}"
            )
        )

    await websocket_manager.send_message(connection_id, Message(type='status', message='complete'))


def setup_agent_logging():
    """Setup agent logging based on environment variable"""
    from protocol.utils.agent_logger import set_agent_log_level, AgentLogLevel
    
    # Get log level from environment variable, default to OFF
    log_level = os.environ.get("AGENT_LOG_LEVEL", "OFF").upper()
    
    # Validate the log level
    valid_levels = ["OFF", "BASIC", "DETAILED", "FULL", "DEBUG"]
    if log_level not in valid_levels:
        print(f"Warning: Invalid AGENT_LOG_LEVEL '{log_level}'. Using 'OFF'. Valid levels: {valid_levels}")
        log_level = "OFF"
    
    # Set the log level
    set_agent_log_level(log_level)
    
    if log_level != "OFF":
        print(f"🔧 Agent logging initialized at level: {log_level}")


if __name__ == "__main__":
    # Setup environment and logging
    os.environ['TYPE'] = 'portal'
    os.environ["AGENT_LOG_LEVEL"] = "FULL"  # Set your desired level here
    
    # Initialize components
    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()
    setup_agent_logging()  # Call the setup function

    # Test cases (uncomment the ones you want to test)
    
    # Test 1: Enter protocol research agent chat
    # request = EnterResearchAgentChatForm(
    #     user_id=64,
    #     active_org_id=1,
    #     protocol_id=15
    # )
    # result = test_handler(handler_enter_protocol_research_agent_chat, request, stage='dev')
    # print(result) 

    # Test 2: Get conversations for protocol - research agent
    # request = GetResearchAgentConversationsForm(
    #     user_id=64,
    #     protocol_id=15
    # )
    # result = test_handler(handler_get_research_agent_conversations_for_protocol, request, stage='dev')
    # print(result)

    # Test 3: Get conversation history
    # request = GetConversationHistoryForm(
    #     user_id=64,
    #     protocol_id=15,
    #     conversation_id=39,
    # )
    # result = test_handler(handler_get_research_agent_conversation_history, request, stage='dev')
    # print(result)

    # Test 4: Force new conversation
    # request = EnterResearchAgentChatForm(
    #     user_id=64,
    #     active_org_id=1,
    #     protocol_id=15,
    #     force_new=True,
    # )
    # result = test_handler(handler_enter_protocol_research_agent_chat, request, stage='dev')
    # print(result)

    # Test 5: Send message (with tool logging)
    request = SendMessageForm(
        user_id=64,
        protocol_id=15,
        conversation_id=39,
        message="I need to understand the landscape of SGLT2 inhibitors in cardiovascular diseases, especially any existing data on empagliflozin in heart failure or atherosclerosis. Also find similar 505(b)(2) successful applications."
    )
    result = test_handler(handler_research_agent_send_message, request, stage='dev')
    print(result)
