# 🔥 RAGnite: Multilingual AI Document Assistant

RAGnite is a **Retrieval-Augmented Generation (RAG)** chatbot. You upload college or company documents (PDF, DOCX, TXT) and ask questions by **typing or speaking** in **English, Hindi, Bengali or Assamese**. RAGnite finds the right parts of your documents and answers **only from them**, showing the file and page number for every answer.

> B.Tech CSE Final Year Project, Assam down town University

## ✨ Features
- 📄 Upload multiple PDF / DOCX / TXT files (drag & drop)
- 🔎 Semantic search with multilingual **Sentence-Transformers** embeddings + **FAISS**
- ✅ Answers grounded in your documents, with **source citations (file + page)**
- 🚫 Says *"I couldn't find this"* instead of making things up
- 🌐 **4 languages**: English, हिन्दी, বাংলা, অসমীয়া (interface + answers)
- 🎙️ **Voice assistant**: ask by speaking, hear answers read aloud
- 🌀 **3D animated interface** (Three.js) that reacts while listening, thinking and speaking
- 💬 Follow-up questions (remembers the last few messages)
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
│   ├── rag.py           # RAG pipeline + multilingual prompts
│   └── main.py          # FastAPI routes
├── frontend/
│   ├── index.html
│   ├── style.css
│   ├── i18n.js          # interface text in 4 languages
│   ├── orb.js           # 3D animated orb
│   └── app.js           # chat, upload, voice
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
Open **http://127.0.0.1:8000** in Chrome (needed for voice input).

## 🔌 API
| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Server status |
| POST | `/api/upload` | Upload one or more files |
| GET | `/api/documents` | List documents |
| DELETE | `/api/documents/{id}` | Remove a document |
| POST | `/api/chat` | Ask: `{ "question": "...", "history": [], "language": "hi" }` |

Interactive API docs: **http://127.0.0.1:8000/docs**

## 🔭 Future Scope
- OCR for scanned PDFs
- Hybrid search (BM25 + vectors) and re-ranking
- Better Assamese support with an Indic-language LLM
- User login and per-user document spaces
- Streaming answers and evaluation with RAGAS metrics

## 👥 Team
- Sofiqul Islam: Team Lead, Backend
- _add teammates_
