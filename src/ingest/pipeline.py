"""Ingesta: Blob -> extracción (Document Intelligence / texto) -> chunking -> embeddings -> índice.

Uso:  python -m src.ingest.pipeline            (procesa todo el contenedor)
      python -m src.ingest.pipeline --local data/raw   (desarrollo sin Blob)
"""
import argparse
import hashlib
import logging
import pathlib
import time

from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeDocumentRequest
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient

from src.common.clients import redis_client, search_client
from src.common.config import get_settings
from src.common.embeddings import embed_texts
from .chunking import chunk_dag, chunk_markdown, infer_doc_type

log = logging.getLogger("ingest")
logging.basicConfig(level=logging.INFO)
_cred = DefaultAzureCredential()
TEXT_EXT = {".md", ".txt", ".yaml", ".yml", ".json"}
OCR_EXT = {".pdf", ".docx", ".pptx", ".png", ".jpg", ".jpeg", ".tiff"}


def _normalize(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def _ocr_to_markdown(data: bytes) -> str:
    s = get_settings()
    di = DocumentIntelligenceClient(s.docintel_endpoint, _cred)
    poller = di.begin_analyze_document(
        "prebuilt-layout", AnalyzeDocumentRequest(bytes_source=data),
        output_content_format="markdown")
    return poller.result().content


def extract(name: str, data: bytes) -> list:
    ext = pathlib.Path(name).suffix.lower()
    if ext == ".py":
        return chunk_dag(data.decode("utf-8", "replace"), name)
    if ext in TEXT_EXT:
        return chunk_markdown(_normalize(data.decode("utf-8", "replace")))
    if ext in OCR_EXT:
        return chunk_markdown(_normalize(_ocr_to_markdown(data)))
    log.warning("Extensión no soportada: %s", name)
    return []


def _doc_id(source: str, i: int) -> str:
    return hashlib.sha1(f"{source}#{i}".encode()).hexdigest()


def index_document(name: str, data: bytes, version: str = "1.0") -> int:
    chunks = extract(name, data)
    if not chunks:
        return 0
    vectors = embed_texts([f"{c.section}\n{c.text}" for c in chunks])
    doc_type = infer_doc_type(name)
    docs = [{
        "id": _doc_id(name, i),
        "source": name,
        "title": pathlib.Path(name).stem,
        "section": c.section,
        "content": c.text,
        "doc_type": doc_type,
        "version": version,
        "chunk_index": i,
        "content_vector": v,
    } for i, (c, v) in enumerate(zip(chunks, vectors))]
    sc = search_client()
    # Borrado previo de chunks viejos del mismo documento (re-ingesta idempotente)
    old = [{"id": d["id"]} for d in sc.search("*", filter=f"source eq '{name}'", select=["id"], top=1000)]
    if old:
        sc.delete_documents(old)
    for i in range(0, len(docs), 500):  # bulk indexing
        sc.upload_documents(docs[i:i + 500])
    return len(docs)


def _bump_corpus_version() -> None:
    """Invalida el semantic query cache: las claves incluyen esta versión."""
    r = redis_client()
    if r:
        r.set("corpus_version", str(int(time.time())))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", help="Carpeta local en lugar de Blob Storage")
    args = ap.parse_args()
    total = 0
    if args.local:
        for p in pathlib.Path(args.local).rglob("*"):
            if p.is_file():
                total += index_document(str(p.relative_to(args.local)), p.read_bytes())
    else:
        s = get_settings()
        cont = BlobServiceClient(s.storage_account_url, _cred).get_container_client(s.storage_container)
        for b in cont.list_blobs():
            total += index_document(b.name, cont.download_blob(b.name).readall())
    _bump_corpus_version()
    log.info("Chunks indexados: %d", total)


if __name__ == "__main__":
    main()
