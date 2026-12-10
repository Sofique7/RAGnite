"""Auto-update: check ADTU web pages for new PDF notices and download them.

Which pages to check is set in sources.json. New PDFs are saved into
knowledge_base/<category>/, where kb.py indexes them automatically.
The publish date is read from the link address when it has one
(ADTU files look like .../2026/07/28/225978329.pdf), otherwise from the
server's Last-Modified header, otherwise today's date.
"""
import json
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urljoin, urlparse

import requests

from . import config

HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 RAGnite-student-project"}

# PDFs that appear on every ADTU page (approvals, brochure) and are not notices
DEFAULT_EXCLUDE = ["approval_logo_images", "brochure", "Cyber-Hygiene", "AdtU_Act", "Statutes_and_Ordinances",
                   "SWAYAM", "MOOCs"]

LINK_RE = re.compile(r'<a\b[^>]*href\s*=\s*["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\'][^>]*>(.*?)</a>', re.I | re.S)
DATE_IN_URL = re.compile(r"/(20\d\d)/(\d{1,2})/(\d{1,2})/")


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def load_sources():
    return load_json(config.SOURCES_FILE, [])


GENERIC_RE = re.compile(
    r"^(?:(?:click|here|to|download|view|open|pdf|link|read|more|details|notice|file|document|"
    r"attachment|see|the|this|new|please)[\s_\-\d.:!»>()]*)+$", re.I)
BOILERPLATE_RE = re.compile(r"assam\s*down\s*town|^adtu\b|sankar\s*madhab|panikhaiti|guwahati|www\.|https?://|@|^page\s*\d", re.I)


def is_generic(title):
    t = re.sub(r"\s+", " ", (title or "").replace("_", " ")).strip()
    return len(t) < 4 or bool(GENERIC_RE.match(t)) or not re.search(r"[A-Za-z]{3}", t)


def _text(html_text):
    text = unescape(re.sub(r"<[^>]+>", " ", html_text))
    return re.sub(r"\s+", " ", text).strip()


def context_title(html, start):
    """For links like 'Click here', use the text just before the link (same table row / list item)."""
    before = html[max(0, start - 2000):start]
    cuts = sorted({m.start(): m.group(1).lower() for m in re.finditer(r"<(tr|li|p|td|th|h[1-6]|div)\b", before, re.I)}.items(),
                  reverse=True)
    for pos, tag in cuts:
        text = re.sub(r"^[\d.\s)\-]+", "", _text(before[pos:]))   # drop serial numbers like "1." or "3)"
        text = text.strip(" :-|")
        if not is_generic(text):
            return text[-120:]
        if tag in ("tr", "li", "p", "div"):
            break                                    # don't borrow text from the previous row or item
    return ""


def pdf_title(data):
    """Best title from inside the PDF: its Title property, else its first real heading line."""
    try:
        from io import BytesIO
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(data))
        meta = (reader.metadata.title or "").strip() if reader.metadata else ""
        if meta and not is_generic(meta) and not re.search(r"microsoft|untitled|\.docx?|\.pdf", meta, re.I):
            return meta[:120]
        text = reader.pages[0].extract_text() or "" if reader.pages else ""
    except Exception:
        return ""
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    picked = []
    for ln in lines:
        if len(ln) < 6 or BOILERPLATE_RE.search(ln) or is_generic(ln):
            continue
        picked.append(ln)
        if len(" ".join(picked)) >= 25 or len(picked) == 2:
            break
    return " ".join(picked)[:120]


def clean_title(html_text, url):
    text = _text(html_text)
    if is_generic(text):
        text = urlparse(url).path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return text[:120]


def safe_filename(title):
    name = re.sub(r"[^\w\- ]+", "", title).strip().replace(" ", "_")
    return (name[:80] or "notice") + ".pdf"


def find_pdf_links(page_url, html):
    """Return [(absolute_url, title)] in the order they appear on the page."""
    seen, out = set(), []
    for m in LINK_RE.finditer(html):
        href, inner = m.group(1), m.group(2)
        url = urljoin(page_url, unescape(href.strip()))
        if url in seen:
            continue
        seen.add(url)
        title = _text(inner)
        if is_generic(title):
            title = context_title(html, m.start())
        if is_generic(title):
            title = ""                      # decided after download, from the PDF itself
        out.append((url, title[:120]))
    return out


def unique_path(folder, title, current=None):
    path = folder / safe_filename(title)
    n = 2
    while path.exists() and path != current:
        path = folder / safe_filename(f"{title} {n}")
        n += 1
    return path


def fix_generic_titles(log=print):
    """One-time clean-up: files saved as 'Click_Here.pdf' get the title written inside the PDF."""
    registry = load_json(config.CRAWL_REGISTRY, {})
    changed = 0
    for url, info in registry.items():
        if not is_generic(info.get("title", "")) and not re.search(r"click.?here", info.get("file", ""), re.I):
            continue
        old = config.ROOT_DIR / info.get("file", "")
        if not old.exists():
            continue
        title = pdf_title(old.read_bytes()) or urlparse(url).path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if is_generic(title):
            continue
        new = unique_path(old.parent, title, current=old)
        if new != old:
            old.rename(new)
        info["title"] = title
        info["file"] = str(new.relative_to(config.ROOT_DIR))
        changed += 1
        log(f"[crawler] renamed {old.name} -> {new.name}")
    if changed:
        save_json(config.CRAWL_REGISTRY, registry)
    return changed


def published_date(url, response):
    m = DATE_IN_URL.search(url)
    if m:
        y, mo, d = (int(g) for g in m.groups())
        try:
            return datetime(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass
    lm = response.headers.get("Last-Modified")
    if lm:
        try:
            return parsedate_to_datetime(lm).strftime("%Y-%m-%d")
        except Exception:
            pass
    return datetime.now().strftime("%Y-%m-%d")


def crawl(log=print, on_new=None):
    """Check every source page once. Returns a summary dict.
    on_new() is called after each new PDF is saved, so it can be indexed straight away."""
    registry = load_json(config.CRAWL_REGISTRY, {})
    summary = {"checked_pages": 0, "new_files": 0, "errors": []}
    for src in load_sources():
        category = src.get("category", "general")
        limit = int(src.get("max_files", 10))
        if src.get("pdf"):
            # a single known PDF (for example the Statutes and Ordinances)
            page = src["pdf"]
            links = [(src["pdf"], src.get("name", "document"))]
        else:
            page = src.get("url")
            exclude = DEFAULT_EXCLUDE + src.get("exclude", [])
            try:
                r = requests.get(page, headers=HEADERS, timeout=30)
                r.raise_for_status()
            except Exception as e:
                summary["errors"].append(f"{page}: {e}")
                log(f"[crawler] could not open {page}: {e}")
                continue
            summary["checked_pages"] += 1
            links = [(u, t) for u, t in find_pdf_links(page, r.text) if not any(x in u for x in exclude)]
        for url, title in links[:limit]:
            if url in registry:
                continue
            try:
                pr = requests.get(url, headers=HEADERS, timeout=60)
                pr.raise_for_status()
                if len(pr.content) > config.MAX_PDF_MB * 1024 * 1024 or not pr.content.startswith(b"%PDF"):
                    raise ValueError("not a PDF or too large")
            except Exception as e:
                summary["errors"].append(f"{url}: {e}")
                continue
            folder = config.KB_DIR / category
            folder.mkdir(parents=True, exist_ok=True)
            if not title or is_generic(title):
                title = pdf_title(pr.content) or urlparse(url).path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            path = unique_path(folder, title)
            path.write_bytes(pr.content)
            registry[url] = {
                "file": str(path.relative_to(config.ROOT_DIR)),
                "title": title,
                "category": category,
                "published": published_date(url, pr),
                "page": page,
                "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
            summary["new_files"] += 1
            log(f"[crawler] new: {title} ({registry[url]['published']})")
            save_json(config.CRAWL_REGISTRY, registry)
            if on_new:
                try:
                    on_new()
                except Exception as e:
                    log(f"[crawler] indexing failed: {e}")
    save_json(config.CRAWL_REGISTRY, registry)
    return summary


def meta_by_file():
    """Map 'knowledge_base/…/file.pdf' -> crawl info (url, title, published)."""
    return {v["file"]: dict(v, url=u) for u, v in load_json(config.CRAWL_REGISTRY, {}).items()}
