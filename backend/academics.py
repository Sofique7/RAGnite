"""Programme and semester awareness.

- expand_query(): "radiology 5th sem exam" also searches for "Semester V", "fifth semester",
  "Radiology and Imaging Technology", so it matches how ADTU notices are written.
- current_semester(): works out a student's semester from the batch in the roll number
  (ADTU/0/2023-27/BCSI/038 -> batch 2023-27 -> 7th semester in December 2026).
- keyword_boost(): small extra score for excerpts that contain the exact programme or semester words,
  because exam timetables are tables where meaning-based search alone can miss the right row.
"""
import re
from datetime import date

ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
ORD = ["", "1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th", "10th", "11th", "12th"]
WORD = ["", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
        "eleventh", "twelfth"]

# short forms students type -> how notices usually write them
ALIASES = {
    "cse": "Computer Science and Engineering CSE",
    "ctis": "Computer Science CTIS",
    "ece": "Electronics and Communication Engineering ECE",
    "ee": "Electrical Engineering",
    "civil": "Civil Engineering",
    "mech": "Mechanical Engineering",
    "mechanical": "Mechanical Engineering",
    "btech": "B.Tech Bachelor of Technology",
    "b.tech": "B.Tech Bachelor of Technology",
    "mtech": "M.Tech Master of Technology",
    "bca": "BCA Bachelor of Computer Applications",
    "mca": "MCA Master of Computer Applications",
    "bba": "BBA Bachelor of Business Administration",
    "mba": "MBA Master of Business Administration",
    "radiology": "Radiology and Imaging Technology RIT",
    "rit": "Radiology and Imaging Technology RIT",
    "mlt": "Medical Laboratory Technology MLT",
    "ot": "Operation Theatre Technology OTT",
    "physio": "Physiotherapy BPT",
    "bpt": "Physiotherapy BPT",
    "pharm": "Pharmacy B.Pharm",
    "bpharm": "Pharmacy B.Pharm",
    "nursing": "Nursing B.Sc Nursing GNM",
    "gnm": "General Nursing and Midwifery GNM",
    "paramedical": "Paramedical Sciences",
    "endsem": "End Semester Examination",
    "end-sem": "End Semester Examination",
    "midsem": "Mid Semester Examination",
    "mid-sem": "Mid Semester Examination",
    "supple": "Supplementary Examination",
    "backlog": "Supplementary back paper Examination",
}

SEM_RE = re.compile(
    r"\b(?:(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:sem|semester)\b"
    r"|(?:sem|semester)\s*[-:]?\s*(\d{1,2}|[ivx]{1,4})\b"
    r"|(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+(?:sem|semester)\b"
    r"|([ivx]{1,4})\s+(?:sem|semester)\b)",
    re.I,
)


def _roman_to_int(s):
    s = s.upper()
    return ROMAN.index(s) if s in ROMAN else 0


def semester_in(text):
    """Return the semester number mentioned in a question, or 0."""
    m = SEM_RE.search(text or "")
    if not m:
        return 0
    num, after, word, roman = m.groups()
    if num:
        return int(num)
    if after:
        return int(after) if after.isdigit() else _roman_to_int(after)
    if word:
        return WORD.index(word.lower())
    if roman:
        return _roman_to_int(roman)
    return 0


def semesters_in(text):
    """All semester numbers mentioned in a text (for timetable rows)."""
    found = set()
    for m in SEM_RE.finditer(text or ""):
        n = semester_in(m.group(0))
        if n:
            found.add(n)
    return found


def semester_match(text, n):
    """+1 if the excerpt is about semester n, -1 if it is only about other semesters, 0 if it names none."""
    if not n:
        return 0
    found = semesters_in(text)
    if not found:
        return 0
    return 1 if n in found else -1


def wanted_semester(question, profile=None):
    n = semester_in(question)
    if not n and profile and profile.get("semester") and re.search(r"\b(my|our|mera|meri|amar|mor|hamara)\b", question or "", re.I):
        n = profile["semester"]
    return n


def semester_words(n):
    if not 0 < n < len(ROMAN):
        return ""
    return f"Semester {ROMAN[n]} {ORD[n]} semester {WORD[n]} semester Sem {n} Sem-{ROMAN[n]}"


def expand_query(question, profile=None):
    extra = []
    for word in re.findall(r"[a-z.\-]+", (question or "").lower()):
        if word in ALIASES:
            extra.append(ALIASES[word])
    n = semester_in(question)
    if n:
        extra.append(semester_words(n))
    # "my exam" / "our exam" with no programme named: search with the student's own course too
    if profile and profile.get("programme") and re.search(r"\b(my|our|mera|meri|amar|mor|hamara)\b", question or "", re.I):
        extra.append(profile["programme"])
        if profile.get("semester") and not n:
            extra.append(semester_words(profile["semester"]))
    return question if not extra else f"{question} ({'; '.join(extra)})"


def parse_batch(roll):
    """'ADTU/0/2023-27/BCSI/038' -> (2023, 2027, 'BCSI') or None."""
    m = re.search(r"/(\d{4})-(\d{2,4})/([A-Z]+)/", roll or "")
    if not m:
        return None
    start = int(m.group(1))
    end = int(m.group(2))
    if end < 100:
        end += (start // 100) * 100
    return start, end, m.group(3)


def current_semester(roll, today=None):
    """Odd semesters run July-December, even semesters January-June."""
    parsed = parse_batch(roll)
    if not parsed:
        return 0
    start, end, _ = parsed
    today = today or date.today()
    months = (today.year - start) * 12 + (today.month - 7)
    if months < 0:
        return 0
    sem = months // 6 + 1
    return min(sem, max(2, (end - start) * 2))


def keyword_boost(text, query):
    """0..1: how many of the important words of the (expanded) query appear in this excerpt."""
    # semester words are scored separately (semester_match), so leave them out here
    words = {w for w in re.findall(r"[a-z0-9.]+", query.lower())
             if len(w) >= 2 and w not in STOP and not SEM_TOKEN.match(w)}
    if not words:
        return 0.0
    body = text.lower()
    hits = sum(1 for w in words if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", body))
    return hits / len(words)


SEM_TOKEN = re.compile(r"^(\d{1,2}(st|nd|rd|th)?|[ivx]{1,4}|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth)$")

STOP = set("""the a an of in on at to for and or is are was be when what which who how will my our your
this that there with from by it as do does did any all about exam exams examination date dates held
semester sem me i we you please tell kab hai ki ka ke""".split())


def profile_line(profile):
    if not profile:
        return ""
    parts = []
    if profile.get("programme"):
        parts.append(profile["programme"])
    if profile.get("semester"):
        parts.append(f"{ORD[profile['semester']] if profile['semester'] < len(ORD) else profile['semester']} semester")
    if not parts:
        return ""
    who = "a faculty member of" if profile.get("role") in ("faculty", "admin") else "a student of"
    return f"The person asking is {who} {', '.join(parts)}."
