from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Conversation, Feedback, Message, UnansweredQuestion, User
from ..schemas import ChatIn, ChatOut, FeedbackIn, iso
from ..security import get_current_user
from ..services import chat_service

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatOut)
def chat(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return chat_service.handle_chat(db, user, body.message, body.conversation_id)


@router.get("/history")
def history(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0),
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The caller's own conversations, newest first."""
    rows = (db.query(Conversation).filter(Conversation.user_id == user.id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc()).offset(offset).limit(limit).all())
    return [{"id": c.id, "title": c.title, "updated_at": iso(c.updated_at)} for c in rows]


@router.get("/history/{conversation_id}")
def conversation(conversation_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = chat_service.get_conversation(db, user, conversation_id)
    ratings = dict(db.query(Feedback.message_id, Feedback.rating)
                   .filter(Feedback.user_id == user.id, Feedback.message_id.in_([m.id for m in conv.messages])).all())
    return {
        "id": conv.id, "title": conv.title,
        "messages": [{"id": m.id, "role": m.role, "content": m.content, "department": m.department,
                      "answer_type": m.answer_type, "sources": m.sources or [], "rating": ratings.get(m.id),
                      "created_at": iso(m.created_at)} for m in conv.messages],
    }


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def feedback(body: FeedbackIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    msg = (db.query(Message).join(Conversation, Conversation.id == Message.conversation_id)
           .filter(Message.id == body.message_id, Message.role == "assistant", Conversation.user_id == user.id).first())
    if msg is None:
        raise HTTPException(404, "Message not found")
    question = (db.query(Message).filter(Message.conversation_id == msg.conversation_id, Message.role == "user",
                                         Message.id < msg.id).order_by(Message.id.desc()).first())
    q_text = question.content if question else ""
    fb = db.query(Feedback).filter(Feedback.message_id == msg.id, Feedback.user_id == user.id).first()
    if fb:
        fb.rating, fb.comment = body.rating, body.comment
    else:
        db.add(Feedback(message_id=msg.id, user_id=user.id, rating=body.rating, comment=body.comment, question=q_text,
                        answer=msg.content, department=msg.department))
    if body.rating == -1 and msg.answer_type == "answered" and not db.query(UnansweredQuestion).filter(
            UnansweredQuestion.message_id == msg.id).first():
        db.add(UnansweredQuestion(message_id=msg.id, user_id=user.id, question=q_text, department=msg.department,
                                  confidence=msg.confidence, reason="negative_feedback"))
    db.commit()
    return {"message_id": msg.id, "rating": body.rating}
