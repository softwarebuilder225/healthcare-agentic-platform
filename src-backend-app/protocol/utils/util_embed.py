from openai import OpenAI
from typing import List, Dict   
import concurrent.futures
import os


class OpenAIEmbedder:
    """
    This class uses OpenAI's API to generate embeddings for a list of input texts.
    It follows a similar structure to the StellaTextEmbedder for consistency and learning.
    """

    def __init__(self, model_name="text-embedding-3-small", dimensions=1024):
        self.model_name = model_name
        self.dimensions = dimensions
        self._client = None  # Lazy initialization

    @property
    def client(self):
        """Lazy initialization of OpenAI client"""
        if self._client is None:
            
            # Verify the API key is available
            if not os.environ.get('OPENAI_API_KEY'):
                raise ValueError("OPENAI_API_KEY not found in environment variables. Please check your SSM configuration.")
            
            self._client = OpenAI()
        return self._client

    def get_text_embeddings(self, texts: List[str]) -> Dict[str, Dict]:
        results = {}

        def fetch_embedding(text):
            # Call OpenAI API to get the embedding for the text
            response = self.client.embeddings.create(
                model=self.model_name,
                input=text,
                encoding_format="float",
                dimensions=self.dimensions
            )
            embedding = response.data[0].embedding
            token_length = response.usage.total_tokens
            return text, {"embedding": embedding, "token_length": token_length}

        # Using ThreadPoolExecutor to process API calls in parallel
        with concurrent.futures.ThreadPoolExecutor() as executor:
            # Map each text to a future
            future_to_text = {executor.submit(fetch_embedding, text): text for text in texts}
            for future in concurrent.futures.as_completed(future_to_text):
                text, result = future.result()
                results[text] = result

        return results

if __name__ == "__main__":
    embedder = OpenAIEmbedder()
    sample_texts = ["Hello, world!", "This is a test."]
    embeddings = embedder.get_text_embeddings(sample_texts)
    print(embeddings)



# from pydoc import text
# import torch
# from transformers import AutoModel, AutoTokenizer
# from sklearn.preprocessing import normalize
# import logging

# logger = logging.getLogger(__name__)
# logging.basicConfig(level=logging.INFO)

# class StellaTextEmbedder:
#     def __init__(self, model_dir="Marqo/dunzhang-stella_en_400M_v5"):
#         """
#         Initializes the model and tokenizer for generating embeddings.
#         """
#         self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
#         self.tokenizer = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
#         self.model = AutoModel.from_pretrained(model_dir, trust_remote_code=True).to(self.device).eval()

#     def get_text_embeddings(self, texts: list[str]) -> dict[str, dict]:
#         """
#         Generates normalized embeddings for a list of input texts.

#         Args:
#             texts (List[str]): List of input strings.

#         Returns:
#             np.ndarray: Normalized embedding matrix (N x D).
#         """
#         token_lengths = [self.get_token_length(text) for text in texts]
#         logger.info(f"Token lengths: {token_lengths}")
#         try:
#             with torch.no_grad():
#                 inputs = self.tokenizer(
#                     texts, padding="longest", truncation=True, return_tensors="pt"
#                 ).to(self.device)
#                 attention_mask = inputs["attention_mask"]
#                 last_hidden_state = self.model(**inputs)[0]
#                 masked = last_hidden_state.masked_fill(~attention_mask[..., None].bool(), 0.0)
#                 embeddings = masked.sum(dim=1) / attention_mask.sum(dim=1)[..., None]
#                 embeddings =normalize(embeddings.cpu().numpy())
#                 results= {text: {"embedding": embedding, "token_length": token_length} for token_length, text, embedding in zip(token_lengths, texts, embeddings)}
#             return results
#         except Exception as e:
#             logger.error(f"Error generating embeddings: {e}")
#             raise RuntimeError(f"Failed to generate embeddings: {e}")

#     def get_token_length(self, text):
#         """
#         Returns the number of tokens in the input text.

#         Args:
#             text (str): Input text.

#         Returns:
#             int: Number of tokens.
#         """
#         return self.tokenizer(text, return_tensors="pt").input_ids.shape[1]