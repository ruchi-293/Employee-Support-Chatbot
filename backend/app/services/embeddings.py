"""Embedding backends. Default: Sentence Transformers. `hashing` is an offline/test fallback (lexical, NOT semantic)."""
import re
import threading
from functools import lru_cache

import numpy as np

from ..config import get_settings


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.dim = int(self.model.get_sentence_embedding_dimension())
        self.signature = f"st:{model_name}"
        self._lock = threading.Lock()

    def encode(self, texts: list[str]) -> np.ndarray:
        with self._lock:
            vecs = self.model.encode(texts, batch_size=32, normalize_embeddings=True, convert_to_numpy=True)
        return np.asarray(vecs, dtype="float32")


class HashingEmbedder:
    """Prefix-stemmed hashed bag-of-words. Lets the whole pipeline run without downloading a model."""
    dim = 2048
    signature = "hashing:v1"

    def __init__(self):
        from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, HashingVectorizer

        stop = ENGLISH_STOP_WORDS

        def analyze(text: str) -> list[str]:
            return [t[:5] for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 1 and t not in stop]

        self.vec = HashingVectorizer(analyzer=analyze, n_features=self.dim, alternate_sign=False, norm="l2")

    def encode(self, texts: list[str]) -> np.ndarray:
        return self.vec.transform(texts).toarray().astype("float32")


@lru_cache
def get_embedder():
    s = get_settings()
    if s.embedding_backend == "hashing":
        return HashingEmbedder()
    return SentenceTransformerEmbedder(s.embedding_model)
