"""FastAPI server: the REST API + serves the web page.

Run from the project folder:
    uvicorn backend.main:app --reload
Then open http://localhost:8000
"""
import json
import threading
import shutil
from typing import List
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, config, crawler, kb, rag, verify
from .llm import LLMError, active_provider, warm_up
from .vector_store import store

app = FastAPI(title="ADTU Pulse API (RAGnite engine)", version="2.1")

FRONTEND_DIR = config.ROOT_DIR / "frontend"


# Pages and files anyone may open without logging in (the login page itself)
PUBLIC_PATHS = {"/login", "/login.html", "/login.js", "/signup", "/signup.html", "/signup.js",
                "/style.css", "/api/login", "/api/signup", "/favicon.ico"}


@app.middleware("http")
async def require_login(request: Request, call_next):
    """Only logged-in ADTU students and faculty get past this point."""
    path = request.url.path
    if path in PUBLIC_PATHS:
        return await call_next(request)
    user = auth.read_token(request.cookies.get(auth.COOKIE_NAME))
    if not user:
        if path.startswith("/api/") or path in ("/docs", "/redoc", "/openapi.json"):
            return JSONResponse({"detail": "Please log in."}, status_code=401)
        return RedirectResponse("/login")
    request.state.user = user
    return await call_next(request)


def current_user(request: Request):
    return request.state.user


def staff_only(request: Request):
    user = request.state.user
    if user["role"] not in auth.STAFF_ROLES:
        raise HTTPException(403, "Only faculty can do this.")
    return user


class LoginRequest(BaseModel):
    user_id: str
    password: str


class PasswordRequest(BaseModel):
    old_password: str
    new_password: str


@app.post("/api/login")
def login(req: LoginRequest):
    try:
        user = auth.authenticate(req.user_id, req.password)
    except auth.LoginError as e:
        raise HTTPException(401, str(e))
    res = JSONResponse({"user": user})
    res.set_cookie(auth.COOKIE_NAME, auth.make_token(user["user_id"]), max_age=auth.SESSION_HOURS * 3600,
                   httponly=True, samesite="lax")
    return res


@app.post("/api/signup")
async def signup(role: str = Form(...), user_id: str = Form(...), name: str = Form(...),
                 email: str = Form(""), password: str = Form(...), id_card: UploadFile = File(...),
                 programme: str = Form("")):
    """New ADTU student or faculty: account waits until faculty/admin approve the ID card."""
    data = await id_card.read(auth.MAX_PROOF_MB * 1024 * 1024 + 1)
    try:
        return auth.signup(role, user_id, name, email, password, id_card.filename, data,
                           check=verify.check_id_card, programme=programme)
    except auth.LoginError as e:
        raise HTTPException(400, str(e))


class DecisionRequest(BaseModel):
    user_id: str
    approve: bool
    reason: str = ""


@app.get("/api/requests")
def requests_list(user=Depends(staff_only)):
    return {"requests": auth.pending_requests(user)}


@app.get("/api/requests/proof")
def request_proof(user_id: str, user=Depends(staff_only)):
    path = auth.proof_path(user, user_id)
    if not path:
        raise HTTPException(404, "ID card not found")
    return FileResponse(path, headers={"Cache-Control": "no-store"})


@app.post("/api/requests/decide")
def request_decide(req: DecisionRequest, user=Depends(staff_only)):
    try:
        return auth.decide(user, req.user_id, req.approve, req.reason)
    except auth.LoginError as e:
        raise HTTPException(400, str(e))


@app.post("/api/logout")
def logout():
    res = JSONResponse({"ok": True})
    res.delete_cookie(auth.COOKIE_NAME)
    return res


@app.get("/api/me")
def me(user=Depends(current_user)):
    return {"user": user}


class ProfileRequest(BaseModel):
    programme: str = ""
    semester: int = 0


@app.post("/api/profile")
def profile(req: ProfileRequest, user=Depends(current_user)):
    if user.get("guest"):
        raise HTTPException(400, "Guests can't save a profile.")
    try:
        return {"user": auth.update_profile(user["user_id"], req.programme, req.semester)}
    except auth.LoginError as e:
        raise HTTPException(400, str(e))


@app.post("/api/password")
def password(req: PasswordRequest, user=Depends(current_user)):
    try:
        auth.change_password(user["user_id"], req.old_password, req.new_password)
    except auth.LoginError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


class ChatRequest(BaseModel):
    question: str
    history: list = []
    language: str = "en"   # en, hi, bn, as


@app.on_event("startup")
def start_sync():
    # Index the knowledge_base folder and check the ADTU website in the background
    kb.start_background()
    warm_up()           # load the AI model now, so the first question is fast

    def _warm_embedder():
        try:
            from .embeddings import embed
            embed(["warm up"])
            print("[RAGnite] embedding model ready")
        except Exception as e:
            print(f"[RAGnite] embedding warm-up skipped: {e}")
    threading.Thread(target=_warm_embedder, daemon=True).start()


@app.get("/api/health")
def health():
    return {"status": "ok", "llm_provider": active_provider(),
            "documents": len(store.list_documents()), "chunks": len(store.metadata)}


@app.post("/api/upload")
async def upload(files: List[UploadFile] = File(...), user=Depends(staff_only)):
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


@app.get("/api/documents/{doc_id}/file")
def document_file(doc_id: str):
    """Open the original PDF inside RAGnite (works for every library file and faculty upload)."""
    meta = next((m for m in store.metadata if m["doc_id"] == doc_id), None)
    if not meta:
        raise HTTPException(404, "Document not found")
    candidates = []
    if meta.get("path"):
        candidates.append(Path(meta["path"]))
    for rel, info in crawler.load_json(config.KB_REGISTRY, {}).items():
        if info.get("doc_id") == doc_id:
            candidates.append(config.ROOT_DIR / rel)
    candidates += sorted(config.UPLOAD_DIR.glob("*_" + Path(meta["filename"]).name))
    allowed = (config.KB_DIR.resolve(), config.UPLOAD_DIR.resolve())
    for c in candidates:
        c = c.resolve()
        if c.is_file() and any(str(c).startswith(str(a)) for a in allowed):
            is_pdf = c.suffix.lower() == ".pdf"
            return FileResponse(c, media_type="application/pdf" if is_pdf else None, filename=c.name,
                                content_disposition_type="inline" if is_pdf else "attachment")
    raise HTTPException(404, "The original file is no longer on the server.")


@app.get("/api/sync")
def sync_status():
    return kb.summary()


@app.post("/api/sync")
def sync_now(user=Depends(staff_only)):
    """Check the ADTU website and the knowledge_base folder right now."""
    result = kb.sync_web()
    return {"result": result, "status": kb.summary()}


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str, user=Depends(staff_only)):
    doc = next((d for d in store.list_documents() if d["doc_id"] == doc_id), None)
    if doc and doc.get("source") == "adtu":
        raise HTTPException(403, "ADTU library documents are managed by the knowledge_base folder.")
    removed = store.delete_document(doc_id)
    if not removed:
        raise HTTPException(404, "Document not found")
    return {"deleted": doc_id, "chunks_removed": removed}


@app.post("/api/chat")
def chat(req: ChatRequest, user=Depends(current_user)):
    if not req.question.strip():
        raise HTTPException(400, "Question is empty")
    try:
        return rag.answer(req.question, req.history, req.language, profile=user)
    except LLMError as e:
        raise HTTPException(502, str(e))


@app.post("/api/chat/stream")
def chat_stream(req: ChatRequest, user=Depends(current_user)):
    """Same as /api/chat, but the answer arrives word by word (one JSON object per line)."""
    if not req.question.strip():
        raise HTTPException(400, "Question is empty")

    def events():
        try:
            for ev in rag.answer_stream(req.question, req.history, req.language, profile=user):
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        except LLMError as e:
            yield json.dumps({"error": str(e)}) + "\n"
        except Exception as e:  # never leave the browser waiting
            yield json.dumps({"error": f"Something went wrong: {e}"}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ----- serve the frontend (must be after the API routes) -----
@app.get("/login")
def login_page():
    return FileResponse(FRONTEND_DIR / "login.html")


@app.get("/signup")
def signup_page():
    return FileResponse(FRONTEND_DIR / "signup.html")


@app.get("/")
def home():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/", StaticFiles(directory=FRONTEND_DIR), name="frontend")
