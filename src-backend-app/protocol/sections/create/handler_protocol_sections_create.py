"""
Chat handler functions following the organization pattern
"""
import json
import logging

from typing import Dict, Any, List, AsyncGenerator
from fastapi import HTTPException
from sqlalchemy import select

from common.db.dependencies                 import DBSession
from common.models.api_models               import StandardResponse, ResponseStatus
from common.models.protocol.chat_models     import (SendMessageForm, EnterSectionChatForm, GetConversationsForSectionForm,
                                                    GetConversationHistoryForm, StartConversationForm,    SendMessageForm)

from protocol.utils.utils_chat              import ConversationManager, Conversation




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
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversation_data = await manager.get_or_create_latest_conversation(
            protocol_id=form.protocol_id,
            section_id=form.section_id,
            user_id=form.user_id
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation started successfully",
            data= conversation_data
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
    """
    try:
        manager = ConversationManager(db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversations = await manager.get_conversations_for_section(
            protocol_id=form.protocol_id,
            section_id=form.section_id,
            user_id=form.user_id
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversations retrieved successfully",
            data=  conversations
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
    Handler for getting conversation history - This is used to fetch all the messages of an existing conversation from sidebar
    """
    try:
        conversation_stmt = select(Conversation).where(Conversation.id == form.conversation_id, Conversation.user_id == form.user_id)
        conversation_result = await db.execute(conversation_stmt)
        conversation = conversation_result.scalar_one_or_none()

        if conversation is None:
            logger.error(f"Conversation not found with ID={form.conversation_id}")
            raise HTTPException(
                status_code=500, 
                detail=f"Conversation not found with ID={form.conversation_id}"
            )
        manager = ConversationManager(db, user_id=conversation.user_id, protocol_id=conversation.protocol_id)
        
        conversation_history = await manager.get_conversation_history(form.conversation_id)
        

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation history retrieved successfully",
            data=  conversation_history
        )


    except Exception as e:
        logger.error(f"Failed to get conversation history: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to get conversation history: {str(e)}"
        )


async def handler_start_conversation(
    form: StartConversationForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for starting a new conversation - This is to create a new conversation for a section when a user requests
    """
    try:
        manager = ConversationManager(db)


        # Create the StartConversationForm for the manager
        request = StartConversationForm(
            user_id=form.user_id,
            protocol_id=form.protocol_id,
            section_id=form.section_id,
            section_type=form.section_type,
            title=form.title,
            model_id=form.model_id
        )
        
        conversation = await manager.start_conversation(request)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation started successfully",
            data=  conversation
        )

    except Exception as e:
        logger.error(f"Failed to start conversation: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to start conversation: {str(e)}"
        )


async def handler_send_message(
    form: SendMessageForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for sending a message
    """
    try:
        manager = ConversationManager(db)

        # Create the SendMessageForm for the manager
        request = SendMessageForm(
            protocol_id=form.protocol_id,
            conversation_id=form.conversation_id,
            message=form.message,
            model_id=form.model_id,
            section_id=form.section_id,
            section_type=form.section_type,
            additional_metadata=form.additional_metadata
        )
        
        response = await manager.send_message(request)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Message sent successfully",
            data=  response.model_dump() if hasattr(response, 'model_dump') else response
        )

    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to send message: {str(e)}"
        )


async def handler_send_message_stream(
    form: SendMessageForm, 
    db: DBSession
) -> AsyncGenerator[str, None]:
    """
    Handler for sending a streaming message
    """
    try:
        manager = ConversationManager(db)
        
        # Create the SendMessageForm for the manager
        request = SendMessageForm(
            protocol_id=form.protocol_id,
            conversation_id=form.conversation_id,
            message=form.message,
            model_id=form.model_id,
            section_id=form.section_id,
            section_type=form.section_type,
            additional_metadata=form.additional_metadata
        )
        
        async for chunk in manager.send_message_streaming(request):
            yield f"data: {json.dumps(chunk)}\n\n"
            
    except Exception as e:
        logger.error(f"Failed to send streaming message: {str(e)}")
        yield f"data: {json.dumps({'error': f'Failed to send streaming message: {str(e)}'})}\n\n"



if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    request = EnterSectionChatForm(
        user_id=1,
        active_org_id=1,
        protocol_id=4,
        section_id=1
    )
    # result = test_handler(handler_enter_section_chat, request, stage='dev')
    # print(result)


    request = GetConversationsForSectionForm(
        user_id=1,
        protocol_id=4,
        section_id=1
    )
    # result = test_handler(handler_get_conversations_for_section, request, stage='dev')
    # print(result)


    request = GetConversationHistoryForm(
        conversation_id=3,
    )
    # result = test_handler(handler_get_conversation_history, request, stage='dev')
    # print(result)


    request = StartConversationForm(
        user_id=1,
        protocol_id=4,
        section_id=2,
        section_type="study_design",
        model_id=1,
    )
    # result = test_handler(handler_start_conversation, request, stage='dev')
    # print(result)    


    request = SendMessageForm(
        protocol_id=4,
        conversation_id=6,
        message="Can you write primary objectives for the trial?",
        model_id=1,
        section_id=2,
        section_type="study_design",
        additional_metadata={}
    )
    result = test_handler(handler_send_message, request, stage='dev')
    print(result)    

