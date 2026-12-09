"""Keeps files, MySQL rows (documents + chunks) and the FAISS index in sync."""
import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Chunk, Document, User
from .document_processor import (ALLOWED_EXTENSIONS, DocumentError, chunk_segments, extract_segments,
                                 validate_signature)
from .embeddings import get_embedder
from .vector_store import get_store, wipe_store


class FileTooLarge(DocumentError):
    pass


@dataclass
class StoredFile:
    path: Path
    stored_name: str
    original_name: str
    ext: str
    size: int
    sha256: str


def store_file(fileobj: BinaryIO, filename: str | None, max_bytes: int) -> StoredFile:
    original = Path(filename or "").name[:255]
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentError(f"Unsupported file type '{ext or 'unknown'}'. Allowed: PDF, DOCX, TXT, CSV")
    settings = get_settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    stored_name = uuid.uuid4().hex + ext
    path = settings.storage_dir / stored_name  # server-generated name: no path traversal possible
    digest, size, too_large = hashlib.sha256(), 0, False
    with open(path, "wb") as out:
        while chunk := fileobj.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                too_large = True
                break
            digest.update(chunk)
            out.write(chunk)
    try:
        if too_large:
            raise FileTooLarge(f"File exceeds the {max_bytes // (1024 * 1024)} MB limit")
        if size == 0:
            raise DocumentError("File is empty")
        validate_signature(path, ext)
    except DocumentError:
        path.unlink(missing_ok=True)
        raise
    return StoredFile(path, stored_name, original, ext, size, digest.hexdigest())


def create_document(db: Session, uploader: User, stored: StoredFile) -> Document:
    """Extract -> clean -> chunk -> embed -> index. Rolls everything back (incl. the file) on failure."""
    settings, store, embedder = get_settings(), get_store(), get_embedder()
    doc = Document(original_name=stored.original_name, stored_name=stored.stored_name, file_type=stored.ext.lstrip("."),
                   size_bytes=stored.size, sha256=stored.sha256, status="processing", uploaded_by=uploader.id)
    db.add(doc)
    db.flush()
    ids: list[int] = []
    try:
        pieces = chunk_segments(extract_segments(stored.path), settings.chunk_size, settings.chunk_overlap)
        if not pieces:
            raise DocumentError("No readable text found (scanned PDFs need OCR before upload)")
        rows = [Chunk(document_id=doc.id, chunk_index=i, page=p.page, heading=p.heading, text=p.text)
                for i, p in enumerate(pieces)]
        db.add_all(rows)
        db.flush()  # assigns chunk ids
        ids = [r.id for r in rows]
        store.add(ids, embedder.encode([r.text for r in rows]))
        doc.status, doc.chunk_count = "ready", len(rows)
        db.commit()
    except Exception:
        db.rollback()
        store.remove(ids)
        stored.path.unlink(missing_ok=True)
        raise
    store.save()
    return doc


def delete_document(db: Session, doc: Document) -> None:
    ids = [cid for (cid,) in db.query(Chunk.id).filter(Chunk.document_id == doc.id)]
    path = get_settings().storage_dir / doc.stored_name
    db.query(Chunk).filter(Chunk.document_id == doc.id).delete(synchronize_session=False)
    db.delete(doc)
    db.commit()                       # DB first: a leftover vector is harmless, it is ignored at query time
    store = get_store()
    store.remove(ids)
    store.save()
    path.unlink(missing_ok=True)


def replace_document(db: Session, old: Document, uploader: User, stored: StoredFile) -> Document:
    """New version is indexed first, then the old one is removed, so the KB is never left without the policy."""
    new = create_document(db, uploader, stored)
    delete_document(db, old)
    return new


def rebuild_index(db: Session) -> int:
    """Re-embed every chunk from MySQL into a fresh FAISS index (after changing the embedding model)."""
    wipe_store()
    store, embedder, total = get_store(), get_embedder(), 0
    last_id = 0
    while True:
        batch = db.query(Chunk).filter(Chunk.id > last_id).order_by(Chunk.id).limit(256).all()
        if not batch:
            break
        store.add([c.id for c in batch], embedder.encode([c.text for c in batch]))
        last_id, total = batch[-1].id, total + len(batch)
    store.save()
    return total
