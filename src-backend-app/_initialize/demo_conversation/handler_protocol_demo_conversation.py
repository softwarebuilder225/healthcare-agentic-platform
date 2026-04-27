import logging
import json
import os
import uuid
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import text

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.utils.util_ml import estimate_appr_token_count

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InsertMessagesForm(BaseModel):
    conversation_id: int = Field(..., description="Conversation ID")
    json_file_path: str = Field(..., description="Path to JSON file containing conversation data")


class InsertMessagesResponse(BaseModel):
    conversation_id: int
    messages_inserted: int
    total_tokens: int
    model_id: str


async def handler(form: InsertMessagesForm, db: DBSession):
    try:
        logger.info(f"Starting message insertion from {form.json_file_path}")

        with open(form.json_file_path, 'r') as f:
            data = json.load(f)

        if isinstance(data, list):
            messages = data
            model_id = "claude_sonnet_4_6_aws"
        elif isinstance(data, dict):
            messages = data['messages']
            model_id = data.get('model_id', "claude_sonnet_4_6_aws")
        else:
            raise ValueError("JSON must be either an array of messages or an object with a 'messages' key")

        conversation_id = form.conversation_id

        logger.info(f"Processing conversation {conversation_id} with {len(messages)} messages")

        # Delete existing messages for this conversation
        result = await db.execute(
            text("DELETE FROM my_trials.conversation_messages WHERE conversation_id = :conv_id"),
            {"conv_id": conversation_id}
        )
        logger.info(f"✓ Deleted {result.rowcount} existing messages from conversation {conversation_id}")

        inserted_count = 0
        total_tokens = 0
        current_turn_group_id = str(uuid.uuid4())

        for msg_data in messages:
            if 'role' not in msg_data:
                logger.warning(f"Skipping message with missing 'role': {msg_data}")
                continue

            message_content = msg_data.get('message') or msg_data.get('content')
            if not message_content:
                logger.warning(f"Skipping message with no content: {msg_data}")
                continue

            token_count = estimate_appr_token_count(message_content)
            total_tokens += token_count

            metadata = {}
            if msg_data['role'] == 'agent':
                metadata = {
                    "follow_up_questions": msg_data.get('follow_up_questions', []),
                    "references_list": msg_data.get('references', [])
                }

            message_type = msg_data.get('message_type', 'agent_final' if msg_data['role'] == 'agent' else 'user_input')
            # Each user message starts a new turn; agent messages share the same turn_group_id
            if msg_data['role'] == 'user':
                current_turn_group_id = str(uuid.uuid4())
            turn_group_id = msg_data.get('turn_group_id', current_turn_group_id)
            await db.execute(
                text("""
                    INSERT INTO my_trials.conversation_messages
                        (conversation_id, role, content, token_count, model_id, message_type, turn_group_id, additional_metadata)
                    VALUES
                        (:conversation_id, :role, :content, :token_count, :model_id, :message_type, :turn_group_id, CAST(:additional_metadata AS jsonb))
                """),
                {
                    "conversation_id": conversation_id,
                    "role": msg_data['role'],
                    "content": message_content,
                    "token_count": token_count,
                    "model_id": model_id,
                    "message_type": message_type,
                    "turn_group_id": turn_group_id,
                    "additional_metadata": json.dumps(metadata),
                }
            )

            msg_id = msg_data.get('id', inserted_count + 1)
            logger.info(f"  → Message {msg_id} ({msg_data['role']}): {token_count} tokens")
            inserted_count += 1

            # Commit after each message so created_at timestamps differ
            await db.commit()

        logger.info(f"✓ Inserted {inserted_count} messages, {total_tokens} total tokens")

        await db.execute(
            text("""
                UPDATE my_trials.conversations
                SET message_count = :message_count,
                    total_tokens = :total_tokens,
                    updated_at = now()
                WHERE id = :conv_id
            """),
            {"message_count": inserted_count, "total_tokens": total_tokens, "conv_id": conversation_id}
        )

        await db.commit()
        logger.info(f"✓ Committed all changes to the database")

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Successfully inserted {inserted_count} messages for conversation {conversation_id}",
            data=InsertMessagesResponse(
                conversation_id=conversation_id,
                messages_inserted=inserted_count,
                total_tokens=total_tokens,
                model_id=model_id
            ).model_dump()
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

    CONVERSATIONS = [
        (33,  "1. synopsis.json"),
        (34, "2. introduction.json"),
        (35, "3. study_objectives.json"),
        (36, "4. investigational_plan.json"),
        (37, "5. study_patients.json"),
        (38, "6. efficacy_evaluation.json"),
        (39, "7. safety_evaluation.json"),
        (40, "8. discussion_conclusion.json"),
    ]

    json_dir = os.path.dirname(os.path.abspath(__file__))

    for conversation_id, json_file_name in CONVERSATIONS:
        json_file_path = os.path.join(json_dir, json_file_name)
        if not os.path.exists(json_file_path):
            print(f"⚠️  Skipping conversation {conversation_id}: file not found ({json_file_name})")
            continue

        request = InsertMessagesForm(
            conversation_id=conversation_id,
            json_file_path=json_file_path,
        )

        result = test_handler(handler, request, stage='prd', db='t')
        print("\n" + "="*60)
        print(f"INSERTION RESULT — conversation {conversation_id} ({json_file_name})")
        print("="*60)
        print(result)
        print("="*60)


