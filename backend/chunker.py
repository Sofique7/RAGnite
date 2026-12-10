"""Step 2 of RAG: split long text into small overlapping chunks.

Why? The LLM can only read a limited amount of text, and small chunks
make search more precise. Overlap keeps sentences that sit on a
boundary from being cut in half and lost.
"""
import re

from . import config


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)      # many spaces -> one space
    text = re.sub(r"\n{3,}", "\n\n", text)    # many blank lines -> one
    return text.strip()


def split_text(text: str, size: int = None, overlap: int = None) -> list[str]:
    size = size or config.CHUNK_SIZE
    overlap = overlap if overlap is not None else config.CHUNK_OVERLAP
    text = clean_text(text)
    if len(text) <= size:
        return [text] if text else []

    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Try to end the chunk at a paragraph, line or sentence break
            window = text[start:end]
            for sep in ("\n\n", "\n", ". ", " "):
                cut = window.rfind(sep)
                if cut > size * 0.5:
                    end = start + cut + len(sep)
                    break
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def chunk_pages(pages: list[dict]) -> list[dict]:
    """Turn [{"text", "page"}] into [{"text", "page", "chunk_id"}]."""
    out = []
    for p in pages:
        for piece in split_text(p["text"]):
            out.append({"text": piece, "page": p["page"], "chunk_id": len(out)})
    return out
