"""
Chat handler functions with strict configuration validation
"""
import json
import logging
import os

from typing import Dict, Any, List, AsyncGenerator
from fastapi import HTTPException
from sqlalchemy import select
    
from common.db.dependencies                 import DBSession
from common.models.api_models               import StandardResponse, ResponseStatus
from common.models.protocol.chat_models     import (SendMessageForm, EnterSectionChatForm, GetConversationsForSectionForm,
                                                    GetConversationHistoryForm, LoadMoreMessagesForm)

from protocol.utils.utils_chat              import ConversationManager
from protocol.utils.utils_websocket         import websocket_manager, Message
from protocol._agents._base                 import AgentConfigurationError

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

async def handler_enter_section_chat(
    form: EnterSectionChatForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for entering a section chat - returns latest conversation or creates new one
    Enhanced to support force_new parameter for creating new conversations
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversation_data = await manager.get_or_create_latest_conversation(
            section_id=form.section_id,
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


async def handler_get_conversations_for_section(
    form: GetConversationsForSectionForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting all conversations for a section - for the sidebar
    Now gets conversations through section agents
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversations = await manager.get_conversations_for_section(
            section_id=form.section_id
        )
        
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


async def handler_get_conversation_history(
    form: GetConversationHistoryForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting conversation history with timestamp-based pagination
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversation_history = await manager.get_conversation_history(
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


async def handler_send_message(
    form: SendMessageForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for sending a message
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        response = await manager.send_message(form)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Message sent successfully",
            data=response
        )

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to send message: {str(e)}"
        )


async def handler_send_message_websocket(form: SendMessageForm, db: DBSession, connection_id: str):
    await websocket_manager.send_message(connection_id, Message(type='status', message='processing'))

    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        response = await manager.send_message(form)
        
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

async def handler_send_message_websocket_tool(form: SendMessageForm, db: DBSession, connection_id: str):
    await websocket_manager.send_message(connection_id, Message(type='status', message='processing'))

    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        # Iterate through the async generator and await each yielded coroutine
        async for message_coroutine in websocket_manager.send_message_with_tool_call(manager, connection_id, form):
            await message_coroutine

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

async def handler_send_message_stream(
    form: SendMessageForm, 
    db: DBSession
) -> AsyncGenerator[str, None]:
    """
    Handler for sending a streaming message
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        async for chunk in manager.send_message_streaming(form):
            yield f"data: {json.dumps(chunk)}\n\n"
            
    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error in streaming: {str(e)}")
        yield f"data: {json.dumps({'type': 'error', 'error': f'Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database.'})}\n\n"
    except Exception as e:
        logger.error(f"Failed to send streaming message: {str(e)}")
        yield f"data: {json.dumps({'type': 'error', 'error': f'Failed to send streaming message: {str(e)}'})}\n\n"


async def handler_load_more_messages(
    form: LoadMoreMessagesForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for loading more messages using timestamp-based pagination
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        messages_data = await manager.load_more_messages(
            conversation_id=form.conversation_id,
            before_timestamp=form.before_timestamp,
            limit=form.limit or 50
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="More messages loaded successfully",
            data=messages_data
        )

    except Exception as e:
        logger.error(f"Failed to load more messages: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to load more messages: {str(e)}"
        )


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
    os.environ['TYPE'] = 'website'
    os.environ["AGENT_LOG_LEVEL"] = "FULL"  # Set your desired level here
    
    # Initialize components
    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()
    setup_agent_logging()  # Call the setup function

    # Test cases (uncomment the ones you want to test)
    
    # Test 1: Enter section chat
    # request = EnterSectionChatForm(
    #     user_id=1,
    #     active_org_id=1,
    #     protocol_id=2,
    #     section_id=4
    # )
    # result = test_handler(handler_enter_section_chat, request, stage='dev')
    # print(result)

    # Test 2: Get conversations for section
    # request = GetConversationsForSectionForm(
    #     user_id=1,
    #     protocol_id=2,
    #     section_id=4
    # )
    # result = test_handler(handler_get_conversations_for_section, request, stage='dev')
    # print(result)

    # Test 3: Get conversation history
    # request = GetConversationHistoryForm(
    #     user_id=1,
    #     protocol_id=2,
    #     conversation_id=1,
    # )
    # result = test_handler(handler_get_conversation_history, request, stage='dev')
    # print(result)

    # Test 4: Force new conversation
    # request = EnterSectionChatForm(
    #     user_id=1,
    #     active_org_id=1,
    #     protocol_id=2,
    #     section_id=4,
    #     force_new=True,
    # )
    # result = test_handler(handler_enter_section_chat, request, stage='dev')
    # print(result)

    # Test 5: Send message (with tool logging)
    request = SendMessageForm(
        user_id=43,
        protocol_id=6,
        conversation_id=36,
        message="Which endpoint — HbA1c or fasting glucose — is more accepted as a primary outcome in diabetes drug approval?",
        additional_metadata={}
    )
    result = test_handler(handler_send_message, request, stage='dev')
    print(result)
