from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from openai import APITimeoutError, RateLimitError
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.agent.orquestrator import run_agent, run_agent_stream
from app.agent.schemas import AgentRunResult, QuestionBody
from app.core.config import settings
from app.core.database import get_connection
from app.core.rate_limit import SlidingWindowRateLimiter
from app.ingestion.chunker import DocumentChunk, build_chunks
from app.ingestion.parser import parse_document

app = FastAPI(title="AI Support Copilot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

chat_rate_limiter = SlidingWindowRateLimiter(
    bucket="chat",
    rules=[
        (settings.RATE_LIMIT_CHAT_PER_MIN, 60),
        (settings.RATE_LIMIT_CHAT_PER_DAY, 86_400),
    ],
)
ingest_rate_limiter = SlidingWindowRateLimiter(
    bucket="ingest",
    rules=[
        (settings.RATE_LIMIT_INGEST_PER_MIN, 60),
        (settings.RATE_LIMIT_INGEST_PER_DAY, 86_400),
    ],
)
ALLOWED_EXTENSIONS = {".pdf", ".md"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "text/markdown",
    "text/x-markdown",
    "text/plain",  # alguns clientes/navegadores enviam .md como text/plain
}

INSERT_CHUNK_SQL = """
INSERT INTO document_chunks (doc_id, page_number, title, content, metadata, embedding)
VALUES (%s, %s, %s, %s, %s, %s::vector);
"""

LIST_DOCUMENTS_SQL = """
SELECT
    doc_id,
    MIN(title) AS title,
    MIN(metadata->>'source_file') AS source_file,
    COUNT(*)::int AS chunks_count,
    MAX(created_at) AS updated_at
FROM document_chunks
GROUP BY doc_id
ORDER BY MAX(created_at) DESC;
"""


@app.exception_handler(RateLimitError)
async def groq_rate_limit_handler(_request: Request, _exc: RateLimitError):
    return JSONResponse(
        status_code=429,
        content={
            "detail": "Limite de taxa do provedor LLM atingido. Tente novamente em instantes."
        },
    )


@app.exception_handler(APITimeoutError)
async def groq_timeout_handler(_request: Request, _exc: APITimeoutError):
    return JSONResponse(
        status_code=504,
        content={"detail": "Tempo limite excedido ao aguardar resposta do provedor LLM."},
    )


def save_chunks(
    chunks: list[DocumentChunk],
    embeddings: list[list[float]],
    replace_existing: bool = True,
) -> int:
    if not chunks:
        return 0

    rows = [
        (
            chunk.doc_id,
            chunk.page_number,
            chunk.title,
            chunk.content,
            Jsonb(chunk.metadata),
            "[" + ",".join(map(str, embedding)) + "]",
        )
        for chunk, embedding in zip(chunks, embeddings, strict=True)
    ]

    with get_connection() as conn, conn.cursor() as cur:
        if replace_existing:
            cur.execute(
                "DELETE FROM document_chunks WHERE doc_id = %s;",
                (chunks[0].doc_id,),
            )
        cur.executemany(INSERT_CHUNK_SQL, rows)
    return len(rows)


def _embed_documents(texts: list[str]) -> list[list[float]]:
    if settings.EMBEDDING_PROVIDER == "gemini":
        from app.retrieval.embeddings_gemini import embed_texts

        return embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")

    from app.retrieval.embeddings import embed_texts

    return embed_texts(texts)


def _process_and_save(
    content: bytes,
    filename: str,
    doc_id: str,
    title_override: str | None,
) -> int:
    sections = parse_document(content, filename, title_override=title_override)
    chunks = build_chunks(
        sections,
        doc_id=doc_id,
        source_file=filename,
    )
    if not chunks:
        return 0

    embeddings = _embed_documents([chunk.content for chunk in chunks])
    return save_chunks(chunks, embeddings, replace_existing=True)


@app.get("/health")
def health():
    try:
        with get_connection(use_vector=False) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1;")
            cur.fetchone()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Banco de dados indisponível: {exc}",
        ) from exc

    return {"status": "ok", "database": "ok"}


@app.get("/documents")
def list_documents():
    with get_connection(use_vector=False) as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(LIST_DOCUMENTS_SQL)
        rows = cur.fetchall()
    return {"documents": rows}


@app.delete("/documents/{doc_id}")
def delete_document(doc_id: str):
    with get_connection(use_vector=False) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM document_chunks WHERE doc_id = %s;", (doc_id,))
        deleted = cur.rowcount

    if deleted == 0:
        raise HTTPException(
            status_code=404,
            detail=f"Documento '{doc_id}' não encontrado.",
        )

    return {"doc_id": doc_id, "chunks_deleted": deleted}


@app.post("/ingest", dependencies=[Depends(ingest_rate_limiter)])
async def ingest(
    document: UploadFile,
    doc_id: str | None = Form(default=None),
    title: str | None = Form(default=None),
):
    filename = document.filename or ""
    ext = Path(filename).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS or (
        document.content_type and document.content_type not in ALLOWED_CONTENT_TYPES
    ):
        raise HTTPException(
            status_code=400,
            detail="Formato inválido. Envie apenas arquivos .pdf ou .md.",
        )

    content = await document.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Arquivo muito grande. O limite máximo é 10 MB.",
        )

    if ext == ".pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Arquivo PDF inválido ou corrompido.",
        )

    resolved_doc_id = (doc_id or "").strip() or Path(filename).stem or str(uuid4())
    resolved_title = title.strip() if title and title.strip() else None

    try:
        saved = await run_in_threadpool(
            _process_and_save,
            content,
            filename,
            resolved_doc_id,
            resolved_title,
        )
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=400,
            detail="Arquivo Markdown inválido: esperado UTF-8.",
        ) from exc

    if saved == 0:
        raise HTTPException(
            status_code=400,
            detail="Nenhum texto extraído do documento.",
        )

    return {
        "doc_id": resolved_doc_id,
        "chunks_saved": saved,
    }


@app.post("/chat", response_model=AgentRunResult, dependencies=[Depends(chat_rate_limiter)])
def chat(payload: QuestionBody):
    return run_agent(payload.question)


@app.post("/chat/stream", dependencies=[Depends(chat_rate_limiter)])
def stream_response(payload: QuestionBody):
    return StreamingResponse(
        run_agent_stream(payload.question),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
