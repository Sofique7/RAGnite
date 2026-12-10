"""The ADTU knowledge base: keeps the index in step with the knowledge_base/ folder.

- A file added to knowledge_base/ is indexed.
- A file that changed is re-indexed.
- A file that was deleted is removed from the index.
A background thread checks the folder every minute and checks the ADTU
website every few hours (see crawler.py), so the knowledge stays current.
"""
import hashlib
import threading
import time
from datetime import datetime

from . import config, crawler, rag
from .vector_store import store

lock = threading.Lock()
status = {
    "last_folder_sync": None,
    "last_crawl": None,
    "last_crawl_new": 0,
    "last_errors": [],
    "running": False,
    "crawling": False,
}


def file_hash(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sync_folder(log=print):
    """Bring the index in line with knowledge_base/. Returns counts."""
    with lock:
        registry = crawler.load_json(config.KB_REGISTRY, {})
        web_meta = crawler.meta_by_file()
        found = {}
        for path in sorted(config.KB_DIR.rglob("*")):
            if path.is_file() and path.suffix.lower() in config.ALLOWED_EXTENSIONS and not path.name.startswith(".") and not path.name.upper().startswith("README"):
                found[str(path.relative_to(config.ROOT_DIR))] = path

        added = updated = removed = 0
        errors = []
        # removed files
        for rel in list(registry):
            if rel not in found:
                store.delete_document(registry[rel]["doc_id"])
                del registry[rel]
                removed += 1
        # new or changed files
        for rel, path in found.items():
            digest = file_hash(path)
            old = registry.get(rel)
            if old and old["hash"] == digest:
                continue
            if old:
                store.delete_document(old["doc_id"])
            parts = path.relative_to(config.KB_DIR).parts
            category = parts[0] if len(parts) > 1 else "general"
            web = web_meta.get(rel, {})
            published = web.get("published") or datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")
            try:
                info = rag.ingest(path, web.get("title") and f"{web['title']}.pdf" or path.name,
                                  source="adtu", category=category, url=web.get("url", ""), published=published)
            except Exception as e:
                errors.append(f"{path.name}: {e}")
                log(f"[kb] could not index {path.name}: {e}")
                continue
            registry[rel] = {"hash": digest, "doc_id": info["doc_id"]}
            if old:
                updated += 1
            else:
                added += 1
            log(f"[kb] indexed {path.name} ({info['chunks']} chunks)")
        crawler.save_json(config.KB_REGISTRY, registry)
        status["last_folder_sync"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        if errors:
            status["last_errors"] = errors[-5:]
        return {"added": added, "updated": updated, "removed": removed, "errors": errors}


def sync_web(log=print):
    """Download new PDFs from the ADTU website, then index them."""
    status["crawling"] = True
    log("[crawler] checking adtu.in for new PDFs ...")
    try:
        with lock:
            crawler.fix_generic_titles(log=log)
        summary = crawler.crawl(log=log, on_new=lambda: sync_folder(log=log))
    finally:
        status["crawling"] = False
    log(f"[crawler] done: {summary['new_files']} new file(s), {len(summary['errors'])} error(s)")
    for err in summary["errors"][-5:]:
        log(f"[crawler]   {err}")
    status["last_crawl"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    status["last_crawl_new"] = summary["new_files"]
    status["last_errors"] = summary["errors"][-5:]
    folder = sync_folder(log=log)
    return {"web": summary, "folder": folder}


def _loop():
    status["running"] = True
    last_crawl = 0.0
    try:
        sync_folder()  # PDFs already in knowledge_base/ are searchable before the web check starts
    except Exception as e:
        status["last_errors"] = [str(e)]
    while True:
        try:
            if config.AUTO_CRAWL and time.time() - last_crawl > config.CRAWL_EVERY_HOURS * 3600:
                last_crawl = time.time()
                sync_web()
            else:
                sync_folder(log=lambda *a: None)
        except Exception as e:  # never let the background thread die
            status["last_errors"] = [str(e)]
        time.sleep(config.FOLDER_CHECK_SECONDS)


def start_background():
    t = threading.Thread(target=_loop, name="ragnite-kb-sync", daemon=True)
    t.start()


def summary():
    docs = store.list_documents()
    adtu = [d for d in docs if d.get("source") == "adtu"]
    return dict(status, adtu_documents=len(adtu), uploaded_documents=len(docs) - len(adtu),
                auto_crawl=config.AUTO_CRAWL, crawl_every_hours=config.CRAWL_EVERY_HOURS)
