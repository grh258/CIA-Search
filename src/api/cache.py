"""Semantic query cache en Redis. La clave incluye corpus_version -> invalidación al re-ingestar."""
import json
import numpy as np
from src.common.clients import redis_client
from src.common.config import get_settings

MAX_ENTRIES = 500  # MVP: búsqueda lineal; para producción migrar a RediSearch vector


def _ver(r) -> str:
    v = r.get("corpus_version")
    return v.decode() if v else "0"


def lookup(q_vec: list[float], filt: str | None) -> dict | None:
    r = redis_client()
    if not r:
        return None
    s = get_settings()
    ns = f"sq:{_ver(r)}:{filt or ''}"
    q = np.asarray(q_vec, dtype=np.float32)
    q /= np.linalg.norm(q) + 1e-9
    for raw in r.lrange(ns, 0, MAX_ENTRIES):
        e = json.loads(raw)
        v = np.asarray(e["v"], dtype=np.float32)
        if float(q @ v) >= s.semantic_cache_threshold:
            return e["resp"]
    return None


def store(q_vec: list[float], filt: str | None, resp: dict) -> None:
    r = redis_client()
    if not r:
        return
    s = get_settings()
    ns = f"sq:{_ver(r)}:{filt or ''}"
    v = np.asarray(q_vec, dtype=np.float32)
    v /= np.linalg.norm(v) + 1e-9
    r.lpush(ns, json.dumps({"v": v.tolist(), "resp": resp}))
    r.ltrim(ns, 0, MAX_ENTRIES - 1)
    r.expire(ns, s.semantic_cache_ttl_s)
