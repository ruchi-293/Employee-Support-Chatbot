import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .constants import ROLE_ADMIN
from .database import Base, SessionLocal, engine
from .models import User
from .routers import admin, auth, chat, support
from .security import hash_password
from .services.classifier import classifier
from .services.llm import effective_provider

log = logging.getLogger("app")
settings = get_settings()


def _seed_admin() -> None:
    with SessionLocal() as db:
        email = settings.admin_email.lower()
        if not db.query(User).filter(User.email == email).first():
            db.add(User(name=settings.admin_name, email=email, role=ROLE_ADMIN,
                        password_hash=hash_password(settings.admin_password)))
            db.commit()
            log.info("Created admin account %s", email)


@asynccontextmanager
async def lifespan(_: FastAPI):
    for d in (settings.storage_dir, settings.vector_dir, settings.model_dir):
        d.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    _seed_admin()
    classifier.load_or_train()
    log.info("LLM provider in use: %s | embeddings: %s", effective_provider(), settings.embedding_backend)
    yield


app = FastAPI(title="Employee Support Chatbot API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])
for r in (auth.router, chat.router, support.router, admin.router):
    app.include_router(r)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok", "llm": effective_provider()}
