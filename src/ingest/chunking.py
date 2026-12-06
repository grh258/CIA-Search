"""Chunking consciente del tipo de documento CIA.

- Markdown / manuales: por encabezados (#, ##, ###) con ventana máxima de tokens.
- DAGs (Python/Airflow): un chunk por bloque DAG/tarea + docstrings.
- Tablas (markdown de Document Intelligence): se mantienen enteras si caben.
"""
import ast
import re
from dataclasses import dataclass, field

import tiktoken

_enc = tiktoken.get_encoding("cl100k_base")
MAX_TOKENS = 500
OVERLAP = 60


@dataclass
class Chunk:
    text: str
    section: str = ""
    meta: dict = field(default_factory=dict)


def ntokens(t: str) -> int:
    return len(_enc.encode(t))


def _window(text: str, section: str) -> list[Chunk]:
    toks = _enc.encode(text)
    if len(toks) <= MAX_TOKENS:
        return [Chunk(text.strip(), section)]
    out, i = [], 0
    while i < len(toks):
        out.append(Chunk(_enc.decode(toks[i:i + MAX_TOKENS]).strip(), section))
        i += MAX_TOKENS - OVERLAP
    return out


def chunk_markdown(md: str) -> list[Chunk]:
    parts = re.split(r"(?m)^(#{1,3} .+)$", md)
    chunks: list[Chunk] = []
    section, buf = "", parts[0]
    if buf.strip():
        chunks += _window(buf, "")
    for i in range(1, len(parts), 2):
        section = parts[i].lstrip("# ").strip()
        body = parts[i + 1] if i + 1 < len(parts) else ""
        chunks += _window(f"{parts[i]}\n{body}", section)
    return [c for c in chunks if c.text]


def chunk_dag(src: str, filename: str) -> list[Chunk]:
    """Extrae docstring del módulo, definición del DAG y cada tarea/operador."""
    chunks: list[Chunk] = []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return _window(src, filename)

    mod_doc = ast.get_docstring(tree)
    if mod_doc:
        chunks.append(Chunk(f"DAG file {filename}\n{mod_doc}", "docstring"))

    lines = src.splitlines()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.With, ast.FunctionDef)):
            seg = "\n".join(lines[node.lineno - 1: getattr(node, "end_lineno", node.lineno)])
            if re.search(r"\b(DAG|Operator|Sensor|@task|@dag|TaskGroup)\b", seg):
                name = getattr(node, "name", "") or "task_block"
                chunks += _window(f"# {filename}\n{seg}", name)
    return chunks or _window(src, filename)


def infer_doc_type(path: str) -> str:
    p = path.lower()
    if p.endswith(".py") or "/dags/" in p or "dag" in p.rsplit("/", 1)[-1]:
        return "dag"
    if "plantilla" in p or "template" in p:
        return "template"
    if "lineamiento" in p or "guideline" in p or "estandar" in p:
        return "guideline"
    return "api_manual"
