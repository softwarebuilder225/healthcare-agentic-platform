"""
Script to insert conversation messages from JSON file into database

UPDATED FOR UNIFIED ARCHITECTURE:
- Conversations now use section_id (not agent_settings_id)
- All sections treated identically (content sections, KB, general chat)
- Simplified verification logic

JSON FORMAT:
The JSON file should be an array of message objects:
[
    {
        "role": "agent" | "user",
        "message": "message content",  // or use "content" field
        "follow_up_questions": ["q1", "q2"],  // agent messages only (optional)
        "references": ["ref1", "ref2"]  // agent messages only (optional)
    },
    ...
]

METADATA STORAGE:
Agent messages store follow_up_questions and references in additional_metadata:
{
    "follow_up_questions": [...],
    "references_list": [...]
}

User messages have empty metadata: {}
"""
import logging
import json
import os
from typing import List, Dict, Any, Optional
from pathlib import Path
from pydantic import BaseModel, Field
from sqlalchemy import select, update, func

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.chat import Conversation, ConversationMessage
from common.sqlalchemy_models.my_trials._general.approval import SectionContentVersion
from common.sqlalchemy_models.my_trials._general.enum import ContentVersionStatus
from common.utils.util_openai import estimate_appr_token_count

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class MessageData(BaseModel):
    """Model for individual message data"""
    id: int
    role: str
    content: str


class InsertMessagesForm(BaseModel):
    """Request model for inserting conversation messages from JSON"""
    
    org_id: Optional[int] = Field(None, description="Organization ID")
    user_id: Optional[int] = Field(None, description="User ID")
    deliverable_id: int = Field(..., description="Deliverable ID")
    section_id: int = Field(..., description="Section ID")
    conversation_id: int = Field(..., description="Conversation ID")
    json_file_path: str = Field(..., description="Path to JSON file containing conversation data")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "user_id": 1,
                "deliverable_id": 2,
                "json_file_path": "./conversation_86.json"
            }
        }
    }


class InsertMessagesResponse(BaseModel):
    """Response model for message insertion"""
    conversation_id: int
    section_type: str
    messages_inserted: int
    total_tokens: int
    model_id: int

async def _validate_deliverable_section(db: DBSession, org_id: int, deliverable_id: int, section_id: int):
    """Validate that deliverable and section exist and belong to organization"""
    deliverable_query = select(MyTrialsDeliverables).where(
        MyTrialsDeliverables.id == deliverable_id,
        MyTrialsDeliverables.org_id == org_id
    )
    deliverable_result = await db.execute(deliverable_query)
    deliverable = deliverable_result.scalar_one_or_none()
    
    if not deliverable:
        return None, None, "Deliverable not found or access denied"
    
    section_query = select(SectionList).where(
        SectionList.id == section_id,
        SectionList.deliverable_id == deliverable_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return deliverable, None, "Deliverable section not found or access denied"
    
    return deliverable, section, None


async def verify_conversation_exists(db: DBSession, conversation_id: int, deliverable_id: int, section_id: int, user_id: int) -> bool:
    """Verify that the conversation exists and belongs to the deliverable and section"""
    query = select(Conversation.id).where(
        Conversation.id == conversation_id,
        Conversation.deliverable_id == deliverable_id,
        Conversation.section_id == section_id,
        Conversation.user_id == user_id
    )
    result = await db.execute(query)
    return result.scalar_one_or_none() is not None

async def add_content_for_approval(db: DBSession, section_id: int, deliverable_id: int, content: str, created_by: int) -> SectionContentVersion:
    try:
        # Get highest version number for this section
        max_version_query = select(SectionContentVersion.version_number).where(
            SectionContentVersion.section_id == section_id
        ).order_by(SectionContentVersion.version_number.desc()).limit(1)
        
        max_version_result = await db.execute(max_version_query)
        max_version = max_version_result.scalar_one_or_none()
        
        next_version_number = (max_version or 0) + 1

        # Check if version already exists
        existing_version_query = select(SectionContentVersion).where(
            SectionContentVersion.section_id == section_id,
            SectionContentVersion.version_number == next_version_number
        )
        existing_version_result = await db.execute(existing_version_query)
        existing_version = existing_version_result.scalar_one_or_none()
        
        if existing_version:
            raise ValueError(f"Version {next_version_number} already exists for this section")
        
        # Mark existing current versions as not current
        existing_current_query = select(SectionContentVersion).where(
            SectionContentVersion.section_id == section_id,
            SectionContentVersion.is_current == True
        )
        existing_current_result = await db.execute(existing_current_query)
        existing_current_versions = existing_current_result.scalars().all()
        
        for version in existing_current_versions:
            version.is_current = False


        # Create new version with copied content
        new_version = SectionContentVersion(
            section_id=section_id,
            version_number=next_version_number,
            version_name=f"Version {next_version_number}",
            content=content,
            is_current=True,
            status=ContentVersionStatus.DRAFT,
            is_locked=False,  # New versions are not locked by default
            locked_by=None,  # No user locked this version
            created_by=created_by
        )
        
        db.add(new_version)

        await db.flush()
        
        # Refresh to get the ID
        await db.refresh(new_version)
        return new_version
    
    except Exception as e:
        logger.error(f"Error adding content for approval: {str(e)}")
        raise


# Main handler function
async def handler(form: InsertMessagesForm, db: DBSession):
    """
    Handler to insert conversation messages from JSON file
    
    UNIFIED ARCHITECTURE:
    - Uses section_id to identify conversation (not agent_settings_id)
    - Works identically for all section types (content, KB, general chat)
    - Simplified verification - no agent lookup needed
    
    JSON FORMAT:
    The JSON file should contain an array of message objects with the following structure:
    [
        {
            "role": "agent" | "user",
            "message": "message content",  # or use "content" field
            "follow_up_questions": ["question 1", "question 2"],  # agent messages only
            "references": ["ref 1", "ref 2"]  # agent messages only
        },
        ...
    ]
    
    METADATA STORAGE:
    - Agent messages: Store follow_up_questions and references in additional_metadata JSONB field
      Format: {"follow_up_questions": [...], "references_list": [...]}
    - User messages: No metadata stored (empty dict)
    
    Args:
        form: InsertMessagesForm with json_file_path, deliverable_id, section_id
        db: Database session
        
    Returns:
        StandardResponse with insertion results including:
        - conversation_id: ID of the conversation
        - section_type: Type of section (for logging)
        - messages_inserted: Number of messages inserted
        - total_tokens: Total token count
        - model_id: Model used
    """
    try:
        logger.info(f"Starting message insertion from {form.json_file_path}")
        
        # Validate JSON file exists
        if not os.path.exists(form.json_file_path):
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"JSON file not found: {form.json_file_path}",
                data=None
            )
        
        # Load JSON data
        try:
            with open(form.json_file_path, 'r') as f:
                data = json.load(f)
        except json.JSONDecodeError as e:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid JSON file: {str(e)}",
                data=None
            )
        
        # JSON can be either:
        # 1. Direct array of messages: [{role: "agent", message: "..."}, ...]
        # 2. Object with messages key: {messages: [...], model_id: 1, ...}
        if isinstance(data, list):
            # Direct array format
            messages = data
            section_type = 'unknown'
            model_id = 1  # Default model_id
            content_for_approval = None
        elif isinstance(data, dict):
            # Object format with optional metadata
            if 'messages' not in data or not isinstance(data['messages'], list):
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="JSON object must contain a 'messages' array",
                    data=None
                )
            messages = data['messages']
            section_type = data.get('section_type', 'unknown')
            model_id = data.get('model_id', 1)
            content_for_approval = data.get('content_for_approval', None)
        else:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="JSON must be either an array of messages or an object with a 'messages' key",
                data=None
            )
        
        # Use conversation_id from form, not JSON
        conversation_id = form.conversation_id
        
        logger.info(f"Processing conversation {conversation_id} with {len(messages)} messages")

        # Validate deliverable and section
        deliverable, section, error = await _validate_deliverable_section(
            db, form.org_id, form.deliverable_id, form.section_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        logger.info(f"✓ Deliverable {deliverable.id} and section {section.id} validated")

        # Verify conversation exists and belongs to this deliverable and section
        conv_exists = await verify_conversation_exists(
            db, 
            conversation_id, 
            form.deliverable_id, 
            form.section_id,
            user_id=form.user_id
        )
        if not conv_exists:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Conversation {conversation_id} not found or does not belong to deliverable {form.deliverable_id} and section {form.section_id}",
                data=None
            )
        
        logger.info(f"✓ Conversation {conversation_id} found and verified")
        
        # Delete existing messages for this conversation
        from sqlalchemy import delete
        delete_stmt = delete(ConversationMessage).where(
            ConversationMessage.conversation_id == conversation_id
        )
        result = await db.execute(delete_stmt)
        deleted_count = result.rowcount
        logger.info(f"✓ Deleted {deleted_count} existing messages from conversation {conversation_id}")
        
        inserted_count = 0
        total_tokens = 0
        
        # Insert messages in order
        for msg_data in messages:
            # Validate message structure - role is required
            if 'role' not in msg_data:
                logger.warning(f"Skipping message with missing 'role': {msg_data}")
                continue
            
            # Get message content - support both 'message' and 'content' fields
            message_content = msg_data.get('message') or msg_data.get('content')
            if not message_content:
                logger.warning(f"Skipping message with no content: {msg_data}")
                continue
            
            # Calculate token count
            token_count = estimate_appr_token_count(message_content)
            total_tokens += token_count
            
            # Build metadata for agent messages (follow_up_questions and references)
            metadata = {}
            if msg_data['role'] == 'agent':
                # Extract follow_up_questions and references from JSON
                follow_up_questions = msg_data.get('follow_up_questions', [])
                references = msg_data.get('references', [])
                
                metadata = {
                    "follow_up_questions": follow_up_questions,
                    "references_list": references
                }
            
            # Create message object
            message = ConversationMessage(
                conversation_id=conversation_id,
                role=msg_data['role'],
                content=message_content,
                token_count=token_count,
                model_id=model_id,
                additional_metadata=metadata
            )
            
            db.add(message)
            
            msg_id = msg_data.get('id', inserted_count + 1)
            logger.info(f"  → Message {msg_id} ({msg_data['role']}): {token_count} tokens")
            if metadata:
                logger.info(f"     - Follow-ups: {len(metadata.get('follow_up_questions', []))}, References: {len(metadata.get('references_list', []))}")
            
            inserted_count += 1
        
        
        logger.info(f"✓ Successfully inserted {inserted_count} messages")
        logger.info(f"✓ Total tokens: {total_tokens}")

        # Update conversation stats
        update_stmt = update(Conversation).where(
            Conversation.id == conversation_id
        ).values(
            message_count=inserted_count,
            total_tokens=total_tokens,
            updated_at=func.now()
        )
        
        await db.execute(update_stmt)
        logger.info(f"✓ Updated conversation {conversation_id} stats")

        # Add the content for approval in section_content_versions table (if applicable)
        new_version = None
        if content_for_approval is not None and content_for_approval.strip():
            new_version = await add_content_for_approval(
                db,
                section_id=form.section_id,
                deliverable_id=form.deliverable_id,
                content=content_for_approval,
                created_by=form.user_id
            )
            logger.info(f"✓ Added content for approval as version {new_version.version_number} in section {form.section_id}")

        # Commit all messages
        await db.commit()
        logger.info(f"✓ Committed all changes to the database")

        # Prepare response
        response = InsertMessagesResponse(
            conversation_id=conversation_id,
            section_type=section_type,
            messages_inserted=inserted_count,
            total_tokens=total_tokens,
            model_id=model_id
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Successfully inserted {inserted_count} messages for conversation {conversation_id}",
            data=response.model_dump()
        )
        
    except ValueError as ve:
        logger.error(f"Validation error: {str(ve)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Validation error: {str(ve)}",
            data=None
        )
    except Exception as e:
        logger.error(f"Error inserting conversation messages: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error inserting conversation messages: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Configuration
    json_dir = os.path.dirname(os.path.abspath(__file__))  # Current script directory
    json_file_name = "8. discussion_conclusion.json"
    json_file_path = os.path.join(json_dir, json_file_name)
    
    # Test message insertion
    request = InsertMessagesForm(
        org_id=152,
        user_id=1,
        deliverable_id=15,
        json_file_path=json_file_path,

        section_id=19,
        conversation_id=20,
    )
    
    result = test_handler(handler, request, stage='prd')
    print("\n" + "="*60)
    print("INSERTION RESULT")
    print("="*60)
    print(result)
    print("="*60)