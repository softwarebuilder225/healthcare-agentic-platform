"""
Research Agent Chat handler functions - Clean architecture using ChatService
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

from protocol.utils.chat_service            import ChatService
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
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversation_data = await chat_service.get_or_create_research_conversation(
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
        logger.error(f"Failed to enter research chat: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to enter research chat: {str(e)}"
        )


async def handler_get_research_agent_conversations_for_protocol(
    form: GetResearchAgentConversationsForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting all conversations for a protocol - research agent - for the sidebar
    """
    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)

        conversations = await chat_service.get_research_conversations()
        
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
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversation_data = await chat_service.get_conversation_messages(
            conversation_id=form.conversation_id,
            limit=form.limit or 50,
            before_timestamp=form.before_timestamp
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation history retrieved successfully",
            data=conversation_data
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
    Handler for sending a message to research agent
    """
    await websocket_manager.send_message(connection_id, Message(type='status', message='processing'))
    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        response = await chat_service.send_research_message(
            conversation_id=form.conversation_id,
            message=form.message,
            metadata=form.additional_metadata
        )
        
        # Save perplexity results to knowledge base if present
        if response.get('perplexity_results'):
            try:
                from protocol.knowledge_base.research_agent.knowledge_base_helper_functions import KnowledgeBaseHelper
                from common.models.protocol.knowledge_base_models import KnowledgeBaseDeps
                
                kb_helper = KnowledgeBaseHelper(
                    db, KnowledgeBaseDeps(user_id=form.user_id, protocol_id=form.protocol_id)
                )
                await kb_helper._save_research_results(form.message, response, form.conversation_id)
            except Exception as save_error:
                logger.error(f"Error saving search results: {save_error}")
                # Don't fail the whole request if saving results fails
        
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


if __name__ == "__main__":
    # Setup environment and logging
    os.environ['TYPE'] = 'portal'


if __name__ == "__main__":
    # Setup environment and logging
    os.environ['TYPE'] = 'portal'
    
    # Initialize components
    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()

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
