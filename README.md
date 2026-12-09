# Employee Support Chatbot (RAG)

An AI assistant that answers employee questions about HR, IT, payroll, onboarding, training and general company
information **from your organisation's own documents**, and shows the source of every answer.

- **Backend:** FastAPI, SQLAlchemy, MySQL, FAISS, Sentence Transformers, scikit-learn
- **Frontend:** React (Vite), themed with the palette `#1D1F24` `#44786B` `#569588` `#A7E3D2`
- **LLM:** Anthropic API, any OpenAI-compatible server (OpenAI, Ollama, vLLM), or no LLM (extractive answers)

## How it works

```
Admin uploads PDF/DOCX/TXT/CSV
  -> extract text (PyMuPDF / python-docx / csv) -> clean -> chunk (900 chars, 150 overlap, section-aware)
  -> embed (Sentence Transformers) -> FAISS index   (chunk rows + document mapping live in MySQL)

Employee asks a question
  -> guardrails (greeting / personal-data / other-employee requests)
  -> classify department (TF-IDF + Logistic Regression)      <- analytics & routing only
  -> embed question (+ previous question for follow-ups) -> FAISS top-k -> relevance threshold
  -> LLM answers ONLY from the retrieved excerpts, citing [n]  -> answer + document/page sources
  -> not found / low confidence -> logged for admins, employee gets the right department + escalation
```

Personal questions ("What is my remaining leave balance?") are never answered from documents: the assistant explains
that an authorised HR-system integration is required and points to the right portal. Requests for another
employee's salary or records are refused.

## Project structure

```
backend/
  app/
    main.py  config.py  database.py  models.py  schemas.py  security.py   # app, settings, DB, JWT/bcrypt auth
    routers/   auth.py  chat.py  support.py  admin.py                     # REST endpoints
    services/
      document_processor.py   # extraction, cleaning, chunking
      embeddings.py           # Sentence Transformers (+ offline "hashing" fallback for tests)
      vector_store.py         # FAISS index; vector id == chunks.id
      knowledge_base.py       # keeps files, MySQL and FAISS in sync (upload / replace / delete / rebuild)
      classifier.py           # department classifier (trains from data/question_dataset.csv)
      llm.py  rag.py          # LLM providers; retrieval + answer + sources
      chat_service.py         # conversation flow, guardrails, unanswered logging
  data/question_dataset.csv   # 161 labelled sample questions
  data/sample_documents/      # 6 sample policies (TXT) + holidays (CSV)
  scripts/                    # train_classifier, ingest_samples, rebuild_index
  tests/test_workflow.py      # upload -> index -> chat -> sources -> feedback -> delete, end to end
frontend/src/                 # App, Auth, Chat, Support, Admin, theme.css, api.js
docker-compose.yml            # MySQL 8 for local development
```

## Setup

Requires Python 3.10+, Node 18+, MySQL 8 (or `docker compose up -d` from this folder).

**1. Database**

```bash
docker compose up -d        # or create it yourself:
# CREATE DATABASE employee_chatbot CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
# CREATE USER 'chatbot'@'%' IDENTIFIED BY 'chatbot_pw'; GRANT ALL ON employee_chatbot.* TO 'chatbot'@'%';
```

Tables are created automatically on first start.

**2. Backend**

```bash
cd backend
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                      # then edit: JWT_SECRET, ADMIN_PASSWORD, LLM_API_KEY, DATABASE_URL
python -m scripts.train_classifier                        # optional: also trains automatically on first start
python -m scripts.ingest_samples                          # optional: index the sample company documents
uvicorn app.main:app --reload --port 8000                 # API docs: http://localhost:8000/docs
```

The first start downloads the embedding model (about 90 MB). The admin account from `.env` is created automatically.
Employees register themselves; the register endpoint can only ever create the `employee` role.

**3. Frontend**

```bash
cd frontend
cp .env.example .env          # VITE_API_URL=http://localhost:8000
npm install && npm run dev    # http://localhost:5173
```

## Configuration (backend/.env)

| Variable | Purpose |
|---|---|
| `JWT_SECRET`, `ADMIN_PASSWORD` | Required. Secret must be 32+ characters. |
| `LLM_PROVIDER` | `anthropic`, `openai` (OpenAI-compatible, e.g. Ollama via `LLM_BASE_URL=http://localhost:11434/v1`) or `extractive`. |
| `LLM_API_KEY`, `LLM_MODEL` | Provider credentials and model name. Without a key the app falls back to extractive answers. |
| `EMBEDDING_MODEL` | Default `all-MiniLM-L6-v2`. After changing it run `python -m scripts.rebuild_index`. |
| `MIN_RELEVANCE` / `LOW_CONFIDENCE` | Cosine thresholds: below the first = "not found"; below the second = answered but flagged for review. Tune these on your own documents. |

## API

| Method | Path | Who |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | public |
| GET | `/auth/me` | signed in |
| POST | `/chat` | signed in |
| GET | `/chat/history`, `/chat/history/{id}` | own conversations only |
| POST | `/chat/feedback` | signed in |
| GET | `/support/departments`, `/support/escalations` | signed in |
| POST | `/support/escalate` | signed in |
| POST | `/admin/documents/upload` | admin |
| PUT | `/admin/documents/{id}` | admin (replace a document) |
| GET | `/admin/documents` | admin |
| DELETE | `/admin/documents/{id}` | admin |
| GET | `/admin/analytics` | admin |
| GET, PATCH | `/admin/unanswered-questions` | admin |
| GET | `/admin/feedback` | admin |
| GET, PATCH | `/admin/escalations` | admin |

## Tests

```bash
cd backend && pytest -q
```

The suite runs the whole workflow offline on SQLite (no model download, no API key): it uploads TXT, CSV, DOCX and PDF
files, checks the three leave-question phrasings retrieve the leave policy, personal-data and other-employee guardrails,
follow-ups, per-employee conversation isolation, feedback, analytics, escalation, and that FAISS stays in sync after
deleting and replacing documents. Point `DATABASE_URL` at MySQL to run it against MySQL.

## Notes for production

- **Run one uvicorn worker.** The FAISS index lives in process memory and on disk; several workers would not see each
  other's updates. For multiple workers use ChromaDB/pgvector, or put the vector store behind its own service.
- Serve behind HTTPS, set `CORS_ORIGINS` to your real frontend origin, and back up `backend/storage/`.
- The login throttle is in memory; use a shared store (e.g. Redis) when you scale out.
- Department contacts live in `backend/app/constants.py`. Replace the sample addresses with real ones.
- Scanned PDFs need OCR before upload. Text extraction rejects them with a clear message.
- Real personal answers (leave balance, payslip figures) need an authorised HR/payroll integration; none is included on purpose.

## Colour tokens (frontend/src/theme.css)

`--ink #1D1F24` canvas, `--forest #44786B` your messages and active navigation, `--teal #569588` borders and
accents, `--mint #A7E3D2` primary actions and the source rail under each answer.
