"""Fábrica de clientes Azure (Managed Identity / DefaultAzureCredential)."""
import redis
from redis_entraid.cred_provider import create_from_default_azure_credential
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from openai import AzureOpenAI
from .config import get_settings

_cred = DefaultAzureCredential()
_redis: redis.Redis | None = None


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
    """Azure Managed Redis con Entra ID. Usa DefaultAzureCredential: Managed Identity en Azure
    (AZURE_CLIENT_ID) o 'az login' en local. El token se renueva automaticamente."""
    global _redis
    s = get_settings()
    if not s.redis_host:
        return None
    if _redis is None:
        provider = create_from_default_azure_credential(("https://redis.azure.com/.default",))
        _redis = redis.Redis(host=s.redis_host, port=s.redis_port, ssl=True,
                             credential_provider=provider, decode_responses=False,
                             socket_timeout=3, socket_connect_timeout=3, health_check_interval=30)
    return _redis
