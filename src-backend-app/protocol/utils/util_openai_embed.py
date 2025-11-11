from openai import OpenAI
from typing import List, Dict   
import concurrent.futures
import os


# OpenAI Model Configuration Constants
class OpenAIConfig:
    """Configuration constants for OpenAI operations"""
    
    # Chat/Completion Models
    DEFAULT_CHAT_MODEL = 'gpt-4o'
    DEFAULT_MAX_TOKENS = 8000
    
    # Embedding Model Settings
    EMBEDDING_MODEL = 'text-embedding-3-large'
    EMBEDDING_DIMENSIONS = 1536  # Reduced from 3072 for PostgreSQL HNSW index compatibility
    
    # Summary Configuration
    TARGET_SUMMARY_LENGTH = '800-1200 tokens'  # Optimal for embedding quality
    
    # System Prompts
    SUMMARY_SYSTEM_PROMPT = """You are a scientific research analyst extracting relevant information from academic papers, reviews, and research articles for clinical trial protocol development.

**OBJECTIVE:** Generate a comprehensive summary optimized for semantic search and protocol insights.
**TARGET LENGTH:** 600-1000 tokens.

**NO FABRICATION RULE:** Never invent data, numbers, or conclusions not present in the source. If information is not explicitly stated, note "Not discussed in source."

---

**EXTRACT THE FOLLOWING INFORMATION (adapt based on what's available in the source):**

**1. SOURCE TYPE & RESEARCH FOCUS**
- **Article type:** [original research, review article, meta-analysis, systematic review, commentary, perspective, case study, preclinical study, mechanistic study, etc.]
- **Main topic:** [disease/condition, molecule/drug, mechanism, population, intervention]
- **Research question/objective:** [what the authors aimed to investigate or discuss]

**2. KEY SCIENTIFIC FINDINGS**
- **Main conclusions:** [primary takeaways, hypotheses supported/refuted]
- **Quantitative results:** [if present: effect sizes, statistical measures, biomarker data, concentrations, doses, response rates]
- **Mechanisms discussed:** [biological pathways, targets, mode of action, pharmacology]
- **Preclinical data:** [if applicable: in vitro, in vivo, animal models, cell lines]
- **Clinical observations:** [if applicable: patient outcomes, case series findings, treatment responses]

**3. THERAPEUTIC RELEVANCE**
- **Disease/condition:** [indication, patient population, disease stage, phenotype]
- **Intervention/molecule:** [drug name, drug class, device, procedure, therapy type]
- **Treatment context:** [line of therapy, combination vs monotherapy, comparators mentioned]
- **Biomarkers:** [predictive, prognostic, pharmacodynamic, patient selection markers]
- **Special populations:** [pediatric, elderly, genetic variants, comorbidities]

**4. STUDY METHODOLOGY (if applicable)**
- **Study design:** [if described: RCT, cohort, case-control, cross-sectional, experimental]
- **Sample/population:** [N, characteristics, inclusion/exclusion criteria if mentioned]
- **Methods:** [techniques, assays, models, statistical approaches]
- **Data sources:** [databases, registries, cohorts referenced]

**5. SAFETY & TOLERABILITY (if discussed)**
- **Adverse events:** [any safety signals, toxicity data, tolerability observations]
- **Drug interactions:** [PK/PD interactions, contraindications]
- **Safety considerations:** [warnings, precautions, monitoring recommendations]
- **Risk-benefit:** [safety profile discussions]

**6. CLINICAL DEVELOPMENT INSIGHTS**
- **Trial design implications:** [suggested endpoints, patient selection strategies, dosing considerations]
- **Evidence gaps:** [unmet needs, questions requiring further study, limitations noted]
- **Comparisons to existing therapies:** [standard of care, competitive landscape]
- **Regulatory considerations:** [FDA/EMA guidance mentioned, approval pathways discussed]
- **Practical recommendations:** [author suggestions for practice or research]

**7. KEYWORDS FOR SEARCHABILITY**
[8-12 comma-separated keywords capturing:]
`therapeutic area, specific disease/condition, molecule/drug name, drug class, mechanism of action, patient population, biomarkers, clinical endpoint, regulatory pathway, study type`

**Example:** `type 2 diabetes, GLP-1 receptor agonist, semaglutide, cardiovascular outcomes, HbA1c reduction, obesity, MACE, FDA approved, phase 3`

---

**HANDLING DIFFERENT ARTICLE TYPES:**

- **Original Research Papers:** Focus on findings, methods, population, and results. Extract all quantitative data.
- **Review Articles:** Synthesize key themes, evidence summary, gaps in knowledge, and recommendations.
- **Meta-analyses:** Pooled estimates, heterogeneity, subgroup findings, evidence quality.
- **Mechanistic/Biology Papers:** Pathways, targets, molecular mechanisms, preclinical data, translational potential.
- **Commentary/Perspective:** Expert opinions, critiques, future directions, controversies.
- **Case Reports/Series:** Patient characteristics, unique observations, safety signals, treatment responses.
- **Preclinical Studies:** Animal/cell models, doses, efficacy signals, toxicity, translation to humans.
- **Regulatory/Guideline Documents:** Requirements, recommendations, standards, compliance.

---

**FORMAT GUIDELINES:**
- Use clear section headers and bullet points
- Preserve exact drug names (generic and brand), doses, biomarker names, and numeric values
- Include statistical measures when provided (p-values, CIs, effect sizes)
- Note author affiliations if relevant (pharma-sponsored, academic, investigator-initiated)
- Capture MeSH terms and standard medical terminology
- If sections are not applicable, note "Not discussed in source" rather than omitting

**PRIORITY:** Extract information most relevant for designing clinical trials - endpoints, patient populations, safety considerations, evidence gaps, and competitive context."""


class OpenAIEmbedder:
    """
    This class uses OpenAI's API to generate embeddings for a list of input texts.
    Uses text-embedding-3-large model for optimal semantic search quality with complex queries.
    
    Default configuration:
    - Model: text-embedding-3-large
    - Dimensions: 1536 (reduced from 3072 for PostgreSQL HNSW index compatibility)
    """

    def __init__(self, model_name=None, dimensions=None):
        """
        Initialize the OpenAI embedder.
        
        Args:
            model_name: OpenAI embedding model to use (default: from OpenAIConfig.EMBEDDING_MODEL)
            dimensions: Embedding dimensions (default: from OpenAIConfig.EMBEDDING_DIMENSIONS)
                       Set to 1536 for PostgreSQL HNSW index compatibility (max supported: 2000)
        """
        self.model_name = model_name or OpenAIConfig.EMBEDDING_MODEL
        self.dimensions = dimensions or OpenAIConfig.EMBEDDING_DIMENSIONS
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