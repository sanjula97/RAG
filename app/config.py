from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""
    openai_api_key: str = ""
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    generation_model: str = "claude-sonnet-4-6"
    qdrant_path: str = "./qdrant_data"
    qdrant_collection: str = "ncd_chunks"
    chunk_size: int = 800
    min_chunk_size: int = 500
    chunk_overlap: int = 100
    top_k: int = 5
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    rerank_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rerank_candidates: int = 20
    prompt_version: str = ""  # empty means: use active_version from config/prompts.yaml
    api_key: str = ""  # empty means no key is required (local development only)
    rate_limit_per_minute: int = 10  # per client; 0 turns the limit off
    log_dir: str = "logs"
    log_questions: bool = True  # set to false to log only the question's length
    qdrant_url: str = ""  # empty means local mode (a folder); set it to use a Qdrant server
    qdrant_api_key: str = ""  # needed for Qdrant Cloud; leave empty for your own Docker Qdrant


@lru_cache
def get_settings() -> Settings:
    return Settings()