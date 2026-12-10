"""Step 6 of RAG: send the prompt to a Large Language Model.

Two options (choose in .env):
  groq   -> free cloud API, answers in 1-2 seconds, needs internet + free API key.
            If Groq can't be reached, RAGnite falls back to Ollama automatically.
  ollama -> runs the model on your own laptop, works offline (slower)

Answers are streamed: words appear as they are written instead of after the whole answer.
"""
import json
import threading

import requests

from . import config


class LLMError(Exception):
    pass


OLLAMA_OPTIONS = {
    "temperature": 0.2,
    "num_ctx": 4096,      # enough for the excerpts; a bigger window is slower
    "num_predict": 600,   # upper limit on answer length
}
KEEP_ALIVE = "60m"        # keep the model in memory between questions


# ---------- Groq ----------
def _groq_request(messages, stream):
    if not config.GROQ_API_KEY:
        raise LLMError("GROQ_API_KEY is missing. Add it to your .env file.")
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
            json={"model": config.GROQ_MODEL, "messages": messages, "temperature": 0.2,
                  "max_tokens": 700, "stream": stream},
            timeout=(5, 60), stream=stream,
        )
    except requests.RequestException as e:
        raise LLMError(f"Could not reach Groq: {e}")
    if r.status_code != 200:
        raise LLMError(f"Groq error {r.status_code}: {r.text[:300]}")
    return r


def _groq_stream(messages):
    r = _groq_request(messages, stream=True)
    for raw in r.iter_lines():
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
        if not line or not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            delta = json.loads(data)["choices"][0]["delta"].get("content")
        except (ValueError, KeyError, IndexError):
            continue
        if delta:
            yield delta


# ---------- Ollama ----------
def _ollama_request(messages, stream):
    try:
        r = requests.post(
            f"{config.OLLAMA_URL}/api/chat",
            json={"model": config.OLLAMA_MODEL, "messages": messages, "stream": stream,
                  "keep_alive": KEEP_ALIVE, "options": OLLAMA_OPTIONS},
            timeout=(5, 300), stream=stream,
        )
    except requests.RequestException:
        raise LLMError("Could not reach Ollama. Is it running? Try: ollama serve")
    if r.status_code != 200:
        raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
    return r


def _ollama_stream(messages):
    r = _ollama_request(messages, stream=True)
    for raw in r.iter_lines():
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
        if not line:
            continue
        try:
            part = json.loads(line)
        except ValueError:
            continue
        piece = (part.get("message") or {}).get("content")
        if piece:
            yield piece
        if part.get("done"):
            break


def warm_up():
    """Load the Ollama model into memory in the background, so the first question isn't slow."""
    if config.LLM_PROVIDER != "ollama" and config.GROQ_API_KEY:
        return

    def _go():
        try:
            requests.post(f"{config.OLLAMA_URL}/api/generate",
                          json={"model": config.OLLAMA_MODEL, "prompt": "", "keep_alive": KEEP_ALIVE},
                          timeout=180)
            print(f"[llm] {config.OLLAMA_MODEL} is loaded and ready")
        except requests.RequestException:
            print("[llm] Ollama not reachable for warm-up (that's fine if you use Groq)")
    threading.Thread(target=_go, daemon=True).start()


# ---------- public ----------
def stream(messages):
    """Yield the answer piece by piece. Groq first if chosen, with automatic fallback to Ollama."""
    if config.LLM_PROVIDER != "ollama":
        try:
            gen = _groq_stream(messages)
            first = next(gen, None)          # connection problems show up here
        except LLMError as e:
            print(f"[llm] Groq failed ({e}); using Ollama instead")
        else:
            if first is not None:
                yield first
            yield from gen
            return
    yield from _ollama_stream(messages)


def generate(messages):
    return "".join(stream(messages))


def active_provider():
    if config.LLM_PROVIDER != "ollama" and config.GROQ_API_KEY:
        return f"groq ({config.GROQ_MODEL}) + ollama fallback"
    return f"ollama ({config.OLLAMA_MODEL})"
