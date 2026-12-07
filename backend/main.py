"""FastAPI server: the REST API + serves the web page.

Run from the project folder:
    uvicorn backend.main:app --reload
Then open http://localhost:8000
"""
import shutil
from typing import List
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, rag
from .llm import LLMError
from .vector_store import store

app = FastAPI(title="RAGnite API", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

FRONTEND_DIR = config.ROOT_DIR / "frontend"


class ChatRequest(BaseModel):
    question: str
    history: list = []
    language: str = "en"   # en, hi, bn, as


@app.get("/api/health")
def health():
    return {"status": "ok", "llm_provider": config.LLM_PROVIDER,
            "documents": len(store.list_documents()), "chunks": len(store.metadata)}


@app.post("/api/upload")
async def upload(files: List[UploadFile] = File(...)):
    results, errors = [], []
    for f in files:
        ext = Path(f.filename).suffix.lower()
        if ext not in config.ALLOWED_EXTENSIONS:
            errors.append({"filename": f.filename, "error": f"{ext} files are not supported"})
            continue
        saved = config.UPLOAD_DIR / f"{uuid.uuid4().hex[:8]}_{Path(f.filename).name}"
        with saved.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        try:
            results.append(rag.ingest(saved, f.filename))
        except Exception as e:
            saved.unlink(missing_ok=True)
            errors.append({"filename": f.filename, "error": str(e)})
    return {"uploaded": results, "errors": errors}


@app.get("/api/documents")
def documents():
    return {"documents": store.list_documents()}


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str):
    removed = store.delete_document(doc_id)
    if not removed:
        raise HTTPException(404, "Document not found")
    return {"deleted": doc_id, "chunks_removed": removed}


@app.post("/api/chat")
def chat(req: ChatRequest):
    if not req.question.strip():
        raise HTTPException(400, "Question is empty")
    try:
        return rag.answer(req.question, req.history, req.language)
    except LLMError as e:
        raise HTTPException(502, str(e))


# ----- serve the frontend (must be after the API routes) -----
@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/", StaticFiles(directory=FRONTEND_DIR), name="frontend")
