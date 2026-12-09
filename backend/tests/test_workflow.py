"""End-to-end test: admin upload -> chunk/embed/index -> employee chat -> sources -> feedback -> delete sync.
Runs fully offline: SQLite, hashing embedder (lexical, not semantic) and the extractive answerer.
Switch EMBEDDING_BACKEND / LLM_PROVIDER / DATABASE_URL to exercise the production stack."""
import os
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{TMP}/test.db")
os.environ.setdefault("JWT_SECRET", "x" * 48)
os.environ.setdefault("ADMIN_EMAIL", "admin@acmecorp.com")
os.environ.setdefault("ADMIN_PASSWORD", "Admin#Pass12345")
os.environ.setdefault("EMBEDDING_BACKEND", "hashing")
os.environ.setdefault("LLM_PROVIDER", "extractive")
os.environ.setdefault("STORAGE_DIR", f"{TMP}/uploads")
os.environ.setdefault("VECTOR_DIR", f"{TMP}/vector")
os.environ.setdefault("MODEL_DIR", f"{TMP}/models")
os.environ.setdefault("MIN_RELEVANCE", "0.15")
os.environ.setdefault("LOW_CONFIDENCE", "0.2")

import pytest
from fastapi.testclient import TestClient

from app.config import BASE_DIR
from app.main import app
from app.services.vector_store import get_store

SAMPLES = BASE_DIR / "data" / "sample_documents"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _register(client, name, email):
    assert client.post("/auth/register", json={"name": name, "email": email, "password": "Passw0rd!2026"}).status_code == 201
    return _login(client, email, "Passw0rd!2026")


@pytest.fixture(scope="module")
def admin(client):
    return _login(client, "admin@acmecorp.com", "Admin#Pass12345")


@pytest.fixture(scope="module")
def make_extra_files():
    import docx
    import pymupdf

    d = docx.Document()
    d.add_heading("Remote Work Equipment", level=1)
    d.add_paragraph("Remote employees may claim a one-time monitor allowance of USD 200 for their home office.")
    t = d.add_table(rows=2, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Item", "Limit"
    t.rows[1].cells[0].text, t.rows[1].cells[1].text = "Ergonomic chair", "USD 150"
    docx_path = Path(TMP) / "Remote_Work_Equipment.docx"
    d.save(docx_path)

    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Gym membership benefit: employees receive a 50 percent subsidy on fitness club fees.")
    pdf_path = Path(TMP) / "Wellness_Benefits.pdf"
    pdf.save(pdf_path)
    return [docx_path, pdf_path]


def _upload(client, admin, path):
    with open(path, "rb") as f:
        return client.post("/admin/documents/upload", headers=admin, files={"file": (Path(path).name, f)})


def _ask(client, headers, text, cid=None):
    r = client.post("/chat", headers=headers, json={"message": text, "conversation_id": cid})
    assert r.status_code == 200, r.text
    return r.json()


def test_auth_and_authorization(client, admin):
    assert client.get("/admin/documents").status_code == 401
    emp = _register(client, "Asha Rao", "asha@acmecorp.com")
    assert client.get("/admin/documents", headers=emp).status_code == 403
    assert client.post("/auth/register", json={"name": "Dup", "email": "asha@acmecorp.com", "password": "Passw0rd!2026"}).status_code == 409
    assert client.post("/auth/register", json={"name": "Weak", "email": "w@acmecorp.com", "password": "short"}).status_code == 422
    assert client.post("/auth/login", json={"email": "asha@acmecorp.com", "password": "wrong-pass1"}).status_code == 401
    r = client.post("/auth/register", json={"name": "Sneaky", "email": "s@acmecorp.com", "password": "Passw0rd!2026", "role": "admin"})
    assert r.json()["role"] == "employee"  # role cannot be injected at registration


def test_upload_all_formats_and_kb_sync(client, admin, make_extra_files):
    for path in sorted(SAMPLES.iterdir()) + make_extra_files:
        r = _upload(client, admin, path)
        assert r.status_code == 201, (path.name, r.text)
        assert r.json()["chunk_count"] >= 1
    assert _upload(client, admin, SAMPLES / "IT_Support_Guide.txt").status_code == 409  # duplicate
    listing = client.get("/admin/documents", headers=admin).json()
    assert len(listing["documents"]) == 9
    assert listing["vectors_indexed"] == sum(d["chunk_count"] for d in listing["documents"])
    bad = client.post("/admin/documents/upload", headers=admin, files={"file": ("x.exe", b"MZ...")})
    assert bad.status_code == 400
    fake_pdf = client.post("/admin/documents/upload", headers=admin, files={"file": ("fake.pdf", b"not a pdf")})
    assert fake_pdf.status_code == 400


@pytest.mark.parametrize("question", [
    "How many leaves do I have?",
    "What is my annual leave entitlement?",
    "How much paid time off can I take?",
])
def test_paraphrases_hit_leave_policy(client, question):
    emp = _login(client, "asha@acmecorp.com", "Passw0rd!2026")
    out = _ask(client, emp, question)
    assert out["answer_type"] in ("answered", "low_confidence"), out
    assert any("Leave_and_Attendance" in s["document"] for s in out["sources"]), out["sources"]
    assert out["department"] == "HR"


def test_docx_pdf_csv_content_is_searchable(client):
    emp = _login(client, "asha@acmecorp.com", "Passw0rd!2026")
    assert any("Remote_Work" in s["document"] for s in _ask(client, emp, "What is the monitor allowance for remote work?")["sources"])
    assert any("Wellness" in s["document"] for s in _ask(client, emp, "Is there a gym membership subsidy?")["sources"])
    assert any("Holidays" in s["document"] for s in _ask(client, emp, "Is Diwali a public holiday?")["sources"])


def test_department_classification(client):
    emp = _login(client, "asha@acmecorp.com", "Passw0rd!2026")
    assert _ask(client, emp, "I forgot my laptop password")["department"] == "IT Support"
    assert _ask(client, emp, "Which documents are needed for travel reimbursement?")["department"] == "Finance and Payroll"
    assert _ask(client, emp, "What should I bring on my first day?")["department"] == "Employee Onboarding"


def test_guardrails(client):
    emp = _login(client, "asha@acmecorp.com", "Passw0rd!2026")
    personal = _ask(client, emp, "What is my remaining leave balance?")
    assert personal["answer_type"] == "personal_data" and personal["sources"] == []
    assert "HR" in personal["answer"] and personal["escalation_suggested"]
    assert _ask(client, emp, "What is Rahul's salary?")["answer_type"] == "confidential"
    assert _ask(client, emp, "How do I check my leave balance?")["answer_type"] != "personal_data"
    assert _ask(client, emp, "When is my salary credited each month?")["answer_type"] != "personal_data"
    assert _ask(client, emp, "hello")["answer_type"] == "smalltalk"
    unk = _ask(client, emp, "What is the best pizza topping on Mars?")
    assert unk["answer_type"] in ("out_of_scope", "not_found") and unk["sources"] == []


def test_followup_context_and_history_isolation(client):
    asha = _login(client, "asha@acmecorp.com", "Passw0rd!2026")
    first = _ask(client, asha, "How many sick leaves are allowed?")
    cid = first["conversation_id"]
    second = _ask(client, asha, "Do I need a medical certificate for that?", cid)
    assert second["conversation_id"] == cid
    assert any("Leave_and_Attendance" in s["document"] for s in second["sources"])
    msgs = client.get(f"/chat/history/{cid}", headers=asha).json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert any(c["id"] == cid for c in client.get("/chat/history", headers=asha).json())

    ben = _register(client, "Ben Cole", "ben@acmecorp.com")
    assert client.get(f"/chat/history/{cid}", headers=ben).status_code == 404
    assert client.post("/chat", headers=ben, json={"message": "hi again", "conversation_id": cid}).status_code == 404
    assert all(c["id"] != cid for c in client.get("/chat/history", headers=ben).json())
    assert client.post("/chat/feedback", headers=ben, json={"message_id": first["message_id"], "rating": 1}).status_code == 404


def test_feedback_unanswered_analytics_escalation(client, admin):
    asha = _login(client, "asha@acmecorp.com", "Passw0rd!2026")
    out = _ask(client, asha, "How many days of paternity leave are there?")
    assert client.post("/chat/feedback", headers=asha, json={"message_id": out["message_id"], "rating": -1, "comment": "unclear"}).status_code == 201
    fb = client.get("/admin/feedback?rating=-1", headers=admin).json()
    assert any(f["comment"] == "unclear" for f in fb)
    un = client.get("/admin/unanswered-questions", headers=admin).json()
    assert {"negative_feedback", "out_of_scope", "not_found"} & {u["reason"] for u in un}
    item = un[0]
    assert client.patch(f"/admin/unanswered-questions/{item['id']}", headers=admin, json={"status": "resolved"}).status_code == 200

    a = client.get("/admin/analytics", headers=admin).json()
    assert a["totals"]["questions"] > 5 and a["totals"]["documents"] == 9
    assert {d["department"] for d in a["by_department"]} >= {"HR", "IT Support"}
    assert a["top_questions"]

    assert client.post("/support/escalate", headers=asha, json={"department": "HR", "subject": "Leave query", "description": "I need help with a special leave case."}).status_code == 201
    assert client.post("/support/escalate", headers=asha, json={"department": "Nope", "subject": "x y z", "description": "invalid dept here"}).status_code == 422
    assert len(client.get("/support/escalations", headers=asha).json()) == 1
    esc = client.get("/admin/escalations", headers=admin).json()
    assert esc and client.patch(f"/admin/escalations/{esc[0]['id']}", headers=admin, json={"status": "resolved", "admin_note": "done"}).status_code == 200
    assert len(client.get("/support/departments", headers=asha).json()) == 6


def test_delete_and_replace_keep_vector_index_in_sync(client, admin):
    asha = _login(client, "asha@acmecorp.com", "Passw0rd!2026")
    docs = client.get("/admin/documents", headers=admin).json()["documents"]
    leave = next(d for d in docs if "Leave_and_Attendance" in d["name"])
    before = get_store().count
    assert client.delete(f"/admin/documents/{leave['id']}", headers=admin).status_code == 204
    assert get_store().count == before - leave["chunk_count"]
    out = _ask(client, asha, "What is my annual leave entitlement?")
    assert all("Leave_and_Attendance" not in s["document"] for s in out["sources"])
    assert client.delete(f"/admin/documents/{leave['id']}", headers=admin).status_code == 404

    # replace: new version is indexed, old one removed
    it = next(d for d in client.get("/admin/documents", headers=admin).json()["documents"] if d["name"] == "IT_Support_Guide.txt")
    new_file = Path(TMP) / "IT_Support_Guide_v2.txt"
    new_file.write_text("## Laptop refresh\nLaptops are refreshed every 4 years. Request a refresh through the IT Service Portal.")
    with open(new_file, "rb") as f:
        r = client.put(f"/admin/documents/{it['id']}", headers=admin, files={"file": (new_file.name, f)})
    assert r.status_code == 200, r.text
    after = client.get("/admin/documents", headers=admin).json()
    assert all(d["id"] != it["id"] for d in after["documents"])
    assert after["vectors_indexed"] == sum(d["chunk_count"] for d in after["documents"])
    out = _ask(client, asha, "How often are laptops refreshed?")
    assert any("IT_Support_Guide_v2" in s["document"] for s in out["sources"])
