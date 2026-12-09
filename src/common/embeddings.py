"""Embeddings por lotes con caché por contenido (SHA-256) en Redis."""
import hashlib
import numpy as np
from .clients import aoai, redis_client
from .config import get_settings

BATCH = 64
EMB_TTL_S = 60 * 60 * 24 * 30  # 30 dias; con TTL la politica VolatileLRU puede expulsar si falta memoria


def _key(model: str, dims: int, text: str) -> str:
    return f"emb:{model}:{dims}:{hashlib.sha256(text.encode()).hexdigest()}"


def embed_texts(texts: list[str]) -> list[list[float]]:
    s = get_settings()
    r = redis_client()
    out: list[list[float] | None] = [None] * len(texts)
    pending: list[int] = []

    for i, t in enumerate(texts):
        hit = r.get(_key(s.azure_openai_embed_deployment, s.embed_dimensions, t)) if r else None
        if hit:
            out[i] = np.frombuffer(hit, dtype=np.float32).tolist()
        else:
            pending.append(i)

    client = aoai()
    for start in range(0, len(pending), BATCH):
        idx = pending[start:start + BATCH]
        resp = client.embeddings.create(
            model=s.azure_openai_embed_deployment,
            input=[texts[i] for i in idx],
            dimensions=s.embed_dimensions,
        )
        for i, d in zip(idx, resp.data):
            out[i] = d.embedding
            if r:
                r.set(_key(s.azure_openai_embed_deployment, s.embed_dimensions, texts[i]),
                      np.asarray(d.embedding, dtype=np.float32).tobytes(), ex=EMB_TTL_S)
    return out  # type: ignore[return-value]


def embed_one(text: str) -> list[float]:
    return embed_texts([text])[0]
