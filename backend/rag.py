"""The RAG pipeline (multilingual).
INGEST: file -> pages -> chunks -> vectors -> FAISS
ANSWER: question -> vector -> top-k chunks -> prompt -> LLM -> answer + sources
The user can ask and get answers in English, Hindi, Bengali or Assamese."""
import uuid
from datetime import datetime

from . import config
from .chunker import chunk_pages
from .embeddings import embed
from .llm import generate
from .loaders import load_file
from .vector_store import store

LANGUAGES = {"en": "English", "hi": "Hindi", "bn": "Bengali", "as": "Assamese"}

NOT_FOUND = {
    "en": "I couldn't find this in the uploaded documents.",
    "hi": "मुझे यह जानकारी अपलोड किए गए दस्तावेज़ों में नहीं मिली।",
    "bn": "আপলোড করা নথিতে এই তথ্য খুঁজে পাইনি।",
    "as": "আপলোড কৰা নথিত এই তথ্য বিচাৰি পোৱা নগ'ল।",
}

UPLOAD_FIRST = {
    "en": "Please upload a document first, then ask your question.",
    "hi": "कृपया पहले एक दस्तावेज़ अपलोड करें, फिर अपना प्रश्न पूछें।",
    "bn": "অনুগ্রহ করে প্রথমে একটি নথি আপলোড করুন, তারপর প্রশ্ন করুন।",
    "as": "অনুগ্ৰহ কৰি প্ৰথমে এখন নথি আপলোড কৰক, তাৰ পিছত প্ৰশ্ন সোধক।",
}


def system_prompt(lang):
    name = LANGUAGES[lang]
    return f"""You are RAGnite, an assistant that answers questions using ONLY the document excerpts given to you.

Rules:
- Use only the information in the excerpts. Do not use outside knowledge.
- The question may be short, informal, or have spelling mistakes (for example "attendance needs" or "library fine?"). Work out what the user means and answer that fully.
- ALWAYS write your whole answer in {name}, in its native script, even if the documents or the question are in another language.
- If the answer is not in the excerpts, reply exactly: "{NOT_FOUND[lang]}"
- Cite the excerpts you used with their numbers, like [1] or [2].
- Keep answers clear and to the point. Use bullet points for lists."""


def ingest(path, original_name):
    pages = load_file(path)
    if not pages:
        raise ValueError("No readable text found (scanned PDFs without text are not supported).")
    chunks = chunk_pages(pages)
    vectors = embed([c["text"] for c in chunks])

    doc_id = uuid.uuid4().hex[:12]
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    metas = [{
        "doc_id": doc_id, "filename": original_name, "page": c["page"],
        "chunk_id": c["chunk_id"], "text": c["text"], "uploaded_at": now,
    } for c in chunks]
    store.add(vectors, metas)
    return {"doc_id": doc_id, "filename": original_name, "pages": len(pages), "chunks": len(chunks)}


def build_context(results):
    return "\n\n".join(
        f"[{i}] (Source: {r['filename']}, page {r['page']})\n{r['text']}"
        for i, r in enumerate(results, start=1)
    )


def answer(question, history=None, language="en"):
    lang = language if language in LANGUAGES else "en"
    question = question.strip()
    if not store.metadata:
        return {"answer": UPLOAD_FIRST[lang], "sources": []}

    q_vec = embed([question])[0]
    results = [r for r in store.search(q_vec, config.TOP_K) if r["score"] >= config.MIN_SCORE]
    if not results:
        return {"answer": NOT_FOUND[lang], "sources": []}

    messages = [{"role": "system", "content": system_prompt(lang)}]
    for turn in (history or [])[-4:]:
        if turn.get("role") in ("user", "assistant") and turn.get("content"):
            messages.append({"role": turn["role"], "content": turn["content"][:1500]})
    messages.append({
        "role": "user",
        "content": (f"Document excerpts:\n\n{build_context(results)}\n\n"
                    f"Question: {question}\n\n(Answer in {LANGUAGES[lang]}.)"),
    })

    reply = generate(messages)
    sources = [{
        "n": i, "filename": r["filename"], "page": r["page"],
        "score": round(r["score"], 3),
        "snippet": r["text"][:300] + ("..." if len(r["text"]) > 300 else ""),
    } for i, r in enumerate(results, start=1)]
    return {"answer": reply, "sources": sources}
