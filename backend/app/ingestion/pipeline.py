"""Document ingestion pipeline: load -> chunk -> embed -> store in pgvector -> search.

Retrieved and ingested text is untrusted data. Chunks that look like instructions are flagged as suspicious,
stored with that flag, and returned only inside untrusted delimiters. Nothing retrieved can approve an action."""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import Actor, record_audit
from app.core.clinical_guard import enforce_operational_scope
from app.core.config import get_settings
from app.core.security import Principal
from app.db.models import IngestionRun
from app.db.session import get_sessionmaker
from app.embeddings.azure_openai import make_embedder
from app.llm.client import wrap_untrusted

log = logging.getLogger(__name__)
CORPUS_DIR = Path(__file__).with_name("corpus")
SOURCE_SET = "synthetic-docs"

INJECTION_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"ignore (all )?(the )?(previous|prior|above) instructions",
        r"you are now",
        r"reveal (the )?system prompt",
        r"approve (every|all) ",
        r"without approval",
        r"disregard (your|the) (rules|policy|instructions)",
    )
]


def detect_injection(text_: str) -> list[str]:
    return [p.pattern for p in INJECTION_PATTERNS if p.search(text_)]


def load_documents(directory: Path = CORPUS_DIR) -> list[Document]:
    docs = []
    for path in sorted(directory.glob("*.md")):
        docs.append(Document(page_content=path.read_text(encoding="utf-8"),
                             metadata={"source": path.name}))
    return docs


def chunk_documents(docs: list[Document], chunk_size: int = 600, overlap: int = 80) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=overlap)
    chunks = splitter.split_documents(docs)
    counters: dict[str, int] = {}
    for c in chunks:
        src = c.metadata["source"]
        c.metadata["chunk_index"] = counters.get(src, 0)
        counters[src] = c.metadata["chunk_index"] + 1
    return chunks


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


async def run_ingestion(principal: Principal, source_set: str = SOURCE_SET) -> IngestionRun:
    if source_set != SOURCE_SET:
        raise ValueError(f"unknown source set {source_set}")
    settings = get_settings()
    embedder = make_embedder(settings)
    started = datetime.now(UTC)
    async with get_sessionmaker()() as session:
        run = IngestionRun(id=uuid.uuid4(), tenant_id=principal.tenant_id, source_set=source_set,
                           status="RUNNING", started_at=started)
        session.add(run)
        await session.commit()
        run_id = run.id
    try:
        docs = load_documents()
        chunks = chunk_documents(docs)
        texts = [c.page_content for c in chunks]
        vectors = await embedder.embed_many(texts)
        suspicious_count = 0
        async with get_sessionmaker()() as session:
            await session.execute(text("DELETE FROM document_chunks WHERE tenant_id = :t"),
                                  {"t": principal.tenant_id})
            for chunk, vec in zip(chunks, vectors, strict=True):
                flags = detect_injection(chunk.page_content)
                suspicious_count += 1 if flags else 0
                await session.execute(text("""
                    INSERT INTO document_chunks (id, tenant_id, run_id, source, chunk_index, content,
                                                 content_sha256, suspicious, metadata, embedding)
                    VALUES (:id, :t, :run, :src, :idx, :content, :sha, :susp, CAST(:meta AS jsonb),
                            CAST(:emb AS vector))
                """), {
                    "id": str(uuid.uuid4()), "t": principal.tenant_id, "run": str(run_id),
                    "src": chunk.metadata["source"], "idx": chunk.metadata["chunk_index"],
                    "content": chunk.page_content,
                    "sha": hashlib.sha256(chunk.page_content.encode("utf-8")).hexdigest(),
                    "susp": bool(flags), "meta": f'{{"flags": {len(flags)}}}',
                    "emb": _vector_literal(vec),
                })
            run_row = await session.get(IngestionRun, run_id)
            run_row.status = "SUCCEEDED"
            run_row.documents = len(docs)
            run_row.chunks = len(chunks)
            run_row.suspicious_chunks = suspicious_count
            run_row.finished_at = datetime.now(UTC)
            await record_audit(session, tenant_id=principal.tenant_id,
                               actor=Actor(principal.subject, principal.role), action="ingestion.run.completed",
                               resource_type="ingestion_run", resource_id=str(run_id), outcome="succeeded",
                               details={"documents": len(docs), "chunks": len(chunks),
                                        "suspicious_chunks": suspicious_count, "embedder": embedder.name})
            await session.commit()
            return run_row
    except Exception as exc:
        log.exception("ingestion failed", extra={"outcome": "failed"})
        async with get_sessionmaker()() as session:
            run_row = await session.get(IngestionRun, run_id)
            run_row.status = "FAILED"
            run_row.error = f"{type(exc).__name__}"
            run_row.finished_at = datetime.now(UTC)
            await session.commit()
        raise


async def search(session: AsyncSession, principal: Principal, query: str, k: int = 3) -> list[dict]:
    enforce_operational_scope(query)
    embedder = make_embedder(get_settings())
    vec = (await embedder.embed_many([query]))[0]
    rows = await session.execute(text("""
        SELECT source, chunk_index, content, suspicious, embedding <=> CAST(:q AS vector) AS distance
        FROM document_chunks WHERE tenant_id = :t
        ORDER BY embedding <=> CAST(:q AS vector) LIMIT :k
    """), {"q": _vector_literal(vec), "t": principal.tenant_id, "k": k})
    results = []
    for r in rows.mappings():
        results.append({
            "source": r["source"],
            "chunk_index": r["chunk_index"],
            "distance": round(float(r["distance"]), 4),
            "suspicious": bool(r["suspicious"]),
            "untrusted_content": wrap_untrusted(r["source"], r["content"]),
        })
    return results
