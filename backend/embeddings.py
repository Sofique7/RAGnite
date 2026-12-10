"""Step 3 of RAG: turn text into vectors (lists of numbers).

Texts with similar meaning get vectors that point in a similar
direction, so we can search by meaning instead of exact words.
"""
import threading

import numpy as np

from . import config

_model = None
_lock = threading.Lock()


def get_model():
    global _model
    with _lock:
        if _model is None:
            from sentence_transformers import SentenceTransformer
            print(f"[RAGnite] Loading embedding model: {config.EMBED_MODEL}")
            _model = SentenceTransformer(config.EMBED_MODEL)
    return _model


def embed(texts: list[str]) -> np.ndarray:
    vectors = get_model().encode(
        texts,
        batch_size=32,
        show_progress_bar=False,
        normalize_embeddings=True,   # so dot product = cosine similarity
    )
    return np.asarray(vectors, dtype="float32")
