"""Crea/actualiza el índice híbrido (BM25 + vector HNSW + semantic ranker)."""
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration, SearchField, SearchFieldDataType, SearchIndex, SearchableField,
    SemanticConfiguration, SemanticField, SemanticPrioritizedFields, SemanticSearch, SimpleField,
    VectorSearch, VectorSearchProfile,
)
from src.common.clients import index_client
from src.common.config import get_settings


def build_index() -> SearchIndex:
    s = get_settings()
    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True),
        SearchableField(name="title", type=SearchFieldDataType.String, analyzer_name="es.microsoft"),
        SearchableField(name="section", type=SearchFieldDataType.String, analyzer_name="es.microsoft"),
        SearchableField(name="content", type=SearchFieldDataType.String, analyzer_name="es.microsoft"),
        SimpleField(name="source", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="doc_type", type=SearchFieldDataType.String, filterable=True, facetable=True),
        SimpleField(name="version", type=SearchFieldDataType.String, filterable=True, facetable=True),
        SimpleField(name="chunk_index", type=SearchFieldDataType.Int32, sortable=True),
        SearchField(name="content_vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                    searchable=True, vector_search_dimensions=s.embed_dimensions,
                    vector_search_profile_name="vec-profile"),
    ]
    vs = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw", parameters={"m": 4, "efConstruction": 400,
                                                                        "efSearch": 500, "metric": "cosine"})],
        profiles=[VectorSearchProfile(name="vec-profile", algorithm_configuration_name="hnsw")],
    )
    sem = SemanticSearch(configurations=[SemanticConfiguration(
        name="sem-cfg",
        prioritized_fields=SemanticPrioritizedFields(
            title_field=SemanticField(field_name="title"),
            content_fields=[SemanticField(field_name="content")],
            keywords_fields=[SemanticField(field_name="section")]))])
    return SearchIndex(name=s.azure_search_index, fields=fields, vector_search=vs, semantic_search=sem)


if __name__ == "__main__":
    index_client().create_or_update_index(build_index())
    print("Índice listo:", get_settings().azure_search_index)
