"""Re-embed all chunks from MySQL into a fresh FAISS index (after changing EMBEDDING_MODEL):
   python -m scripts.rebuild_index"""
from app.database import SessionLocal
from app.services.knowledge_base import rebuild_index

if __name__ == "__main__":
    with SessionLocal() as db:
        print(f"Re-indexed {rebuild_index(db)} chunks")
