"""Step 6 of RAG: send the prompt to a Large Language Model (Ollama or Groq)."""
import requests
from . import config


class LLMError(Exception):
    pass


def _call_groq(messages):
    if not config.GROQ_API_KEY:
        raise LLMError("GROQ_API_KEY is missing. Add it to your .env file.")
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
            json={"model": config.GROQ_MODEL, "messages": messages, "temperature": 0.2},
            timeout=60,
        )
    except requests.RequestException as e:
        raise LLMError(f"Could not reach Groq: {e}")
    if r.status_code != 200:
        raise LLMError(f"Groq error {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def _call_ollama(messages):
    try:
        r = requests.post(
            f"{config.OLLAMA_URL}/api/chat",
            json={"model": config.OLLAMA_MODEL, "messages": messages,
                  "stream": False, "options": {"temperature": 0.2}},
            timeout=180,
        )
    except requests.RequestException:
        raise LLMError("Could not reach Ollama. Is it running? Open the Ollama app.")
    if r.status_code != 200:
        raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
    return r.json()["message"]["content"]


def generate(messages):
    if config.LLM_PROVIDER == "ollama":
        return _call_ollama(messages)
    return _call_groq(messages)
