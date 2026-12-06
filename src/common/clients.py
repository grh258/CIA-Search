"""Fábrica de clientes Azure (Managed Identity / DefaultAzureCredential)."""
import redis
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from openai import AzureOpenAI
from .config import get_settings

_cred = DefaultAzureCredential()


def aoai() -> AzureOpenAI:
    s = get_settings()
    token = get_bearer_token_provider(_cred, "https://cognitiveservices.azure.com/.default")
    return AzureOpenAI(
        azure_endpoint=s.azure_openai_endpoint,
        azure_ad_token_provider=token,
        api_version="2024-10-21",
    )


def search_client() -> SearchClient:
    s = get_settings()
    return SearchClient(s.azure_search_endpoint, s.azure_search_index, _cred)


def index_client() -> SearchIndexClient:
    return SearchIndexClient(get_settings().azure_search_endpoint, _cred)


def redis_client() -> redis.Redis | None:
    s = get_settings()
    if not s.redis_host:
        return None
    return redis.Redis(host=s.redis_host, port=s.redis_port, password=s.redis_password or None,
                       ssl=s.redis_port == 6380, decode_responses=False)
