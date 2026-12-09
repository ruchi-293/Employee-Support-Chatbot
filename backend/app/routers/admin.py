import re
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import get_settings
from ..constants import DEPARTMENTS
from ..database import get_db
from ..models import (Document, Escalation, Feedback, Message, UnansweredQuestion, User, Conversation, utcnow)
from ..schemas import StatusUpdate, iso
from ..security import require_admin
from ..services import knowledge_base as kb
from ..services.document_processor import DocumentError
from ..services.vector_store import get_store

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _doc_out(d: Document, uploader: str | None = None) -> dict:
    return {"id": d.id, "name": d.original_name, "type": d.file_type, "size_bytes": d.size_bytes, "status": d.status,
            "chunk_count": d.chunk_count, "uploaded_by": uploader, "uploaded_at": iso(d.uploaded_at)}


def _ingest_upload(db: Session, admin: User, file: UploadFile) -> Document:
    try:
        stored = kb.store_file(file.file, file.filename, get_settings().max_upload_mb * 1024 * 1024)
    except kb.FileTooLarge as exc:
        raise HTTPException(413, str(exc))
    except DocumentError as exc:
        raise HTTPException(400, str(exc))
    if db.query(Document).filter(Document.sha256 == stored.sha256).first():
        stored.path.unlink(missing_ok=True)
        raise HTTPException(409, "This exact file has already been uploaded")
    return stored


@router.post("/documents/upload", status_code=status.HTTP_201_CREATED)
def upload_document(file: UploadFile = File(...), admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    stored = _ingest_upload(db, admin, file)
    try:
        doc = kb.create_document(db, admin, stored)
    except DocumentError as exc:
        raise HTTPException(422, str(exc))
    return _doc_out(doc, admin.name)


@router.put("/documents/{doc_id}")
def replace_document(doc_id: int, file: UploadFile = File(...), admin: User = Depends(require_admin),
                     db: Session = Depends(get_db)):
    """Replace a document: the new file is indexed, then the old file/chunks/vectors are removed."""
    old = db.get(Document, doc_id)
    if old is None:
        raise HTTPException(404, "Document not found")
    stored = _ingest_upload(db, admin, file)
    try:
        doc = kb.replace_document(db, old, admin, stored)
    except DocumentError as exc:
        raise HTTPException(422, str(exc))
    return _doc_out(doc, admin.name)


@router.get("/documents")
def list_documents(db: Session = Depends(get_db)):
    rows = db.query(Document, User.name).outerjoin(User, User.id == Document.uploaded_by).order_by(Document.id.desc()).all()
    return {"documents": [_doc_out(d, name) for d, name in rows], "vectors_indexed": get_store().count}


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    kb.delete_document(db, doc)


def _norm(q: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", q.lower())).strip()


@router.get("/analytics")
def analytics(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=days)
    user_msgs = db.query(Message).filter(Message.role == "user", Message.created_at >= since)
    asked = dict(db.query(Message.department, func.count()).filter(Message.role == "user", Message.created_at >= since)
                 .group_by(Message.department).all())
    unanswered = dict(db.query(UnansweredQuestion.department, func.count())
                      .filter(UnansweredQuestion.created_at >= since).group_by(UnansweredQuestion.department).all())
    fb: dict[tuple, int] = {(d, r): n for d, r, n in db.query(Feedback.department, Feedback.rating, func.count())
                            .filter(Feedback.created_at >= since).group_by(Feedback.department, Feedback.rating).all()}
    by_dept = [{"department": d, "questions": asked.get(d, 0), "unanswered": unanswered.get(d, 0),
                "helpful": fb.get((d, 1), 0), "not_helpful": fb.get((d, -1), 0)} for d in DEPARTMENTS]
    outcomes = dict(db.query(Message.answer_type, func.count()).filter(
        Message.role == "assistant", Message.created_at >= since).group_by(Message.answer_type).all())

    freq, first_dept, sample = Counter(), {}, {}
    for text, dept in db.query(Message.content, Message.department).filter(
            Message.role == "user", Message.created_at >= since).order_by(Message.id.desc()).limit(5000):
        key = _norm(text)
        freq[key] += 1
        first_dept.setdefault(key, dept)
        sample.setdefault(key, text)
    daily = db.query(func.date(Message.created_at), func.count()).filter(
        Message.role == "user", Message.created_at >= since).group_by(func.date(Message.created_at)).order_by(
        func.date(Message.created_at)).all()
    return {
        "window_days": days,
        "totals": {
            "employees": db.query(func.count(User.id)).filter(User.role == "employee").scalar(),
            "conversations": db.query(func.count(Conversation.id)).filter(Conversation.created_at >= since).scalar(),
            "questions": user_msgs.count(), "documents": db.query(func.count(Document.id)).scalar(),
            "answered": outcomes.get("answered", 0) + outcomes.get("low_confidence", 0),
            "unanswered": sum(outcomes.get(k, 0) for k in ("not_found", "out_of_scope")),
            "low_confidence": outcomes.get("low_confidence", 0),
            "helpful": sum(n for (d, r), n in fb.items() if r == 1),
            "not_helpful": sum(n for (d, r), n in fb.items() if r == -1),
            "open_escalations": db.query(func.count(Escalation.id)).filter(Escalation.status != "resolved").scalar(),
        },
        "by_department": by_dept,
        "top_questions": [{"question": sample[k], "count": n, "department": first_dept[k]} for k, n in freq.most_common(10)],
        "daily_questions": [{"date": str(d), "questions": n} for d, n in daily],
    }


@router.get("/unanswered-questions")
def unanswered_questions(status_filter: str | None = Query(None, alias="status", pattern="^(open|resolved)$"),
                         reason: str | None = None, department: str | None = None,
                         limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = db.query(UnansweredQuestion)
    if status_filter:
        q = q.filter(UnansweredQuestion.status == status_filter)
    if reason:
        q = q.filter(UnansweredQuestion.reason == reason)
    if department:
        q = q.filter(UnansweredQuestion.department == department)
    rows = q.order_by(UnansweredQuestion.id.desc()).offset(offset).limit(limit).all()
    return [{"id": u.id, "question": u.question, "department": u.department, "reason": u.reason, "status": u.status,
             "confidence": u.confidence, "employee_id": u.user_id, "created_at": iso(u.created_at)} for u in rows]


@router.patch("/unanswered-questions/{item_id}")
def update_unanswered(item_id: int, body: StatusUpdate, db: Session = Depends(get_db)):
    if body.status not in ("open", "resolved"):
        raise HTTPException(422, "status must be 'open' or 'resolved'")
    item = db.get(UnansweredQuestion, item_id)
    if item is None:
        raise HTTPException(404, "Not found")
    item.status = body.status
    db.commit()
    return {"id": item.id, "status": item.status}


@router.get("/feedback")
def list_feedback(rating: int | None = Query(None, ge=-1, le=1), limit: int = Query(50, ge=1, le=200),
                  offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = db.query(Feedback)
    if rating in (1, -1):
        q = q.filter(Feedback.rating == rating)
    rows = q.order_by(Feedback.id.desc()).offset(offset).limit(limit).all()
    return [{"id": f.id, "rating": f.rating, "comment": f.comment, "question": f.question, "answer": f.answer,
             "department": f.department, "employee_id": f.user_id, "created_at": iso(f.created_at)} for f in rows]


@router.get("/escalations")
def list_escalations(status_filter: str | None = Query(None, alias="status", pattern="^(open|in_progress|resolved)$"),
                     db: Session = Depends(get_db)):
    q = db.query(Escalation, User.name, User.email).join(User, User.id == Escalation.user_id)
    if status_filter:
        q = q.filter(Escalation.status == status_filter)
    return [{"id": e.id, "department": e.department, "subject": e.subject, "description": e.description,
             "status": e.status, "admin_note": e.admin_note, "employee": name, "employee_email": email,
             "conversation_id": e.conversation_id, "created_at": iso(e.created_at)}
            for e, name, email in q.order_by(Escalation.id.desc()).limit(100).all()]


@router.patch("/escalations/{item_id}")
def update_escalation(item_id: int, body: StatusUpdate, db: Session = Depends(get_db)):
    if body.status not in ("open", "in_progress", "resolved"):
        raise HTTPException(422, "status must be open, in_progress or resolved")
    esc = db.get(Escalation, item_id)
    if esc is None:
        raise HTTPException(404, "Not found")
    esc.status = body.status
    if body.admin_note is not None:
        esc.admin_note = body.admin_note
    db.commit()
    return {"id": esc.id, "status": esc.status}
