import psycopg
from pgvector.psycopg import register_vector

from app.core.config import settings


def get_connection(use_vector: bool = True) -> psycopg.Connection:
    conn = psycopg.connect(settings.DATABASE_URL)
    if use_vector:
        register_vector(conn)
    return conn


def init_db() -> None:
    # use_vector=False porque na 1ª execução a extensão ainda pode não existir
    with get_connection(use_vector=False) as conn, conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        cur.execute("""
                CREATE TABLE IF NOT EXISTS document_chunks (
                id BIGSERIAL PRIMARY KEY,
                doc_id TEXT NOT NULL,
                page_number INT,
                title TEXT,
                content TEXT NOT NULL,
                metadata JSONB DEFAULT '{}'::jsonb,
                embedding VECTOR(1536) NOT NULL,
                -- Coluna gerada automaticamente pelo Postgres para busca lexical (em português)
                tsv TSVECTOR GENERATED ALWAYS AS (
                    to_tsvector('portuguese', coalesce(title, '') || ' ' || content)
                ) STORED,
                created_at TIMESTAMPTZ DEFAULT NOW()
                );

                -- Índice HNSW para busca vetorial rápida (similaridade de cosseno)
                CREATE INDEX IF NOT EXISTS idx_chunks_embedding
                    ON document_chunks USING hnsw (embedding vector_cosine_ops);

                -- Índice GIN para busca textual (Full-Text Search / tsvector)
                CREATE INDEX IF NOT EXISTS idx_chunks_tsv
                    ON document_chunks USING gin (tsv);
                );
                """)


if __name__ == "__main__":
    init_db()
    print("Banco inicializado com sucesso!")
