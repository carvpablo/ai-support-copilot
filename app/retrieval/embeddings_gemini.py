import math

from google import genai
from google.genai import types

from app.core.config import settings

_client: genai.Client | None = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        if not settings.GEMINI_API_KEY:
            raise RuntimeError(
                "GEMINI_API_KEY não configurada no ambiente/.env."
            )
        _client = genai.Client(api_key=settings.GEMINI_API_KEY)
    return _client


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return vector
    return [v / norm for v in vector]


def embed_texts(
    texts: list[str],
    model: str | None = None,
    task_type: str = "RETRIEVAL_DOCUMENT",
) -> list[list[float]]:
    """Gera embeddings em lote via Google Gemini API (768 dimensões por padrão, normalizados)."""
    if not texts:
        return []

    client = _get_client()
    resolved_model = model or settings.GEMINI_EMBEDDING_MODEL

    response = client.models.embed_content(
        model=resolved_model,
        contents=texts,
        config=types.EmbedContentConfig(
            output_dimensionality=settings.GEMINI_EMBEDDING_DIM,
            task_type=task_type,
        ),
    )

    return [_l2_normalize(list(emb.values)) for emb in response.embeddings]
