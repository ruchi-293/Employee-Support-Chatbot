"""Retrieval-Augmented Generation: embed query -> FAISS search -> relevance filter -> LLM -> sources."""
import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Chunk, Document
from . import llm
from .embeddings import get_embedder
from .vector_store import get_store

_FOLLOWUP = re.compile(r"\b(it|that|this|those|these|they|them|its|there|then|also)\b|^(and|what about|how about)\b", re.I)


@dataclass
class Hit:
    chunk_id: int
    document_id: int
    document: str
    page: int | None
    text: str
    score: float


@dataclass
class RagResult:
    found: bool
    answer: str = ""
    confidence: float = 0.0
    sources: list[dict] = field(default_factory=list)


def _search(db: Session, query: str, k: int) -> list[Hit]:
    raw = get_store().search(get_embedder().encode([query])[0], k + 5)  # extra to absorb any stale ids
    if not raw:
        return []
    scores = dict(raw)
    rows = (db.query(Chunk, Document.original_name).join(Document, Document.id == Chunk.document_id)
            .filter(Chunk.id.in_(scores)).all())
    hits = [Hit(c.id, c.document_id, name, c.page, c.text, scores[c.id]) for c, name in rows]
    return sorted(hits, key=lambda h: -h.score)[:k]


def retrieve(db: Session, question: str, history: list[dict]) -> list[Hit]:
    """Searches the question on its own and, for likely follow-ups, with the previous question prepended."""
    k = get_settings().top_k
    hits = {h.chunk_id: h for h in _search(db, question, k)}
    previous = [m["content"] for m in history if m["role"] == "user"]
    if previous and (len(question.split()) <= 6 or _FOLLOWUP.search(question)):
        for h in _search(db, f"{previous[-1]} {question}", k):
            if h.chunk_id not in hits or h.score > hits[h.chunk_id].score:
                hits[h.chunk_id] = h
    return sorted(hits.values(), key=lambda h: -h.score)[:k]


def _sources(answer: str, hits: list[Hit]) -> list[dict]:
    cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer) if 0 < int(n) <= len(hits)})
    refs = cited or list(range(1, min(3, len(hits)) + 1))
    return [{"ref": n, "document_id": hits[n - 1].document_id, "document": hits[n - 1].document,
             "page": hits[n - 1].page, "snippet": hits[n - 1].text[:280], "score": round(hits[n - 1].score, 3)}
            for n in refs]


def answer_question(db: Session, question: str, history: list[dict]) -> RagResult:
    s = get_settings()
    hits = retrieve(db, question, history)
    top = hits[0].score if hits else 0.0
    relevant = [h for h in hits if h.score >= s.min_relevance]
    if not relevant:
        return RagResult(found=False, confidence=top)
    text, _provider = llm.generate(question, relevant, history[-s.history_turns * 2:])
    if text.strip().startswith(llm.NOT_FOUND):
        return RagResult(found=False, confidence=top)
    return RagResult(found=True, answer=text, confidence=top, sources=_sources(text, relevant))
