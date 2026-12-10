"""Automatic check of an uploaded ADTU ID card.

Reads the text on the card photo with Tesseract OCR and looks for:
  1. the university name (Assam down town University / ADTU)
  2. the roll number or employee ID the person typed
  3. their name

The result only helps the faculty member who approves the request: a person
always makes the final decision, because a photo can be edited.

Tesseract is optional. On a Mac: brew install tesseract
Without it the check says "unavailable" and the approver just looks at the photo.
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

UNIVERSITY_WORDS = ("DOWNTOWN", "DOWN TOWN", "ADTU", "ASSAM DOWN")


def _letters_digits(text):
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def ocr_text(path):
    exe = shutil.which("tesseract")
    if not exe:
        return None
    src = Path(path)
    tmp = None
    try:
        # bigger, greyscale image = much better OCR on phone photos
        from PIL import Image, ImageOps
        img = Image.open(src)
        img = ImageOps.exif_transpose(img).convert("L")
        if img.width < 1600:
            scale = 1600 / img.width
            img = img.resize((1600, int(img.height * scale)))
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        img.save(tmp.name)
        src = Path(tmp.name)
    except Exception:
        pass  # Pillow missing or odd image: give Tesseract the original
    try:
        out = subprocess.run([exe, str(src), "stdout"], capture_output=True, text=True, timeout=60)
        return out.stdout
    except Exception:
        return None
    finally:
        if tmp:
            Path(tmp.name).unlink(missing_ok=True)


def check_id_card(path, user_id, name):
    """Return {"status": match | partial | no_match | unavailable, "found": [...], "missing": [...]}."""
    if Path(path).suffix.lower() == ".pdf":
        return {"status": "unavailable", "found": [], "missing": [], "note": "PDF: check the card by eye"}
    text = ocr_text(path)
    if text is None:
        return {"status": "unavailable", "found": [], "missing": [], "note": "OCR not installed: check the card by eye"}

    upper = " ".join(text.upper().split())
    flat = _letters_digits(text)
    found, missing = [], []

    if any(w in upper or w.replace(" ", "") in flat for w in UNIVERSITY_WORDS):
        found.append("university name")
    else:
        missing.append("university name")

    # roll numbers: compare letters and digits only (OCR often misreads "/" and spaces)
    uid = _letters_digits(user_id)
    tail = re.sub(r"[^0-9]", "", user_id.split("/")[-1]) if "/" in user_id else ""
    if uid and uid in flat:
        found.append("ID number")
    elif tail and len(tail) >= 3 and re.search(r"(BCSI|BCS|ADTU)\w{0,20}" + tail, flat):
        found.append("ID number (partly readable)")
    else:
        missing.append("ID number")

    first = _letters_digits(name.split()[0]) if name.split() else ""
    if first and len(first) >= 3 and first in flat:
        found.append("name")
    else:
        missing.append("name")

    if not missing:
        status = "match"
    elif found:
        status = "partial"
    else:
        status = "no_match"
    return {"status": status, "found": found, "missing": missing, "note": ""}
