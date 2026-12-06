"""Configuración central. En Azure todo se autentica con Managed Identity."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    azure_openai_endpoint: str
    azure_openai_embed_deployment: str = "text-embedding-3-large"
    azure_openai_chat_deployment: str = "gpt-4o"
    embed_dimensions: int = 1024  # text-embedding-3-large admite reducir dimensiones

    azure_search_endpoint: str
    azure_search_index: str = "cia-knowledge"

    docintel_endpoint: str = ""
    storage_account_url: str = ""
    storage_container: str = "cia-raw"

    redis_host: str = ""
    redis_port: int = 6380
    redis_password: str = ""
    semantic_cache_threshold: float = 0.93
    semantic_cache_ttl_s: int = 86400

    applicationinsights_connection_string: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
