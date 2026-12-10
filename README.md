# ADTU Pulse — powered by RAGnite

**ADTU Pulse** is Assam down town University's live notice assistant. It runs on **RAGnite**, our retrieval-augmented generation (RAG) engine.

RAGnite is a **Retrieval-Augmented Generation (RAG)** chatbot. You upload college or company documents (PDF, DOCX, TXT) and ask questions by **typing or speaking** in **English, Hindi, Bengali or Assamese**. RAGnite finds the right parts of your documents and answers **only from them**, showing the file and page number for every answer.

> B.Tech CSE Final Year Project, Assam down town University

## ✨ Features
- 🏛️ **ADTU Library, always up to date**: ADTU notices, academic calendars and rules are preloaded, and RAGnite checks adtu.in every 6 hours for new PDFs and indexes them by itself
- 📂 **Drop-in knowledge base**: put any ADTU PDF (e.g. an exam timetable from the student portal) into `knowledge_base/` and it is searchable within a minute; delete it and it disappears from answers
- 📅 **Date-aware answers**: knows today's date, tells you if an exam is upcoming or past, and trusts the newest notice when two disagree
- 📄 Upload multiple PDF / DOCX / TXT files (drag & drop)
- 🔎 Semantic search with multilingual **Sentence-Transformers** embeddings + **FAISS**
- ✅ Answers grounded in your documents, with **source citations (file + page)**
- 🚫 Says *"I couldn't find this"* instead of making things up
- 🌐 **4 languages**: English, हिन्दी, বাংলা, অসমীয়া (interface + answers)
- 🎙️ **Voice assistant**: ask by speaking, hear answers read aloud
- 🌀 **3D animated interface** (Three.js) that reacts while listening, thinking and speaking
- 💬 Follow-up questions (remembers the last few messages)
- 🔐 **ADTU-only login**: students and faculty sign in with their roll number / employee ID; passwords are stored as salted PBKDF2 hashes, sessions use a signed HttpOnly cookie, and 5 wrong attempts lock the ID for 5 minutes
- 🪪 **Sign-up with ADTU ID card**: new students and faculty request access with their roll number / employee ID and a photo of their ADTU ID card; the roll-number format is checked, the card is read with OCR (university name, ID number, name), and faculty approve students while an admin approves faculty
- ⚡ **Fast answers**: replies stream word by word; the model is loaded at start-up; with Groq the full answer takes about 1–2 s, and if Groq can't be reached it falls back to the local Ollama model automatically
- 🎓 **Programme & semester aware**: every exam date or rule is given with its faculty, programme and semester; "5th sem" also matches "Semester V"; a student's semester is worked out from the batch in their roll number, and "my exam" answers for their own course first
- 👩‍🏫 **Roles**: students ask questions; faculty can also upload documents and run *Sync now*
- 🔒 Runs **fully offline** with a local LLM (Ollama + Llama 3.1)

## 🏗️ Architecture

```
            ─────────── INGESTION ───────────
 Upload →  Extract text  →  Chunk (800 chars,  →  Embed (multilingual  →  FAISS index
 (PDF/DOCX)  (per page)        150 overlap)          MiniLM, 384-dim)        + metadata

            ─────── QUESTION ANSWERING ───────
 Question (text/voice) → Embed → FAISS top-5 search → Prompt with excerpts
        → Llama 3.1 (Ollama) → Answer in chosen language + sources → Text-to-speech
```

| Layer | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript, Three.js, Web Speech API |
| Backend API | Python, FastAPI |
| Embeddings | paraphrase-multilingual-MiniLM-L12-v2 |
| Vector store | FAISS (IndexFlatIP, cosine similarity) |
| LLM | Llama 3.1 via Ollama (local) or Groq API (cloud) |
| Parsing | pypdf, python-docx |

## 📁 Project Structure
```
RAGnite/
├── backend/
│   ├── config.py        # settings from .env
│   ├── loaders.py       # read PDF / DOCX / TXT
│   ├── chunker.py       # split text into overlapping chunks
│   ├── embeddings.py    # text → vectors
│   ├── vector_store.py  # FAISS index (save / search / delete)
│   ├── llm.py           # Ollama or Groq
│   ├── rag.py           # RAG pipeline + multilingual, date-aware prompts
│   ├── crawler.py       # downloads new PDFs from adtu.in
│   ├── kb.py            # keeps the index in sync with knowledge_base/
│   ├── auth.py          # login, password hashing, session cookies
│   ├── users.py         # create / import / reset accounts from the terminal
│   ├── verify.py        # reads the uploaded ID card with OCR
│   ├── academics.py     # programme/semester matching and automatic semester
│   ├── llm.py           # Groq / Ollama, streaming, warm-up, automatic fallback
│   └── main.py          # FastAPI routes
├── frontend/
│   ├── index.html
│   ├── login.html       # sign-in page
│   ├── login.js
│   ├── signup.html      # request access with an ADTU ID card
│   ├── signup.js
│   ├── style.css
│   ├── i18n.js          # interface text in 4 languages
│   ├── orb.js           # 3D animated orb
│   └── app.js           # chat, upload, voice
├── knowledge_base/      # ADTU PDFs (auto-indexed; sub-folders = categories)
├── sources.json         # ADTU pages checked for new PDFs
├── sample_docs/
├── requirements.txt
└── .env.example
```

## 🚀 Run Locally
Requirements: Python 3.9+, [Ollama](https://ollama.com) with `ollama pull llama3.1`

```bash
git clone https://github.com/Sofique7/RAGnite.git
cd RAGnite
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn backend.main:app --reload
```
Create your first account, then open **http://127.0.0.1:8000** in Chrome (needed for voice input):
```bash
python -m backend.users add "ADTU/0/2023-27/BCSI/038" --name "Your Name" --role admin
```

### 🔐 Managing accounts
Accounts are kept in `data/users.json` (never pushed to GitHub).
```bash
python -m backend.users add "FAC001" --name "Dr. Deepjyoti Roy" --role faculty
python -m backend.users import students.csv      # columns: user_id,name,role,password
python -m backend.users list
python -m backend.users reset "ADTU/0/2023-27/BCSI/046"   # prints a new temporary password
python -m backend.users disable "ADTU/0/2023-27/BCSI/046"
```
Blank passwords get a random temporary one, and the user must change it after their first sign-in.

### 🪪 Sign-up and approval
1. A new user opens **/signup**, picks Student or Faculty, enters their roll number / employee ID, name and password, and uploads a photo of their ADTU ID card.
2. RAGnite checks the roll-number format and the file, and reads the card with OCR to look for the university name, the ID number and the name.
3. The request waits as *pending*. Faculty see it under **🪪 Access requests** with the card photo and the OCR result, then approve or reject it. Only an admin can approve faculty.
4. Once approved, the user signs in normally.

ID card photos are stored in `data/id_proofs/` and are never pushed to GitHub. OCR is optional but recommended: `brew install tesseract` (Mac) or `sudo apt install tesseract-ocr` (Linux).

## 🔌 API
| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/login` | Sign in: `{ "user_id": "...", "password": "..." }` |
| POST | `/api/signup` | Request access (form data + `id_card` file) |
| GET | `/api/requests` | Pending sign-ups (faculty) |
| GET | `/api/requests/proof?user_id=` | ID card photo of a request (faculty) |
| POST | `/api/requests/decide` | Approve or reject: `{ "user_id": "...", "approve": true }` (faculty) |
| POST | `/api/logout` | Sign out |
| GET | `/api/me` | Who is signed in |
| POST | `/api/password` | Change your password |
| POST | `/api/chat/stream` | Same as /api/chat, streamed (one JSON object per line) |
| POST | `/api/profile` | Save programme and semester |
| GET | `/api/health` | Server status |
| POST | `/api/upload` | Upload one or more files (faculty) |
| GET | `/api/documents` | List documents |
| DELETE | `/api/documents/{id}` | Remove a document (faculty) |
| GET | `/api/sync` | Library status, last website check |
| POST | `/api/sync` | Check adtu.in and the knowledge base now (faculty) |
| POST | `/api/chat` | Ask: `{ "question": "...", "history": [], "language": "hi" }` |

Every endpoint except `/api/login` and `/api/signup` needs a signed-in session. Interactive API docs (after signing in): **http://127.0.0.1:8000/docs**

## 🔭 Future Scope
- OCR for scanned PDFs
- Hybrid search (BM25 + vectors) and re-ranking
- Better Assamese support with an Indic-language LLM
- Single sign-on with the ADTU student portal (my.adtu.in) instead of separate accounts
- Per-user document spaces
- Streaming answers and evaluation with RAGAS metrics

## 👥 Team
- Sofiqul Islam: Team Lead, Backend
- _add teammates_
