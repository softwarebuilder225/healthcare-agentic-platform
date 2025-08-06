from pydoc import text
import torch
from transformers import AutoModel, AutoTokenizer
from sklearn.preprocessing import normalize
import logging

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

class StellaTextEmbedder:
    def __init__(self, model_dir="Marqo/dunzhang-stella_en_400M_v5"):
        """
        Initializes the model and tokenizer for generating embeddings.
        """
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.tokenizer = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
        self.model = AutoModel.from_pretrained(model_dir, trust_remote_code=True).to(self.device).eval()

    def get_text_embeddings(self, texts: list[str]) -> dict[str, dict]:
        """
        Generates normalized embeddings for a list of input texts.

        Args:
            texts (List[str]): List of input strings.

        Returns:
            np.ndarray: Normalized embedding matrix (N x D).
        """
        token_lengths = [self.get_token_length(text) for text in texts]
        logger.info(f"Token lengths: {token_lengths}")
        try:
            with torch.no_grad():
                inputs = self.tokenizer(
                    texts, padding="longest", truncation=True, return_tensors="pt"
                ).to(self.device)
                attention_mask = inputs["attention_mask"]
                last_hidden_state = self.model(**inputs)[0]
                masked = last_hidden_state.masked_fill(~attention_mask[..., None].bool(), 0.0)
                embeddings = masked.sum(dim=1) / attention_mask.sum(dim=1)[..., None]
                embeddings =normalize(embeddings.cpu().numpy())
                results= {text: {"embedding": embedding, "token_length": token_length} for token_length, text, embedding in zip(token_lengths, texts, embeddings)}
            return results
        except Exception as e:
            logger.error(f"Error generating embeddings: {e}")
            raise RuntimeError(f"Failed to generate embeddings: {e}")

    def get_token_length(self, text):
        """
        Returns the number of tokens in the input text.

        Args:
            text (str): Input text.

        Returns:
            int: Number of tokens.
        """
        return self.tokenizer(text, return_tensors="pt").input_ids.shape[1]