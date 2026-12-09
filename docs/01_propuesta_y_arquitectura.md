# CIA Knowledge Search — Enterprise LLM Search Engine con Indexación Semántica (Azure)
**Proyecto 6 · Certified AI/LLM Solution Architect · Diseño de Infraestructura Escalable** · Plataforma: *Azure*

## 1. Caso de uso
**Problema.** Los equipos que consumen e implementan la Capa de Integración Alicorp (CIA) pierden tiempo buscando en manuales de APIs, DAGs, lineamientos y plantillas dispersos.
**Solución.** Un buscador conversacional que responde en español con citas a la fuente (documento + sección) y permite filtrar por tipo de documento y versión.

| Aspecto | Definición |
|---|---|
| Tipos de datos | Manuales de APIs (MD), DAGs (Python/Airflow), lineamientos, plantillas, tablas y diagramas . |
| Volumen esperado (MVP) | 50–100 documentos, ~5k–10k chunks |
| Latencia objetivo | `/search` p95 < 1,5 s · `/ask` p95 < 6 s (cache hit < 0,5 s) |
| Precisión requerida | Recall@5 ≥ 0,85 · MRR ≥ 0,70 · respuestas con cita ≥ 95 % |
| Reglas de relevancia | 1. Coincidencia exacta de nombres de API/DAG pesa (BM25)<br>2. Intención semántica (vector)<br>3. Filtro por `doc_type` y `version`<br>4. Re-ranking semántico<br>5. Sin evidencia → "No encontré esa información" |

**KPIs:** Recall@K, Precision@K, MRR, latencia por etapa, Document Scoring Accuracy (ranking vs golden set), costo por 1k búsquedas, tasa de cache hit.

## 2. Selección de modelos e infraestructura
| Función | Elección | Justificación / trade-off |
|---|---|---|
| Embeddings | Azure OpenAI `text-embedding-3-large` (dim. 1024) | Mejor calidad multilingüe (español); reducir 3072→1024 baja almacenamiento y latencia con pérdida mínima. Alternativa open-source BGE-M3: más barato a escala pero exige GPU/operación propia |
| LLM de generación | Azure OpenAI `gpt-4o` | Buen seguimiento de instrucciones/citas y multimodal; `gpt-4o-mini` como opción de menor costo si el golden set lo permite |
| OCR/Layout | Azure AI Document Intelligence `prebuilt-layout` | Extrae tablas y estructura a Markdown; soporta PDFs escaneados |
| Búsqueda | Azure AI Search (Basic + semantic ranker) | Híbrido BM25+vector+RRF nativo, filtros, sharding por partición/réplica, analizador `es.microsoft` |
| Caché | Azure Managed Redis (Balanced_B0, autenticación Entra ID, política `VolatileLRU`) | Caché de embeddings + semantic query cache. Reemplaza a Azure Cache for Redis, cuyo retiro Microsoft ya anunció, y permite evolucionar a RediSearch/vectores |
| Cómputo | Azure Container Apps (API) + Container Apps Job (ingesta) | Escala a cero/HTTP, sin gestionar K8s, bajo costo |
| Observabilidad | Application Insights + Log Analytics | Trazas, métricas y KQL |

## 3. Patrones de diseño LLM
Obligatorio: **Semantic Indexing Pattern**. Complementarios: **Hybrid Search**, **Metadata-Oriented Retrieval**, **Reranking**, **RAG con citas** y **Semantic Query Cache**. *Multi-modal:* las imágenes/diagramas/tablas se convierten a texto estructurado vía Document Intelligence (OCR + layout) y se indexan como chunks asociados a su sección (alcance MVP; fusión de vectores de imagen queda como evolución).

**Scoring:** BM25 (léxico) + vector coseno (HNSW, k=50) → fusión **RRF** → **semantic ranker** (cross-encoder de Azure) → top-K al LLM.
**Trade-offs:** el semantic ranker mejora MRR pero agrega ~100–300 ms y costo por consulta; el caché semántico reduce costo pero puede devolver respuestas levemente desactualizadas → se invalida con `corpus_version`.

## 4. Contenerización
`Dockerfile` multi-stage (builder → base → `api` | `ingest` | `test`), imagen `python:3.12-slim`, usuario no root (UID 10001), sin secretos en la imagen (Managed Identity para todos los servicios, incluido Redis vía Entra ID), `HEALTHCHECK`, tests básicos en target `test` (`docker build --target test .`).

## 5. Orquestación
Azure Container Apps: API con autoescalado HTTP (1–5 réplicas), job manual de ingesta (re-ejecutable o programable con cron). **Por qué no AKS:** para el alcance, ACA da escalabilidad y menor costo operativo; AKS se justifica con >10 servicios o GPUs propias. **Costos:** ACA cobra por uso; el costo fijo dominante es AI Search (Basic) + Azure Managed Redis (B0).

## 6. Arquitectura completa
```mermaid
flowchart LR
  subgraph Ingesta
    U[Usuario/Admin sube docs] --> B[(Blob Storage cia-raw)]
    B --> J[Container Apps Job: ingest]
    J -->|PDF/DOCX/imagen| DI[Document Intelligence layout->Markdown]
    J -->|MD/TXT/DAG .py| CH[Chunking por tipo]
    DI --> CH
    CH --> EC{{Cache embeddings Redis}}
    EC --> AOE[Azure OpenAI embeddings-3-large]
    AOE --> IDX[(Azure AI Search índice híbrido)]
    J -->|bump corpus_version| RC[(Redis)]
  end
  subgraph Consulta
    Q[Cliente / Portal] --> API[Container Apps: FastAPI]
    API --> SC{{Semantic cache Redis}}
    SC -- hit --> Q
    SC -- miss --> EQ[Embedding de consulta]
    EQ --> HS[Búsqueda híbrida BM25+vector+RRF + filtros]
    IDX --> HS
    HS --> RR[Semantic ranker]
    RR --> LLM[GPT-4o: respuesta con citas]
    LLM --> API
  end
  API -.-> AI[(App Insights / Log Analytics)]
  J -.-> AI
```
**Flujo E2E:** subida → extracción/OCR → limpieza UTF-8 → chunking por tipo → embeddings en lote con caché → bulk indexing con metadatos → consulta → caché semántico → híbrido → re-ranking → generación con citas → log de métricas.

## 7. Pipeline de ingesta
- **Limpieza:** eliminación de nulos, normalización de saltos de línea/espacios, UTF-8 (`decode(..., "replace")`), OCR cuando es PDF/imagen.
- **Tablas:** Document Intelligence las devuelve en Markdown, preservando la estructura para que se recuperen como chunks completos.
- **Chunking semántico por tipo:** Markdown por encabezados (máx. 500 tokens, solape 60); DAGs por bloque `DAG/Operator/@task` + docstrings (vía `ast`); `doc_type` inferido (`api_manual`, `dag`, `guideline`, `template`).
- **Idempotencia:** `id = sha1(source#i)`; se borran los chunks previos del documento antes de re-indexar.

## 8. Embeddings + caching
- **Lotes** de 64 textos por llamada; dimensiones fijas en 1024.
- **Caché de embeddings:** clave `emb:{modelo}:{dims}:{sha256(texto)}` → una re-ingesta sin cambios cuesta ≈ 0 en embeddings.
- **Semantic query cache:** similitud coseno ≥ 0,93 por espacio `(corpus_version, filtro)`; TTL 24 h; máx. 500 entradas (MVP).
- **Invalidación:** cada ingesta actualiza `corpus_version`, lo que descarta todo el caché de consultas; el caché de embeddings se invalida solo si cambia el texto o el modelo.
- **Evaluación de costos:** `costo/1k = (1000 × (1−hit) × (tok_emb·p_emb + tok_ctx·p_in + tok_out·p_out)) + costo fijo prorrateado`. Medir `hit rate` y tokens con los logs (sección 11).

## 9. Indexación semántica distribuida
Azure AI Search con campos `content` (BM25, analizador `es.microsoft`), `content_vector` (HNSW coseno, 1024 dims) y metadatos filtrables/facetables (`doc_type`, `version`, `source`). **Bulk indexing** en lotes de 500; **sharding** mediante particiones (escala de almacenamiento) y réplicas (QPS/HA); **multi-periodo:** campo `version` + filtro para consultar versiones de APIs/DAGs. Multi-modal: tablas/figuras OCR → texto indexable (MVP).

## 10. Scoring y re-ranking
`python -m src.eval.evaluate data/golden_set.jsonl --k 5` compara **BM25 · vector · híbrido (RRF) · híbrido + semantic ranker** con Recall@K, Precision@K, MRR y latencia. Construir un golden set de ≥ 50 preguntas reales (3 tipos: endpoint de API, DAG, lineamiento). Experimento sugerido adicional: LLM re-ranker (GPT-4o puntuando 0–10 los 20 mejores) vs. semantic ranker. *Para TF-IDF como baseline:* `scikit-learn TfidfVectorizer` sobre los mismos chunks (script opcional).

## 11. Observabilidad
La API registra `embed_ms`, `search_ms`, `cache_hit`, tokens y consulta. KQL de ejemplo (Log Analytics):
```kusto
// Latencia por etapa
AppTraces | where Message startswith "search q=" 
| parse Message with * "embed_ms=" embed:double " search_ms=" search:double
| summarize p50_embed=percentile(embed,50), p95_search=percentile(search,95) by bin(TimeGenerated,1h)
// Consultas más frecuentes (heatmap) y tasa de cache
AppTraces | where Message startswith "ask cache_hit" | summarize hits=count() by bin(TimeGenerated,1d)
AppTraces | where Message startswith "search q=" | summarize n=count() by Message | top 20 by n
```
Dashboards: Azure Workbook con latencia p50/p95, QPS, hit rate, consultas sin resultados (candidatas a nuevos documentos). Calidad: RAGAS (faithfulness, answer relevancy, context precision) sobre el golden set, ejecutado como job offline.

## 12. Alcance MVP y plan de implementación
**Dentro del MVP:** ingesta (MD/PDF/DAG), índice híbrido, `/search`, `/ask` con citas, caché, IaC, evaluación comparativa, observabilidad básica.
**Fuera (evolución):** vectores de imagen (fusión texto+imagen), ACL por documento con Entra ID, UI web, caché semántico con RediSearch, pipeline CI/CD.

| Semana | Entregable | Req. |
|---|---|---|
| 1 | Inventario del corpus CIA, golden set (50 preguntas), definición de KPIs | 1, 2 |
| 2 | Bicep + despliegue base, Docker, tests | 4, 5, 6 |
| 3 | Pipeline de ingesta + chunking + OCR | 7 |
| 4 | Embeddings con caché, índice, bulk indexing | 8, 9 |
| 5 | `/search`, `/ask`, re-ranking, experimentos comparativos | 3, 10 |
| 6 | Observabilidad, RAGAS, documentación y lecciones aprendidas | 11, 12 |

## Seguridad
Managed Identity y RBAC (sin llaves de AOAI/Search/Storage/DI) y Entra ID con políticas de acceso de datos en Azure Managed Redis (`accessKeysAuthentication: Disabled`), `disableLocalAuth`, TLS 1.2, Blob sin acceso público. **Antes de indexar documentos reales de Alicorp**, confirmar con tu equipo las políticas de clasificación de información y usar red privada (Private Endpoints) para un entorno productivo.
