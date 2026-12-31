"""All settings in one place.

Values come from, in order: arguments, environment variables prefixed ``ES_``,
``ai/.env``, then the defaults below.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# ai/src/enterprise_rag/config.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # ai/.env is found wherever the service is started from; a .env in the
        # current folder is read after it and wins.
        env_prefix="ES_",
        env_file=(REPO_ROOT / "ai" / ".env", ".env"),
        extra="ignore",
        populate_by_name=True,
    )

    # Holds the downloaded dataset, the subset, models and indexes.
    data_dir: Path = REPO_ROOT / "data"

    # --- Subset. Built once from `seed` so every experiment sees the same data.
    seed: int = 42
    subset_documents: int = Field(default=5000, gt=0)
    # Each source gets at least this many distractors, so small sources
    # (Confluence, Jira) are not swamped by Slack, which is 56% of the corpus.
    distractor_floor_per_source: int = Field(default=150, ge=0)
    # Share of each question type held out for reported results.
    heldout_fraction: float = Field(default=0.3, gt=0, lt=1)

    # --- Ingestion. Starting points; stage 2 experiments decide the final values.
    chunk_size: int = Field(default=1000, gt=0)  # characters
    chunk_overlap: int = Field(default=150, ge=0)
    redact_pii: bool = True
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embed_batch_size: int = Field(default=64, gt=0)
    # Documents chunked and embedded together; also how often progress updates.
    ingest_batch_docs: int = Field(default=16, gt=0)

    # A Qdrant server, for example http://localhost:6333. When empty the vector
    # index runs in memory and is refilled from data/index/chunks at startup.
    qdrant_url: str = ""

    # --- Retrieval. "mode[:alpha][+instruct][+rerankN]"; see RetrievalConfig.parse.
    # Chosen on the dev questions; see docs/decisions.md.
    retrieval: str = "hybrid_weighted:0.4"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    # What the embedding model expects before a search question (BGE models).
    query_instruction: str = "Represent this sentence for searching relevant passages: "
    # Passages returned for a question.
    top_k: int = Field(default=5, gt=0)

    # --- Generation. The provider, model and key are normally chosen in the UI and
    # kept in memory. These are optional starting values, read from `.env`.
    llm_provider: str = ""  # claude | openai | groq
    llm_model: str = ""
    anthropic_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="ANTHROPIC_API_KEY"
    )
    openai_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="OPENAI_API_KEY")
    groq_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="GROQ_API_KEY")
    # Upper limit on the length of a written answer, in tokens.
    answer_max_tokens: int = Field(default=4096, gt=0)

    # --- Server. Loopback only: the Go API is the only caller.
    host: str = "127.0.0.1"
    port: int = 8000
    # Shared with the Go API, which sends it as a bearer token.
    service_token: str = Field(
        default="", validation_alias=AliasChoices("AI_SERVICE_TOKEN", "ES_SERVICE_TOKEN")
    )

    @property
    def documents_path(self) -> Path:
        return self.data_dir / "documents" / "test.parquet"

    @property
    def questions_path(self) -> Path:
        return self.data_dir / "questions" / "test.parquet"

    @property
    def subset_dir(self) -> Path:
        return self.data_dir / "subset"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def eval_dir(self) -> Path:
        return self.data_dir / "eval"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"


@lru_cache
def get_settings() -> Settings:
    return Settings()
