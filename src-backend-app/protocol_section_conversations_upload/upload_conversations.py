"""
Script to insert conversation messages from JSON file into database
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
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import SectionList, SectionAgentRelation
from common.sqlalchemy_models.protocol.chat import Conversation, ConversationMessage
from common.sqlalchemy_models.protocol.sections import SectionList, SectionAgentRelation
from common.sqlalchemy_models.protocol.approval import SectionContentVersion
from common.sqlalchemy_models.protocol.agent import AgentMaster
from common.sqlalchemy_models.protocol.enum import AgentType, ContentVersionStatus
from protocol.utils.utils_protocol import estimate_appr_token_count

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
    protocol_id: int = Field(..., description="Protocol ID")
    section_id: int = Field(..., description="Section ID")
    conversation_id: int = Field(..., description="Conversation ID")
    json_file_path: str = Field(..., description="Path to JSON file containing conversation data")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "user_id": 1,
                "protocol_id": 2,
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

async def _validate_protocol_section(db: DBSession, org_id: int, protocol_id: int, section_id: int):
    """Validate that protocol and section exist and belong to organization"""
    protocol_query = select(MyProtocol).where(
        MyProtocol.id == protocol_id,
        MyProtocol.org_id == org_id
    )
    protocol_result = await db.execute(protocol_query)
    protocol = protocol_result.scalar_one_or_none()
    
    if not protocol:
        return None, None, "Protocol not found or access denied"
    
    section_query = select(SectionList).where(
        SectionList.id == section_id,
        SectionList.protocol_id == protocol_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return protocol, None, "Protocol section not found or access denied"
    
    return protocol, section, None


async def get_agent_id_from_section(db: DBSession, protocol_id: int, section_id: int, model_id: int) -> int:
    """Get the agent ID from the section"""
    query = select(SectionAgentRelation.id).where(
        SectionAgentRelation.protocol_id == protocol_id,
        SectionAgentRelation.section_id == section_id,
        SectionAgentRelation.agent_master_id == model_id,
        SectionAgentRelation.is_primary == True
    )
    result = await db.execute(query)
    return result.scalar_one_or_none()

async def verify_conversation_exists(db: DBSession, conversation_id: int, protocol_id: int, agent_id: int, user_id: int) -> bool:
    """Verify that the conversation exists and belongs to the protocol"""
    query = select(Conversation.id).where(
        Conversation.id == conversation_id,
        Conversation.protocol_id == protocol_id,
        Conversation.agent_id == agent_id,
        Conversation.user_id == user_id
    )
    result = await db.execute(query)
    return result.scalar_one_or_none() is not None

async def add_content_for_approval(db: DBSession, section_id: int, protocol_id: int, content: str, created_by: int) -> SectionContentVersion:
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
    
    Args:
        form: InsertMessagesForm with json_file_path and protocol_id
        db: Database session
        
    Returns:
        StandardResponse with insertion results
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
        
        # Validate required fields in JSON
        required_fields = ['conversation_id', 'section_type', 'messages', 'model_id', 'content_for_approval']
        for field in required_fields:
            if field not in data:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Missing required field in JSON: {field}",
                    data=None
                )
        
        conversation_id = data['conversation_id']
        section_type = data['section_type']
        messages = data['messages']
        model_id = data['model_id']
        content_for_approval = data['content_for_approval']
        
        logger.info(f"Processing conversation {conversation_id} with {len(messages)} messages")

        # Validate protocol and section
        protocol, section, error = await _validate_protocol_section(
            db, form.org_id, form.protocol_id, form.section_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        logger.info(f"✓ Protocol {protocol.id} and section {section.id} validated")

        # Get agent_id for this section
        agent_id = await get_agent_id_from_section(db, form.protocol_id, form.section_id, model_id)
        if not agent_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"No primary agent found for section {section_type} in protocol {form.protocol_id}",
                data=None
            )

        # Verify conversation exists and belongs to this protocol
        conv_exists = await verify_conversation_exists(db, conversation_id, form.protocol_id, agent_id, user_id=form.user_id)
        if not conv_exists:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Conversation {conversation_id} not found or does not belong to protocol {form.protocol_id}",
                data=None
            )
        
        logger.info(f"✓ Conversation {conversation_id} found and verified")
        
        inserted_count = 0
        total_tokens = 0
        
        # Insert messages in order
        for msg_data in messages:
            # Validate message structure
            if not all(key in msg_data for key in ['id', 'role', 'content']):
                logger.warning(f"Skipping message with missing fields: {msg_data}")
                continue
            
            # Calculate token count
            token_count = estimate_appr_token_count(msg_data['content'])
            total_tokens += token_count
            
            # Create message object
            message = ConversationMessage(
                conversation_id=conversation_id,
                role=msg_data['role'],
                content=msg_data['content'],
                token_count=token_count,
                model_id=model_id,
                additional_metadata={}
            )
            
            db.add(message)
            
            logger.info(f"  → Message {msg_data['id']} ({msg_data['role']}): {token_count} tokens")
            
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
                protocol_id=form.protocol_id,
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
    
    # Test message insertion
    request = InsertMessagesForm(
        org_id=1,
        user_id=55,
        protocol_id=11,
        section_id=17,
        conversation_id=86,
        json_file_path="C:\\Users\\manik\\Desktop\\Kitsa\\git_repository\\kitsa-agentic-platform\\src-backend-app\\protocol_section_conversations_upload\\test_conversation_86.json"  # Update this path
    )
    
    result = test_handler(handler, request, stage='dev')
    print("\n" + "="*60)
    print("INSERTION RESULT")
    print("="*60)
    print(result)
    print("="*60)