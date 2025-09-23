from botocore.exceptions import ClientError
from typing import Dict, Optional
import openai

from protocol.generate.prompts.main_system_prompt import system_prompt


OPENAI_MODEL_NAME    = "gpt-5-mini-2025-08-07"

def invoke_openai_model(openai_api_key: str, input_prompt: str) -> Optional[Dict]:
    if openai_api_key is None:
        return exception("OpenAI API key is required")

    client = openai.OpenAI(api_key=openai_api_key)
    conversation = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": input_prompt},
    ]

    try:
        response = client.chat.completions.create(
            model=OPENAI_MODEL_NAME,
            messages=conversation,
            max_completion_tokens=128000,
        )

        generated_protocol_content = response.choices[0].message.content.strip()
        return generated_protocol_content

    except ClientError as e:
        print(f"OpenAI client Error: {e}")
        return None
    except openai.APIConnectionError as e:
        print(f"OpenAI API error: {e}")
        return None    
    except Exception as e:
        print(f"Error during model invocation: {e}")
        return None
