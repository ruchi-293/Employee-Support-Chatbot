"""Index the bundled sample company documents:  python -m scripts.ingest_samples"""
from pathlib import Path

from app.config import BASE_DIR, get_settings
from app.database import Base, SessionLocal, engine
from app.main import _seed_admin
from app.models import Document, User
from app.services import knowledge_base as kb

if __name__ == "__main__":
    Base.metadata.create_all(engine)
    _seed_admin()
    with SessionLocal() as db:
        admin = db.query(User).filter(User.email == get_settings().admin_email.lower()).one()
        for path in sorted((BASE_DIR / "data" / "sample_documents").iterdir()):
            with open(path, "rb") as f:
                stored = kb.store_file(f, path.name, get_settings().max_upload_mb * 1024 * 1024)
            if db.query(Document).filter(Document.sha256 == stored.sha256).first():
                stored.path.unlink(missing_ok=True)
                print(f"skip  {path.name} (already indexed)")
                continue
            doc = kb.create_document(db, admin, stored)
            print(f"added {path.name}: {doc.chunk_count} chunks")
