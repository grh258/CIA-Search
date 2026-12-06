"""Search API: /search (híbrido + semantic ranker) y /ask (RAG con citas)."""
import logging
import time
from typing import Literal

from azure.search.documents.models import VectorizedQuery
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.common.clients import aoai, search_client
from src.common.config import get_settings
from src.common.embeddings import embed_one
from . import cache

s = get_settings()
if s.applicationinsights_connection_string:
    from azure.monitor.opentelemetry import configure_azure_monitor
    configure_azure_monitor(connection_string=s.applicationinsights_connection_string)

log = logging.getLogger("api")
logging.basicConfig(level=logging.INFO)
app = FastAPI(title="CIA Knowledge Search", version="1.0.0")

DocType = Literal["api_manual", "dag", "guideline", "template"]
SELECT = ["id", "title", "section", "content", "source", "doc_type", "version"]

SYSTEM_PROMPT = (
    "Eres un asistente técnico de la Capa de Integración Alicorp (CIA). Responde SOLO con base en los "
    "fragmentos entregados. Cita cada afirmación con [n] según el número del fragmento. Si la "
    "información no está en los fragmentos, responde exactamente: 'No encontré esa información en la "
    "documentación CIA.' Responde en español y, si aplica, incluye ejemplos de endpoint/DAG tal como "
    "aparecen en la fuente."
)


class SearchReq(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    top_k: int = Field(5, ge=1, le=20)
    doc_type: DocType | None = None
    version: str | None = Field(None, pattern=r"^[\w.\-]+$", max_length=20)


def _filter(req: SearchReq) -> str | None:
    parts = []
    if req.doc_type:
        parts.append(f"doc_type eq '{req.doc_type}'")
    if req.version:
        parts.append(f"version eq '{req.version}'")
    return " and ".join(parts) or None


def run_search(req: SearchReq, vec: list[float]) -> list[dict]:
    res = search_client().search(
        search_text=req.query,
        vector_queries=[VectorizedQuery(vector=vec, k_nearest_neighbors=50, fields="content_vector")],
        query_type="semantic", semantic_configuration_name="sem-cfg",
        filter=_filter(req), select=SELECT, top=req.top_k,
    )
    return [{
        **{k: r[k] for k in SELECT},
        "score": r["@search.score"],
        "rerank_score": r.get("@search.reranker_score"),
    } for r in res]


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/search")
def search(req: SearchReq):
    t0 = time.perf_counter()
    vec = embed_one(req.query)
    t1 = time.perf_counter()
    hits = run_search(req, vec)
    t2 = time.perf_counter()
    log.info("search q=%r hits=%d embed_ms=%.0f search_ms=%.0f", req.query, len(hits),
             (t1 - t0) * 1000, (t2 - t1) * 1000)
    return {"results": hits, "latency_ms": {"embed": round((t1 - t0) * 1000), "search": round((t2 - t1) * 1000)}}


@app.post("/ask")
def ask(req: SearchReq):
    t0 = time.perf_counter()
    vec = embed_one(req.query)
    filt = _filter(req)
    cached = cache.lookup(vec, filt)
    if cached:
        log.info("ask cache_hit q=%r", req.query)
        return {**cached, "cache": "hit"}
    hits = run_search(req, vec)
    if not hits:
        raise HTTPException(404, "Sin resultados")
    ctx = "\n\n".join(f"[{i+1}] ({h['doc_type']} · {h['source']} · {h['section']})\n{h['content']}"
                      for i, h in enumerate(hits))
    out = aoai().chat.completions.create(
        model=s.azure_openai_chat_deployment, temperature=0.1, max_tokens=700,
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": f"Fragmentos:\n{ctx}\n\nPregunta: {req.query}"}],
    )
    resp = {
        "answer": out.choices[0].message.content,
        "sources": [{"n": i + 1, "source": h["source"], "section": h["section"], "doc_type": h["doc_type"]}
                    for i, h in enumerate(hits)],
        "usage": {"prompt_tokens": out.usage.prompt_tokens, "completion_tokens": out.usage.completion_tokens},
        "latency_ms": round((time.perf_counter() - t0) * 1000),
    }
    cache.store(vec, filt, resp)
    return {**resp, "cache": "miss"}
