"""Login for ADTU students and faculty.

Accounts live in data/users.json (never pushed to GitHub, data/ is in .gitignore).
Passwords are stored only as salted PBKDF2-SHA256 hashes, never as plain text.
After login the browser gets a signed, HttpOnly session cookie that expires
after SESSION_HOURS.

Roles:
  student  - can ask questions
  faculty  - can also upload documents and run "Sync now"
  admin    - same as faculty (and manages accounts from the terminal)

Accounts come from two places:
  - the sign-up page: the person uploads their ADTU ID card, the request waits
    as "pending", and faculty/admin approve or reject it inside the app
  - the terminal: see backend/users.py (bulk import, resets)
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from . import academics, config

USERS_FILE = config.DATA_DIR / "users.json"
PROOF_DIR = config.DATA_DIR / "id_proofs"      # ID card photos from sign-up (never pushed)
PROOF_DIR.mkdir(parents=True, exist_ok=True)
SECRET_FILE = config.DATA_DIR / "secret.key"
COOKIE_NAME = "ragnite_session"
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "12"))
ROLES = ("student", "faculty", "admin")
STAFF_ROLES = ("faculty", "admin")

MAX_FAILS = 5            # wrong passwords in a row ...
LOCK_SECONDS = 5 * 60    # ... locks that ID for 5 minutes

_lock = threading.Lock()
_fails = {}  # user_id -> (count, locked_until)


# ---------- helpers ----------
def normalise_id(user_id):
    """Roll numbers are matched without caring about case or spaces."""
    return "".join((user_id or "").split()).upper()


def _secret():
    key = os.getenv("SECRET_KEY", "")
    if key:
        return key.encode()
    if not SECRET_FILE.exists():
        SECRET_FILE.write_text(secrets.token_hex(32))
    return SECRET_FILE.read_text().strip().encode()


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def check_password(password, stored):
    try:
        _, salt, _ = stored.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


# Roll number format, e.g. ADTU/0/2023-27/BCSI/038
ROLL_RE = re.compile(r"^ADTU/\d+/\d{4}-\d{2}/[A-Z]{2,10}/\d{3}$")
STAFF_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9/_.@-]{2,39}$")
PROOF_TYPES = {".jpg": (b"\xff\xd8",), ".jpeg": (b"\xff\xd8",), ".png": (b"\x89PNG",), ".pdf": (b"%PDF",)}
MAX_PROOF_MB = 5


# ---------- user file ----------
def load_users():
    if not USERS_FILE.exists():
        return {}
    return json.loads(USERS_FILE.read_text(encoding="utf-8"))


def save_users(users):
    tmp = USERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(users, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(USERS_FILE)


def public_user(uid, u):
    role = u.get("role", "student")
    semester = int(u.get("semester") or 0)
    auto = False
    if role == "student" and not semester:
        semester = academics.current_semester(uid)
        auto = bool(semester)
    return {"user_id": uid, "name": u.get("name", uid), "role": role,
            "programme": u.get("programme", ""), "semester": semester if role == "student" else 0,
            "semester_auto": auto}


def update_profile(user_id, programme, semester):
    """Students: programme + semester (0 = work it out from the roll number). Faculty: department."""
    with _lock:
        users = load_users()
        u = users.get(user_id)
        if not u:
            raise LoginError("Account not found.")
        u["programme"] = " ".join((programme or "").split())[:80]
        u["semester"] = max(0, min(int(semester or 0), 12))
        save_users(users)
        return public_user(user_id, u)


# ---------- login ----------
class LoginError(Exception):
    pass


def authenticate(user_id, password):
    uid = normalise_id(user_id)
    now = time.time()
    with _lock:
        count, locked_until = _fails.get(uid, (0, 0))
        if locked_until > now:
            mins = int((locked_until - now) // 60) + 1
            raise LoginError(f"Too many wrong attempts. Try again in {mins} minute(s).")
        users = load_users()
        u = users.get(uid)
        if not u or not check_password(password or "", u["password"]):
            count += 1
            _fails[uid] = (0, now + LOCK_SECONDS) if count >= MAX_FAILS else (count, 0)
            raise LoginError("Wrong ID or password.")
        _fails.pop(uid, None)
        state = u.get("status", "active")
        if state == "pending":
            raise LoginError("Your sign-up request is waiting for approval by ADTU faculty.")
        if state == "rejected":
            raise LoginError("Your sign-up request was not approved. " + (u.get("reject_reason") or "Contact your department."))
        if not u.get("active", True):
            raise LoginError("This account is disabled. Contact your department.")
        u["last_login"] = time.strftime("%Y-%m-%d %H:%M")
        save_users(users)
        return public_user(uid, u)


def change_password(user_id, old, new):
    if len(new or "") < 6:
        raise LoginError("The new password must have at least 6 characters.")
    with _lock:
        users = load_users()
        u = users.get(user_id)
        if not u or not check_password(old or "", u["password"]):
            raise LoginError("Your current password is wrong.")
        u["password"] = hash_password(new)
        u["must_change"] = False
        save_users(users)


# ---------- session cookie ----------
def make_token(user_id):
    expires = int(time.time()) + SESSION_HOURS * 3600
    body = base64.urlsafe_b64encode(f"{user_id}|{expires}".encode()).decode()
    sig = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def read_token(token):
    """Return the logged-in user, or None if the cookie is missing, forged or expired."""
    try:
        body, sig = (token or "").rsplit(".", 1)
        good = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good):
            return None
        uid, expires = base64.urlsafe_b64decode(body.encode()).decode().rsplit("|", 1)
        if int(expires) < time.time():
            return None
    except Exception:
        return None
    u = load_users().get(uid)
    if not u or not u.get("active", True) or u.get("status", "active") != "active":
        return None
    info = public_user(uid, u)
    info["must_change"] = u.get("must_change", False)
    return info


# ---------- sign-up with an ADTU ID card ----------
def validate_signup(role, user_id, name, email, password):
    uid = normalise_id(user_id)
    if role not in ("student", "faculty"):
        raise LoginError("Choose Student or Faculty.")
    if role == "student" and not ROLL_RE.match(uid):
        raise LoginError("Enter your full ADTU roll number, like ADTU/0/2023-27/BCSI/038.")
    if role == "faculty" and not STAFF_ID_RE.match(uid):
        raise LoginError("Enter your ADTU employee ID.")
    if len(" ".join((name or "").split())) < 3:
        raise LoginError("Enter your full name as it is on your ID card.")
    email = (email or "").strip()
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise LoginError("That email address doesn't look right.")
    if len(password or "") < 6:
        raise LoginError("Choose a password with at least 6 characters.")
    return uid


def save_proof(uid, filename, data):
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in PROOF_TYPES:
        raise LoginError("Upload your ID card as a JPG, PNG or PDF.")
    if len(data) > MAX_PROOF_MB * 1024 * 1024:
        raise LoginError(f"The ID card file must be under {MAX_PROOF_MB} MB.")
    if not any(data.startswith(m) for m in PROOF_TYPES[ext]):
        raise LoginError("That file is not a real image or PDF.")
    path = PROOF_DIR / f"{hashlib.sha1(uid.encode()).hexdigest()[:16]}_{secrets.token_hex(4)}{ext}"
    path.write_bytes(data)
    return path


def signup(role, user_id, name, email, password, proof_name, proof_bytes, check=None, programme=""):
    """Store a pending account. check(path, uid, name) is the automatic ID-card check."""
    uid = validate_signup(role, user_id, name, email, password)
    with _lock:
        users = load_users()
        old = users.get(uid)
        if old and old.get("status", "active") != "rejected":
            if old.get("status") == "pending":
                raise LoginError("A request for this ID is already waiting for approval.")
            raise LoginError("This ID already has an account. Sign in instead.")
    path = save_proof(uid, proof_name, proof_bytes)
    result = check(path, uid, name) if check else {"status": "unavailable", "found": [], "missing": []}
    with _lock:
        users = load_users()
        if old and old.get("proof"):
            (PROOF_DIR / old["proof"]).unlink(missing_ok=True)
        users[uid] = {
            "name": " ".join(name.split()),
            "role": role,
            "email": (email or "").strip(),
            "programme": " ".join((programme or "").split())[:80],
            "password": hash_password(password),
            "active": False,
            "status": "pending",
            "proof": path.name,
            "id_check": result,
            "created": time.strftime("%Y-%m-%d %H:%M"),
        }
        save_users(users)
    return {"user_id": uid, "status": "pending", "id_check": result["status"]}


def can_decide(approver, request_role):
    """Faculty approve students; only an admin approves faculty."""
    if approver["role"] == "admin":
        return True
    return approver["role"] == "faculty" and request_role == "student"


def pending_requests(approver):
    out = []
    for uid, u in load_users().items():
        if u.get("status") == "pending" and can_decide(approver, u.get("role")):
            out.append({"user_id": uid, "name": u.get("name"), "role": u.get("role"), "email": u.get("email", ""),
                        "programme": u.get("programme", ""),
                        "created": u.get("created", ""), "id_check": u.get("id_check", {}),
                        "proof_type": "pdf" if u.get("proof", "").endswith(".pdf") else "image"})
    return sorted(out, key=lambda r: r["created"])


def proof_path(approver, user_id):
    u = load_users().get(normalise_id(user_id))
    if not u or not u.get("proof") or not can_decide(approver, u.get("role")):
        return None
    path = PROOF_DIR / u["proof"]
    return path if path.exists() else None


def decide(approver, user_id, approve, reason=""):
    uid = normalise_id(user_id)
    with _lock:
        users = load_users()
        u = users.get(uid)
        if not u or u.get("status") != "pending":
            raise LoginError("No pending request for this ID.")
        if not can_decide(approver, u.get("role")):
            raise LoginError("Only an admin can approve faculty accounts.")
        u["status"] = "active" if approve else "rejected"
        u["active"] = bool(approve)
        u["decided_by"] = approver["user_id"]
        u["decided_at"] = time.strftime("%Y-%m-%d %H:%M")
        if not approve:
            u["reject_reason"] = (reason or "").strip()[:200]
        save_users(users)
    return {"user_id": uid, "status": u["status"]}
