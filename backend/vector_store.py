"""Step 4 of RAG: store vectors and find the closest ones to a question.

Uses FAISS (fast similarity search by Meta). Vectors and chunk text are
saved to disk, so uploaded documents survive a server restart.
"""
import json
import threading

import numpy as np

from . import config

try:
    import faiss
except ImportError:  # falls back to plain numpy search if FAISS is missing
    faiss = None

VECTORS_FILE = config.INDEX_DIR / "vectors.npy"
META_FILE = config.INDEX_DIR / "metadata.json"


class VectorStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.vectors = None      # numpy array, one row per chunk
        self.metadata = []       # one dict per chunk: text, page, doc_id, filename
        self.index = None
        self._load()

    # ---------- saving / loading ----------
    def _load(self):
        if VECTORS_FILE.exists() and META_FILE.exists():
            self.vectors = np.load(VECTORS_FILE)
            self.metadata = json.loads(META_FILE.read_text(encoding="utf-8"))
            self._rebuild_index()
            print(f"[RAGnite] Loaded {len(self.metadata)} chunks from disk")

    def _save(self):
        if self.vectors is None or len(self.metadata) == 0:
            VECTORS_FILE.unlink(missing_ok=True)
            META_FILE.unlink(missing_ok=True)
            return
        np.save(VECTORS_FILE, self.vectors)
        META_FILE.write_text(json.dumps(self.metadata, ensure_ascii=False), encoding="utf-8")

    def _rebuild_index(self):
        if self.vectors is None or len(self.vectors) == 0:
            self.index = None
            return
        if faiss is not None:
            self.index = faiss.IndexFlatIP(self.vectors.shape[1])  # inner product = cosine
            self.index.add(self.vectors)
        else:
            self.index = "numpy"

    # ---------- public methods ----------
    def add(self, vectors, metas):
        with self.lock:
            if self.vectors is None:
                self.vectors = vectors
            else:
                self.vectors = np.vstack([self.vectors, vectors])
            self.metadata.extend(metas)
            self._rebuild_index()
            self._save()

    def search(self, query_vec, k):
        with self.lock:
            if self.index is None:
                return []
            k = min(k, len(self.metadata))
            q = query_vec.reshape(1, -1).astype("float32")
            if faiss is not None:
                scores, ids = self.index.search(q, k)
                pairs = zip(ids[0], scores[0])
            else:
                sims = self.vectors @ q[0]
                top = np.argsort(-sims)[:k]
                pairs = ((i, sims[i]) for i in top)
            results = []
            for i, score in pairs:
                if i < 0:
                    continue
                item = dict(self.metadata[int(i)])
                item["score"] = float(score)
                results.append(item)
            return results

    def delete_document(self, doc_id):
        with self.lock:
            keep = [i for i, m in enumerate(self.metadata) if m["doc_id"] != doc_id]
            removed = len(self.metadata) - len(keep)
            if removed:
                self.metadata = [self.metadata[i] for i in keep]
                self.vectors = self.vectors[keep] if keep else None
                self._rebuild_index()
                self._save()
            return removed

    def list_documents(self):
        docs = {}
        for m in self.metadata:
            d = docs.setdefault(m["doc_id"], {
                "doc_id": m["doc_id"], "filename": m["filename"],
                "chunks": 0, "uploaded_at": m.get("uploaded_at", ""),
                "source": m.get("source", "upload"), "category": m.get("category", "uploads"),
                "url": m.get("url", ""), "published": m.get("published", ""),
            })
            d["chunks"] += 1
        return list(docs.values())

    def clear(self):
        with self.lock:
            self.vectors, self.metadata, self.index = None, [], None
            self._save()


store = VectorStore()
