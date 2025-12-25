"""
Unified Protocol Chat Handler - All sections use the same API

This handler provides a single, consistent interface for ALL protocol chat operations.
Every section (content sections, KB, general chat, etc.) is treated identically.

UNIFIED ARCHITECTURE:
- All sections use section_id (no agent_type routing needed)
- ChatService automatically determines agent configuration from section
- KB and General Chat are real sections in the database (not special cases)
- Zero code duplication - one API for everything

MESSAGE SENDING:

   REST API (Simple, No Streaming):
   - handler_send_message
   - Returns complete response at once
   - Use for: Testing, REST APIs, simple integrations

   WebSocket (Advanced Tool Streaming):
   - See _websocket/chat/handler_chat_websocket.py
   - Streams thinking deltas, tool calls, and output in real-time
   - Multi-tab support - streams continue after page refresh
   - ⭐ RECOMMENDED FOR PRODUCTION

USAGE EXAMPLES:

# Content Section (Statistical Design):
form = EnterChatForm(
    user_id=1,
    deliverable_id=15,
    section_id=27  # Objectives section from section_list table
)

# Knowledge Base Section:
form = EnterChatForm(
    user_id=1,
    deliverable_id=15,
    section_id=123  # KB section from section_list table (section_type=KNOWLEDGE_BASE)
)

# General Chat Section:
form = EnterChatForm(
    user_id=1,
    deliverable_id=15,
    section_id=124  # General section from section_list table (section_type=GENERAL_CHAT)
)

KEY INSIGHT:
All sections (Objectives, Design, KB, General Chat, etc.) exist as rows in the 
section_list table. The handler doesn't need to know what type of section it is - 
ChatService handles all the routing internally based on the section's configuration.
"""
import json
import logging
import os

from typing import Dict, Any, AsyncGenerator
from fastapi import HTTPException
    
from common.db.dependencies                 import DBSession
from common.models.api_models               import StandardResponse, ResponseStatus
from common.models.protocol.chat_models     import (
    EnterChatForm, GetConversationsForm, SendMessageForm,
    GetConversationHistoryForm, LoadMoreMessagesForm, DeleteConversationForm
)

from my_trials._util.chat_service            import ChatService
from _agents._base                 import AgentConfigurationError

logger = logging.getLogger(__name__)


# ============================================================================
# CONVERSATION LIFECYCLE
# ============================================================================

async def handler_enter_chat(
    form: EnterChatForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for entering any chat section
    
    PURPOSE:
    - Entry point when user opens a chat for any section
    - Gets or creates a conversation for the specified section
    - Returns conversation data with recent messages
    - PREVENTS duplicate initialization if user refreshes during setup
    
    FLOW:
    1. Check for existing conversation (even if initializing)
    2. If initializing/in_progress, return that conversation (don't create new)
    3. Otherwise get or create conversation
    4. Load recent messages
    5. Return conversation metadata + messages + chat_status
    
    RESPONSE:
    {
        "conversation_id": int,
        "is_new": bool,
        "title": str,
        "status": str,
        "chat_status": str,  # "initializing", "in_progress", "active"
        "message_count": int,
        "messages": [...],
        "has_more": bool
    }
    
    USAGE:
    - Content section: section_id=27 (Objectives, Design, etc.)
    - KB section: section_id=123 (Knowledge Base section)
    - General section: section_id=124 (General Chat section)
    - Force new conversation: force_new=True
    
    NOTE: All sections are treated identically - the section_id comes from 
    the section_list table regardless of section type.
    """
    try:
        from my_trials._util.utils_section_agents import get_latest_conversation_for_section
        from datetime import datetime, timezone, timedelta
        
        # Only check for existing conversation if NOT force_new
        # If force_new=True, user explicitly wants a new conversation
        if not form.force_new:
            existing = await get_latest_conversation_for_section(
                db, form.deliverable_id, form.user_id, form.section_id
            )
            
            # If conversation exists and is initializing/in_progress, return it
            # This prevents duplicate initialization if user refreshes
            if existing and existing.status.value in ['initializing', 'in_progress']:
                # Check if it's been too long (more than 10 minutes)
                time_elapsed = datetime.now(timezone.utc) - existing.updated_at
                if time_elapsed > timedelta(minutes=10):
                    # Stuck conversation - mark as active and continue
                    logger.warning(f"Conversation {existing.id} stuck in {existing.status.value} for {time_elapsed}. Resetting to active.")
                    from sqlalchemy import update
                    from common.sqlalchemy_models.my_trials._general.chat import Conversation
                    await db.execute(
                        update(Conversation)
                        .where(Conversation.id == existing.id)
                        .values(status='active')
                    )
                    await db.commit()
                else:
                    # Still processing - return existing conversation
                    logger.info(f"Conversation {existing.id} is {existing.status.value}. Returning existing conversation.")
                    
                    # Load messages for this conversation
                    messages_data = await ChatService(
                        db_session=db,
                        user_id=form.user_id,
                        deliverable_id=form.deliverable_id
                    ).get_conversation_messages(
                        conversation_id=existing.id,
                        limit=50
                    )
                    
                    return StandardResponse(
                        status=ResponseStatus.SUCCESS,
                        message=f"Conversation is currently {existing.status.value}",
                        data={
                            "conversation_id": existing.id,
                            "is_new": False,
                            "title": existing.title,
                            "status": existing.status.value,
                            "chat_status": existing.status.value,  # For frontend to block UI
                            "message_count": existing.message_count,
                            "messages": messages_data.get("messages", []),
                            "has_more": messages_data.get("has_more", False)
                        }
                    )
        
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        # Get or create conversation
        conversation_data = await chat_service.get_or_create_conversation(
            section_id=form.section_id,
            force_new=form.force_new,
            title=form.title
        )
        
        # Load recent messages for the conversation
        conversation_id = conversation_data["conversation_id"]
        
        # Optimize message loading based on conversation state
        if not conversation_data["is_new"]:
            # Existing conversation - load recent messages (default: 50, configurable)
            messages_data = await chat_service.get_conversation_messages(
                conversation_id=conversation_id,
                limit=50  # Load last 50 messages
            )
            conversation_data["messages"] = messages_data.get("messages", [])
            conversation_data["has_more"] = messages_data.get("has_more", False)
        else:
            # New conversation - just get the initial greeting (limit=1)
            messages_data = await chat_service.get_conversation_messages(
                conversation_id=conversation_id,
                limit=1
            )
            conversation_data["messages"] = messages_data.get("messages", [])
            conversation_data["has_more"] = False
        
        # Add chat_status for frontend
        conversation_data["chat_status"] = conversation_data.get("status", "active")
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation started successfully",
            data=conversation_data
        )
            
    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to enter chat: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to enter chat: {str(e)}")


async def handler_get_conversations(
    form: GetConversationsForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting all conversations for a section
    
    PURPOSE:
    - Get list of all conversations for a specific section
    - Used to populate the conversation history sidebar
    
    FLOW:
    1. Fetch all conversations for the section from database
    2. Return formatted list with metadata
    
    USAGE:
    - Any section type: just pass section_id
    - Works identically for content sections, KB, general chat, etc.
    
    NOTE: All sections are treated the same - no special logic needed.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )

        # Unified API: get conversations for any section type
        conversations = await chat_service.get_conversations_for_section(
            section_id=form.section_id
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversations retrieved successfully",
            data=conversations
        )

    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except Exception as e:
        logger.error(f"Failed to get conversations: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to get conversations: {str(e)}")


async def handler_get_conversation_history(
    form: GetConversationHistoryForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting conversation history with timestamp-based pagination
    
    PURPOSE:
    - Load messages for a specific conversation
    - Supports pagination for long conversations
    
    FLOW:
    1. Fetch messages from database (newest first)
    2. Apply pagination using timestamp
    3. Return messages with metadata
    
    NOTE: Works identically for all section types - no special logic needed.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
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
        raise HTTPException(status_code=500, detail=f"Failed to get conversation history: {str(e)}")


async def handler_load_more_messages(
    form: LoadMoreMessagesForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for loading more messages using timestamp-based pagination
    
    PURPOSE:
    - Load older messages when user scrolls up in chat
    - Efficient pagination using timestamps (not offset/limit)
    
    FLOW:
    1. Fetch messages before specified timestamp
    2. Return paginated results
    
    NOTE: Works identically for all section types.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        messages_data = await chat_service.get_conversation_messages(
            conversation_id=form.conversation_id,
            limit=form.limit or 50,
            before_timestamp=form.before_timestamp
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="More messages loaded successfully",
            data=messages_data
        )

    except Exception as e:
        logger.error(f"Failed to load more messages: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to load more messages: {str(e)}")


async def handler_delete_conversation(
    form: DeleteConversationForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for deleting a conversation
    
    PURPOSE:
    - Soft-delete or hard-delete a conversation
    - Remove all associated messages
    
    FLOW:
    1. Validate user has access to conversation
    2. Delete conversation and messages
    3. Return confirmation
    
    NOTE: Works identically for all section types.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        await chat_service.delete_conversation(form.conversation_id)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation deleted successfully",
            data={"conversation_id": form.conversation_id}
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete conversation: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to delete conversation: {str(e)}")


# ============================================================================
# MESSAGE SENDING - REST API (Simple, No Streaming)
# ============================================================================

async def handler_send_message(
    form: SendMessageForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Unified handler for sending a message (SIMPLE, NON-STREAMING)
    
    PURPOSE:
    - Send user message and get complete agent response
    - Returns full response after agent finishes processing
    - No real-time streaming
    
    FLOW:
    1. Load conversation (determines section and agent config)
    2. Send message to appropriate agent
    3. Store message and response in database
    4. Return complete response with metadata
    
    USAGE:
    - REST API calls (POST /send-message)
    - When real-time streaming is not needed
    - Testing and debugging
    
    RESPONSE FORMAT:
    {
        "message": "Agent's response text",
        "follow_up_questions": [...],
        "references_list": [...],
        "metadata": {...}
    }
    
    NOTE: ChatService automatically routes to correct agent based on 
    conversation's section configuration. No agent_type needed!
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        # Unified API: ChatService routes to correct agent automatically
        response = await chat_service.send_message(
            conversation_id=form.conversation_id,
            message=form.message,
            metadata=form.additional_metadata
        )
        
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
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to send message: {str(e)}")


# ============================================================================
# TESTING
# ============================================================================

if __name__ == "__main__":
    
    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()

    # Test cases (uncomment the ones you want to test)
    
    # ========== SECTION AGENT TESTS ==========
    
    # Test 1: Enter section chat
    request = EnterChatForm(
        user_id=1,
        active_org_id=1,
        deliverable_id=3,
        section_id=10,
        force_new=True,
    )
    result = test_handler(handler_enter_chat, request, stage='dev')
    print(result)

    # Test 2: Get conversations for section
    # request = GetConversationsForm(
    #     user_id=1,
    #     deliverable_id=3,
    #     section_id=4
    # )
    # result = test_handler(handler_get_conversations, request, stage='dev')
    # print(result)

    # Test 3: Send message to section agent
    # request = SendMessageForm(
    #     user_id=1,
    #     deliverable_id=3,
    #     conversation_id=74,
    #     message= "Could you search for FDA guidance on endpoints relevant to type 2 diabetes and neuropathic pain trials?",
    #     additional_metadata={}
    # )
    # result = test_handler(handler_send_message, request, stage='dev')
    # print(result)