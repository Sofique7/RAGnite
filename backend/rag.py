"""The RAG pipeline (multilingual, date-aware).
INGEST: file -> pages -> chunks -> vectors -> FAISS
ANSWER: question -> vector -> top-k chunks -> prompt (with today's date) -> LLM -> answer + sources

Documents come from two places:
  source="adtu"   the ADTU knowledge base (knowledge_base/ folder + website sync)
  source="upload" files the user uploads in the app
"""
import re
import uuid
from datetime import datetime

from . import academics, config
from .chunker import chunk_pages
from .embeddings import embed
from .llm import generate, stream
from .loaders import load_file
from .vector_store import store

LANGUAGES = {"en": "English", "hi": "Hindi", "bn": "Bengali", "as": "Assamese"}

NOT_FOUND = {
    "en": "I couldn't find this in the ADTU documents I have.",
    "hi": "मुझे यह जानकारी मेरे पास मौजूद ADTU दस्तावेज़ों में नहीं मिली।",
    "bn": "আমার কাছে থাকা ADTU নথিতে এই তথ্য খুঁজে পাইনি।",
    "as": "মোৰ হাতত থকা ADTU নথিত এই তথ্য বিচাৰি পোৱা নগ'ল।",
}

UPLOAD_FIRST = {
    "en": "No documents are loaded yet. Add ADTU PDFs to the knowledge_base folder or upload a file.",
    "hi": "अभी कोई दस्तावेज़ नहीं है। knowledge_base फ़ोल्डर में ADTU PDF डालें या फ़ाइल अपलोड करें।",
    "bn": "এখনও কোনো নথি নেই। knowledge_base ফোল্ডারে ADTU PDF রাখুন বা ফাইল আপলোড করুন।",
    "as": "এতিয়ালৈকে কোনো নথি নাই। knowledge_base ফ'ল্ডাৰত ADTU PDF ৰাখক বা ফাইল আপলোড কৰক।",
}


def today_text():
    return datetime.now().strftime("%A, %d %B %Y")


def system_prompt(lang):
    name = LANGUAGES[lang]
    return f"""You are ADTU Pulse, the document assistant of Assam down town University (ADTU), built on the RAGnite retrieval engine.
You answer questions using ONLY the document excerpts given to you. Each excerpt shows its source and the date it was published.

Today's date is {today_text()}.

Rules:
- Use only the information in the excerpts. Do not use outside knowledge.
- The question may be short, informal, or have spelling mistakes (for example "exam kab hai" or "library fine?"). Work out what the user means and answer that fully.
- Questions about dates ("when is the exam", "is the deadline over", "what is next week"): compare the dates in the excerpts with today's date and say clearly whether the event is upcoming or already past.
- If two excerpts disagree, trust the one published most recently and say which notice you used and its date.
- Exam dates, schedules and rules often differ by faculty, department, programme and semester. For EVERY date or rule you give, say who it applies to, using the names written in the notice, for example: "B.Sc Radiology & Imaging Technology, 5th semester: 5 December 2026".
- Never give one programme's or semester's date to another. If the notice does not list the programme or semester that was asked about, say so plainly.
- If the question names no programme and the notice covers several, answer for the person's own programme and semester first (if known), then briefly list the other programmes covered, or ask which one they mean.
- When a notice is for the whole university (all programmes), say that it applies to everyone.
- ALWAYS write your whole answer in {name}, in its native script, even if the documents or the question are in another language.
- If the answer is not in the excerpts, reply exactly: "{NOT_FOUND[lang]}"
- Cite the excerpts you used with their numbers, like [1] or [2].
- Keep answers clear and to the point. Use bullet points for lists."""


def ingest(path, original_name, source="upload", category="uploads", url="", published=None):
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
        "source": source, "category": category, "url": url,
        "published": published or now[:10],
        "path": str(path),
    } for c in chunks]
    store.add(vectors, metas)
    return {"doc_id": doc_id, "filename": original_name, "pages": len(pages), "chunks": len(chunks)}


def build_context(results):
    return "\n\n".join(
        f"[{i}] (Source: {r['filename']}, page {r['page']}, published {r.get('published', 'unknown')})\n{r['text']}"
        for i, r in enumerate(results, start=1)
    )


def retrieve(question, profile=None):
    """Meaning-based search, then a small bonus for excerpts with the exact programme/semester words."""
    query = academics.expand_query(question, profile)
    q_vec = embed([query])[0]
    k = config.TOP_K
    if re.search(r"exam|date|schedule|routine|timetable|sem|परीक्षा|পৰীক্ষা|পরীক্ষা", question, re.I):
        k = max(k, 6)                       # timetables are spread over several rows / chunks
    candidates = store.search(q_vec, k * 3)
    sem = academics.wanted_semester(question, profile)
    for r in candidates:
        r["score_vector"] = r["score"]
        r["score"] = (r["score"] + 0.15 * academics.keyword_boost(r["text"], query)
                      + 0.12 * academics.semester_match(r["text"], sem))
    candidates.sort(key=lambda r: r["score"], reverse=True)
    return [r for r in candidates[:k] if r["score_vector"] >= config.MIN_SCORE]


def prepare(question, history=None, language="en", profile=None):
    """Find the excerpts and build the prompt. Returns (messages, sources, early_answer)."""
    lang = language if language in LANGUAGES else "en"
    question = question.strip()
    if not store.metadata:
        return None, [], UPLOAD_FIRST[lang]

    results = retrieve(question, profile)
    if not results:
        return None, [], NOT_FOUND[lang]

    messages = [{"role": "system", "content": system_prompt(lang)}]
    for turn in (history or [])[-2:]:             # last exchange is enough for follow-up questions
        if turn.get("role") in ("user", "assistant") and turn.get("content"):
            messages.append({"role": turn["role"], "content": turn["content"][:800]})
    messages.append({
        "role": "user",
        "content": (f"Document excerpts:\n\n{build_context(results)}\n\n"
                    f"Today's date: {today_text()}\n"
                    f"{academics.profile_line(profile)}\n"
                    f"Question: {question}\n\n(Answer in {LANGUAGES[lang]}.)"),
    })
    sources = [{
        "n": i, "filename": r["filename"], "page": r["page"],
        "score": round(r["score"], 3), "doc_id": r.get("doc_id", ""),
        "source": r.get("source", "upload"), "url": r.get("url", ""),
        "published": r.get("published", ""), "category": r.get("category", ""),
        "snippet": r["text"][:300] + ("..." if len(r["text"]) > 300 else ""),
    } for i, r in enumerate(results, start=1)]
    return messages, sources, None


def answer(question, history=None, language="en", profile=None):
    messages, sources, early = prepare(question, history, language, profile)
    if early:
        return {"answer": early, "sources": []}
    return {"answer": generate(messages), "sources": sources}


def answer_stream(question, history=None, language="en", profile=None):
    """Yield events: {"sources": [...]}, then {"t": "piece of text"} many times, then {"done": true}."""
    messages, sources, early = prepare(question, history, language, profile)
    if early:
        yield {"sources": []}
        yield {"t": early}
        yield {"done": True}
        return
    yield {"sources": sources}
    for piece in stream(messages):
        yield {"t": piece}
    yield {"done": True}
