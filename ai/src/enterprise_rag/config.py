"""All settings in one place.

Values come from, in order: arguments, environment variables prefixed ``ES_``,
the ``.env`` file, then the defaults below.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# ai/src/enterprise_rag/config.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ES_", env_file=".env", extra="ignore")

    # Holds the downloaded dataset, the subset and (later) the indexes.
    data_dir: Path = REPO_ROOT / "data"

    # Subset. Built once from `seed` so every experiment sees the same data.
    seed: int = 42
    subset_documents: int = Field(default=5000, gt=0)
    # Each source gets at least this many distractors, so small sources
    # (Confluence, Jira) are not swamped by Slack, which is 56% of the corpus.
    distractor_floor_per_source: int = Field(default=150, ge=0)
    # Share of each question type held out for reported results.
    heldout_fraction: float = Field(default=0.3, gt=0, lt=1)

    @property
    def documents_path(self) -> Path:
        return self.data_dir / "documents" / "test.parquet"

    @property
    def questions_path(self) -> Path:
        return self.data_dir / "questions" / "test.parquet"

    @property
    def subset_dir(self) -> Path:
        return self.data_dir / "subset"


@lru_cache
def get_settings() -> Settings:
    return Settings()
