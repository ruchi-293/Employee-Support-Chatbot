from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..constants import DEPARTMENT_INFO
from ..database import get_db
from ..models import Escalation, User
from ..schemas import EscalateIn, iso
from ..security import get_current_user
from ..services import chat_service

router = APIRouter(prefix="/support", tags=["support"])


@router.get("/departments")
def departments(_: User = Depends(get_current_user)):
    return [{"department": name, **info} for name, info in DEPARTMENT_INFO.items()]


@router.post("/escalate", status_code=status.HTTP_201_CREATED)
def escalate(body: EscalateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.conversation_id:
        chat_service.get_conversation(db, user, body.conversation_id)  # must be the caller's own conversation
    esc = Escalation(user_id=user.id, conversation_id=body.conversation_id, department=body.department,
                     subject=body.subject, description=body.description)
    db.add(esc)
    db.commit()
    return {"id": esc.id, "status": esc.status, "department": esc.department}


@router.get("/escalations")
def my_escalations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Escalation).filter(Escalation.user_id == user.id).order_by(Escalation.id.desc()).limit(50).all()
    return [{"id": e.id, "department": e.department, "subject": e.subject, "status": e.status,
             "admin_note": e.admin_note, "created_at": iso(e.created_at)} for e in rows]
