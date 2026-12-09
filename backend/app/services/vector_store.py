"""FAISS vector index. Vector ids == chunks.id in the database, which is the chunk -> document mapping."""
import json
import shutil
import threading
from functools import lru_cache
from pathlib import Path

import faiss
import numpy as np

from ..config import get_settings
from .embeddings import get_embedder


class VectorStore:
    def __init__(self, directory: Path, dim: int, signature: str):
        self.dir, self.dim, self.signature = directory, dim, signature
        self.index_path, self.meta_path = directory / "chunks.faiss", directory / "meta.json"
        self._lock = threading.RLock()
        directory.mkdir(parents=True, exist_ok=True)
        self.index = self._load()

    def _load(self):
        if self.index_path.exists() and self.meta_path.exists():
            meta = json.loads(self.meta_path.read_text())
            if meta.get("signature") != self.signature or meta.get("dim") != self.dim:
                raise RuntimeError(
                    "The vector index was built with a different embedding model. "
                    "Run `python -m scripts.rebuild_index` to re-embed all documents."
                )
            return faiss.read_index(str(self.index_path))
        return faiss.IndexIDMap2(faiss.IndexFlatIP(self.dim))  # cosine similarity on normalised vectors

    @property
    def count(self) -> int:
        return int(self.index.ntotal)

    def add(self, ids: list[int], vectors: np.ndarray) -> None:
        with self._lock:
            self.index.add_with_ids(np.ascontiguousarray(vectors, dtype="float32"), np.asarray(ids, dtype="int64"))

    def remove(self, ids: list[int]) -> None:
        if ids:
            with self._lock:
                self.index.remove_ids(np.asarray(ids, dtype="int64"))

    def search(self, vector: np.ndarray, k: int) -> list[tuple[int, float]]:
        with self._lock:
            if self.index.ntotal == 0:
                return []
            scores, ids = self.index.search(np.asarray(vector, dtype="float32").reshape(1, -1), min(k, self.index.ntotal))
        return [(int(i), float(s)) for i, s in zip(ids[0], scores[0]) if i != -1]

    def save(self) -> None:
        with self._lock:
            tmp = self.index_path.with_suffix(".tmp")
            faiss.write_index(self.index, str(tmp))
            tmp.replace(self.index_path)
            self.meta_path.write_text(json.dumps({"signature": self.signature, "dim": self.dim}))


@lru_cache
def get_store() -> VectorStore:
    emb = get_embedder()
    return VectorStore(get_settings().vector_dir, emb.dim, emb.signature)


def wipe_store() -> None:
    """Delete the on-disk index (used by rebuild)."""
    get_store.cache_clear()
    shutil.rmtree(get_settings().vector_dir, ignore_errors=True)
