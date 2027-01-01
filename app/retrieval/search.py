from typing import Any

import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel


class RetrievedChunk(BaseModel):
    id: int
    doc_id: str
    page_number: int | None
    title: str | None
    content: str
    rrf_score: float


HYBRID_SEARCH_SQL = """
WITH vector_search AS (
    SELECT
        id,
        ROW_NUMBER() OVER (ORDER BY embedding <=> %(embedding)s::vector) AS rank_vec
    FROM document_chunks
    ORDER BY embedding <=> %(embedding)s::vector
    LIMIT %(candidate_limit)s
),
lexical_search AS (
    SELECT
        id,
        ROW_NUMBER() OVER (
            ORDER BY ts_rank_cd(tsv, plainto_tsquery('portuguese', %(query_text)s)) DESC
        ) AS rank_lex
    FROM document_chunks
    WHERE tsv @@ plainto_tsquery('portuguese', %(query_text)s)
    ORDER BY ts_rank_cd(tsv, plainto_tsquery('portuguese', %(query_text)s)) DESC
    LIMIT %(candidate_limit)s
),
fused AS (
    SELECT
        COALESCE(v.id, l.id) AS id,
        COALESCE(1.0 / (%(rrf_k)s + v.rank_vec), 0.0) +
        COALESCE(1.0 / (%(rrf_k)s + l.rank_lex), 0.0) AS rrf_score
    FROM vector_search v
    FULL OUTER JOIN lexical_search l ON v.id = l.id
)
SELECT
    c.id,
    c.doc_id,
    c.page_number,
    c.title,
    c.content,
    f.rrf_score
FROM fused f
JOIN document_chunks c ON c.id = f.id
ORDER BY f.rrf_score DESC
LIMIT %(top_k)s;
"""


def hybrid_search(
    conn: psycopg.Connection[Any],
    query_text: str,
    query_embedding: list[float],
    top_k: int = 5,
    candidate_limit: int = 20,
    rrf_k: int = 60,
) -> list[RetrievedChunk]:
    """
    Executa busca híbrida (vetorial + lexical) combinada via Reciprocal Rank Fusion (RRF).
    """
    embedding_str = "[" + ",".join(map(str, query_embedding)) + "]"

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            HYBRID_SEARCH_SQL,
            {
                "query_text": query_text,
                "embedding": embedding_str,
                "candidate_limit": candidate_limit,
                "rrf_k": rrf_k,
                "top_k": top_k,
            },
        )
        rows = cur.fetchall()

    return [RetrievedChunk(**row) for row in rows]
