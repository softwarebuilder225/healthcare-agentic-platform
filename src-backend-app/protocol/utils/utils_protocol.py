import tiktoken
from transformers import GPT2TokenizerFast

# default tokenizer to get a approximation of token count
tokenizer = GPT2TokenizerFast.from_pretrained("gpt2")


def openai_count_tokens(text: str, model: str = "gpt-3.5-turbo") -> int:
    """Count tokens in text using tiktoken"""
    try:
        encoding = tiktoken.encoding_for_model(model)
        return len(encoding.encode(text))
    except:
        # Fallback estimation
        return len(text.split()) * 1.3


def estimate_appr_token_count(text: str) -> int:
    return len(tokenizer.encode(text))