"""All settings in one place. Values come from the .env file."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env", override=True)

# Where uploaded files and the vector index are saved
DATA_DIR = ROOT_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
INDEX_DIR = DATA_DIR / "index"

# ADTU knowledge base: every PDF in this folder is indexed automatically.
# Sub-folders become categories (knowledge_base/exam, knowledge_base/academic-calendar, ...)
KB_DIR = ROOT_DIR / "knowledge_base"
KB_REGISTRY = DATA_DIR / "kb_registry.json"        # which files are indexed (path -> hash, doc_id)
CRAWL_REGISTRY = DATA_DIR / "crawl_registry.json"  # what was downloaded from the website
SOURCES_FILE = ROOT_DIR / "sources.json"           # which ADTU pages to check for new PDFs

for d in (UPLOAD_DIR, INDEX_DIR, KB_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Embedding model (multilingual: English, Hindi, Bengali, Assamese)
EMBED_MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")

# Chunking
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))

# Retrieval
TOP_K = int(os.getenv("TOP_K", "6"))
MIN_SCORE = float(os.getenv("MIN_SCORE", "0.12"))

# Automatic updates
AUTO_CRAWL = os.getenv("AUTO_CRAWL", "true").lower() == "true"     # check adtu.in for new PDFs
CRAWL_EVERY_HOURS = float(os.getenv("CRAWL_EVERY_HOURS", "6"))
FOLDER_CHECK_SECONDS = int(os.getenv("FOLDER_CHECK_SECONDS", "60"))  # how often knowledge_base/ is checked
MAX_PDF_MB = int(os.getenv("MAX_PDF_MB", "25"))

# LLM: "ollama" (runs on your laptop) or "groq" (free cloud API)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").lower()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1")

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
