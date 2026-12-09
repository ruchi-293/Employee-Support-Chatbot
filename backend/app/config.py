from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    database_url: str = "mysql+pymysql://chatbot:chatbot_pw@localhost:3306/employee_chatbot?charset=utf8mb4"
    jwt_secret: str                      # required, no default
    jwt_expire_minutes: int = 480
    cors_origins: str = "http://localhost:5173"

    admin_name: str = "Platform Admin"
    admin_email: str = "admin@acmecorp.com"
    admin_password: str                  # required, no default

    storage_dir: Path = BASE_DIR / "storage" / "uploads"
    vector_dir: Path = BASE_DIR / "storage" / "vector"
    model_dir: Path = BASE_DIR / "storage" / "models"
    max_upload_mb: int = 20

    embedding_backend: str = "sentence-transformers"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chunk_size: int = 900
    chunk_overlap: int = 150
    top_k: int = 5
    min_relevance: float = 0.30
    low_confidence: float = 0.45
    classifier_min_confidence: float = 0.60
    history_turns: int = 4

    llm_provider: str = "anthropic"
    llm_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    llm_base_url: str = ""
    llm_timeout: int = 60

    @field_validator("jwt_secret")
    @classmethod
    def _strong_secret(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return v

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
