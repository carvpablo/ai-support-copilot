from sentence_transformers import SentenceTransformer

from app.core.config import settings

_models: dict[str, SentenceTransformer] = {}


def _get_model(model_name: str | None = None) -> SentenceTransformer:
    resolved_name = model_name or settings.EMBEDDING_MODEL
    if resolved_name not in _models:
        try:
            _models[resolved_name] = SentenceTransformer(
                resolved_name, local_files_only=True
            )
        except OSError:
            _models[resolved_name] = SentenceTransformer(resolved_name)
    return _models[resolved_name]


def embed_texts(
    texts: list[str],
    model: str | None = None,
) -> list[list[float]]:
    """Gera embeddings localmente em lote (384 dimensões por padrão)."""
    if not texts:
        return []

    st_model = _get_model(model)
    vectors = st_model.encode(texts, normalize_embeddings=True)
    return vectors.tolist()
