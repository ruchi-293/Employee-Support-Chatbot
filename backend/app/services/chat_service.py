"""Chat orchestration: classify -> guardrails -> RAG -> persist -> flag unanswered."""
import re
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..config import get_settings
from ..constants import DEPARTMENT_INFO
from ..models import Conversation, Message, UnansweredQuestion, User, utcnow
from . import rag
from .classifier import classifier

GREETING = re.compile(r"^\s*(hi|hello|hey|hiya|good (morning|afternoon|evening)|thanks|thank you|thx|bye|goodbye)\b[\s\w]{0,12}[!.?]*\s*$", re.I)
HOW_TO = re.compile(r"^\s*(how (do|can|to|should)|where (do|can|should)|what (is|are) the (process|procedure|steps))", re.I)
PERSONAL = [re.compile(p, re.I) for p in (
    r"\b(my|i)\b.*\b(leaves?|pto|vacation|time off|sick leave)\b.*\b(balance|remaining|left|available|taken|used|accrued|pending)\b",
    r"\b(leave|pto|vacation|time off)\s+balance\b",
    r"\bhow (many|much)\b.*\b(leaves?|pto|days|time off)\b.*\b(left|remaining|taken|used|so far)\b",
    r"\b(what('s| is)|tell me|show me|check)\b.*\bmy\s+(\w+\s+)?(salary|ctc|compensation|bonus|net pay|take[- ]home|gross pay|pf balance|performance rating|appraisal rating|employee id|joining date)\b(?!\s+(slip|credit|date|structure|certificate|advance|deduction|revision|statement|process|policy|breakup))",
    r"\bhow much\b.*\b(do i earn|am i paid|did i get paid|will i get paid)\b",
)]
OTHERS = re.compile(
    r"\b(his|her|their|colleagues?|co-?workers?|manager'?s?|boss'?s?|someone else'?s?|another employee'?s?|ceo'?s?|\w+'s)\b"
    r".{0,40}\b(salary|ctc|compensation|bonus|pay ?slip|leave balance|performance (rating|review)|home address|phone number|medical|disciplinary)\b", re.I)
_OTHERS_SAFE = re.compile(r"\b(company'?s|organi[sz]ation'?s|team'?s|department'?s|hr'?s|it'?s|here'?s|there'?s|that'?s|what'?s|who'?s|let'?s)\b", re.I)


@dataclass
class Outcome:
    answer_type: str
    answer: str
    sources: list[dict] = field(default_factory=list)
    confidence: float | None = None
    escalate: bool = False
    show_contact: bool = False


def _contact_line(dept: str | None) -> str:
    info = DEPARTMENT_INFO.get(dept or "")
    return f"{info['email']} ({info['hours']}) or {info['portal']}" if info else "the relevant department"


def _decide(db: Session, text: str, history: list[dict], dept: str, dept_conf: float) -> Outcome:
    s = get_settings()
    if GREETING.match(text):
        return Outcome("smalltalk", "Hi! I can help with HR, IT, payroll and expenses, onboarding, training and general "
                                    "company questions. What would you like to know?")
    stripped = _OTHERS_SAFE.sub("", text)
    if OTHERS.search(stripped):
        return Outcome("confidential", "I can't share information about other employees; personal and confidential "
                       f"records are protected. If you have a legitimate need, please contact HR at {_contact_line('HR')}.",
                       escalate=True, show_contact=True)
    if not HOW_TO.match(text) and any(p.search(text) for p in PERSONAL):
        owner = dept if dept in ("HR", "Finance and Payroll") else "HR"
        return Outcome("personal_data", "I can't see your personal records such as leave balance, salary or payslips, and I "
                       "won't guess them. Showing them requires an authorised connection to the HR/payroll system, which "
                       f"this assistant doesn't have. You can check them yourself via {DEPARTMENT_INFO[owner]['portal']}, "
                       f"or contact {owner} at {_contact_line(owner)}.", escalate=True, show_contact=True)

    result = rag.answer_question(db, text, history)
    if result.found:
        flag = "low_confidence" if result.confidence < s.low_confidence else "answered"
        return Outcome(flag, result.answer, result.sources, result.confidence)
    # Irrelevant = nothing in the KB is even loosely related AND the department classifier is unsure too
    if result.confidence < s.min_relevance * 0.5 and dept_conf < s.classifier_min_confidence:
        return Outcome("out_of_scope", "That looks outside what I can help with. I'm here for HR, IT, payroll and "
                       "expenses, onboarding, training and general company questions. Is there something work-related "
                       "I can look up for you?", confidence=result.confidence)
    return Outcome("not_found", f"I couldn't find this in the company documents I have access to, so I won't guess. "
                   f"This looks like a **{dept}** question. Please contact {dept} at {_contact_line(dept)}, or raise an "
                   "escalation and the team will follow up with you.", confidence=result.confidence,
                   escalate=True, show_contact=True)


def get_conversation(db: Session, user: User, conversation_id: int) -> Conversation:
    conv = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first()
    if conv is None:  # same 404 whether it doesn't exist or belongs to someone else
        raise HTTPException(404, "Conversation not found")
    return conv


def handle_chat(db: Session, user: User, text: str, conversation_id: int | None) -> dict:
    s = get_settings()
    if conversation_id:
        conv = get_conversation(db, user, conversation_id)
    else:
        conv = Conversation(user_id=user.id, title=text[:60])
        db.add(conv)
        db.flush()
    prior = (db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.id.desc())
             .limit(s.history_turns * 2).all())[::-1]
    history = [{"role": m.role, "content": m.content} for m in prior]

    dept, dept_conf = classifier.predict(text)
    outcome = _decide(db, text, history, dept, dept_conf)
    classified = None if outcome.answer_type == "smalltalk" else dept

    db.add(Message(conversation_id=conv.id, role="user", content=text, department=classified,
                   department_confidence=round(dept_conf, 3)))
    reply = Message(conversation_id=conv.id, role="assistant", content=outcome.answer, department=classified,
                    department_confidence=round(dept_conf, 3), confidence=outcome.confidence,
                    answer_type=outcome.answer_type, sources=outcome.sources or None)
    db.add(reply)
    db.flush()
    if outcome.answer_type in ("not_found", "low_confidence", "out_of_scope"):
        db.add(UnansweredQuestion(message_id=reply.id, user_id=user.id, question=text, department=classified,
                                  confidence=outcome.confidence, reason=outcome.answer_type))
    conv.updated_at = utcnow()
    db.commit()
    return {
        "conversation_id": conv.id, "message_id": reply.id, "answer": outcome.answer, "answer_type": outcome.answer_type,
        "department": classified, "department_confidence": round(dept_conf, 3), "confidence": outcome.confidence,
        "sources": outcome.sources, "escalation_suggested": outcome.escalate,
        "department_contact": ({"department": classified, **DEPARTMENT_INFO[classified]}
                               if outcome.show_contact and classified else None),
    }
