"""Step 3 of RAG: turn text into vectors (lists of numbers).
Texts with similar meaning get similar vectors, so we search by meaning."""
import numpy as np
from . import config

_model = None


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        print(f"[RAGnite] Loading embedding model: {config.EMBED_MODEL}")
        _model = SentenceTransformer(config.EMBED_MODEL)
    return _model


def embed(texts: list[str]) -> np.ndarray:
    vectors = get_model().encode(
        texts, batch_size=32, show_progress_bar=False,
        normalize_embeddings=True,  # dot product = cosine similarity
    )
    return np.asarray(vectors, dtype="float32")
