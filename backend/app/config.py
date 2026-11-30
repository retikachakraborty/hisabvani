from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./hisabvani.db"
    groq_api_key: str | None = None
    groq_whisper_model: str = "whisper-large-v3-turbo"
    groq_extraction_model: str = "openai/gpt-oss-120b"
    auto_seed_demo: bool = True

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
