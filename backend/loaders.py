"""Step 1 of RAG: read text out of uploaded files.

Each loader returns a list of pages: [{"text": "...", "page": 1}, ...]
Page numbers let us show the user exactly where an answer came from.
"""
from pathlib import Path

from docx import Document
from pypdf import PdfReader


def load_pdf(path: Path) -> list[dict]:
    reader = PdfReader(str(path))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            pages.append({"text": text, "page": i})
    return pages


def load_docx(path: Path) -> list[dict]:
    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    # Tables are common in college/company documents, so read them too
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    text = "\n".join(parts)
    return [{"text": text, "page": 1}] if text.strip() else []


def load_text(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    return [{"text": text, "page": 1}] if text.strip() else []


def load_file(path: Path) -> list[dict]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return load_pdf(path)
    if ext == ".docx":
        return load_docx(path)
    if ext in (".txt", ".md"):
        return load_text(path)
    raise ValueError(f"Unsupported file type: {ext}")
