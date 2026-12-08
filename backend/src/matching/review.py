"""
Rule-based resume health check (``POST /resume/review``).

Deterministic and model-free: regular expressions and counts only, so the same
text always gets the same result. The resume text is checked in memory and
never stored.

Check ids are stable (the web app keys on them). Score = weighted sum of check
results (pass = 1, warn = 0.5, fail = 0) scaled to 0..100.
"""

import re
from dataclasses import dataclass
from typing import List, Tuple

from backend.src.nlp.skill_extractor import extract_skills_from_text

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)")

SECTIONS = {
    "Experience": ("work experience", "professional experience", "experience", "employment history",
                   "work history", "employment", "career history"),
    "Education": ("education", "academic background", "qualifications", "academic qualifications"),
    "Skills": ("skills", "technical skills", "core competencies", "key skills", "competencies",
               "skill highlights", "areas of expertise"),
}

WEAK_OPENINGS = ("responsible for", "duties included", "duties include", "tasked with", "in charge of",
                 "worked on", "helped with", "helped to", "assisted with", "assisted in", "involved in")

_BULLET_SPLIT_RE = re.compile(r"\n|•|●|▪|◦|•|(?<=[.!?;])\s+(?=[A-Z])")
_BULLET_PREFIX_RE = re.compile(r"^[\s\-–*·>o]+")
_NUMBER_RE = re.compile(r"\d|%|\$|€|£")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'+#.-]*")

# id -> weight (sums to 100)
WEIGHTS = {"has_contact": 15, "sections": 20, "quantified_achievements": 20, "action_verbs": 15,
           "length": 15, "skills_count": 15}
_STATUS_VALUE = {"pass": 1.0, "warn": 0.5, "fail": 0.0}


@dataclass
class Check:
    id: str
    status: str
    title: str
    detail: str


def _lines(text: str) -> List[str]:
    """Bullet-like statements: lines, bullet items or sentences of at least 4 words."""
    parts = (_BULLET_PREFIX_RE.sub("", p).strip() for p in _BULLET_SPLIT_RE.split(text))
    return [p for p in parts if len(p.split()) >= 4]


def _has_heading(text: str, phrase: str) -> bool:
    p = re.escape(phrase)
    patterns = (
        rf"(?im)^[ \t#*\-•]*{p}[ \t]*:?[ \t]*$",  # heading on its own line
        rf"(?i)(?<![A-Za-z]){p}\s*:",  # "Skills: ..."
        rf"(?<![A-Za-z]){re.escape(phrase.upper())}(?![A-Za-z])",  # upper-case heading in flattened text
    )
    return any(re.search(pat, text) for pat in patterns)


def _has_phone(text: str) -> bool:
    """9-15 digits in a phone-like run, and not just a list of years ('2015 - 2019')."""
    for m in _PHONE_RE.finditer(text):
        groups = re.findall(r"\d+", m.group())
        digits = sum(len(g) for g in groups)
        years_only = all(len(g) == 4 and g[:2] in ("19", "20") for g in groups)
        if 9 <= digits <= 15 and not years_only:
            return True
    return False


def check_contact(text: str) -> Check:
    email, phone = bool(_EMAIL_RE.search(text)), _has_phone(text)
    if email and phone:
        return Check("has_contact", "pass", "Contact details", "Email and phone number found.")
    if email or phone:
        found, missing = ("Email", "phone number") if email else ("Phone number", "email address")
        return Check("has_contact", "warn", "Contact details", f"{found} found, but no {missing}.")
    return Check("has_contact", "fail", "Contact details",
                 "No email or phone number found. Recruiters need a way to reach you.")


def check_sections(text: str) -> Check:
    found = [name for name, phrases in SECTIONS.items() if any(_has_heading(text, ph) for ph in phrases)]
    missing = [n for n in SECTIONS if n not in found]
    if not missing:
        return Check("sections", "pass", "Standard sections", "Experience, Education and Skills sections found.")
    status = "warn" if len(found) == 2 else "fail"
    return Check("sections", status, "Standard sections",
                 f"Missing section heading{'s' if len(missing) > 1 else ''}: {', '.join(missing)}. "
                 "Clear headings help both people and applicant tracking systems.")


def check_quantified(lines: List[str]) -> Check:
    title = "Quantified achievements"
    if not lines:
        return Check("quantified_achievements", "fail", title, "No bullet points or statements found.")
    n = sum(1 for ln in lines if _NUMBER_RE.search(ln))
    share = n / len(lines)
    if share >= 0.3:
        return Check("quantified_achievements", "pass", title,
                     f"{n} of {len(lines)} statements include numbers ({share:.0%}).")
    status = "warn" if share >= 0.1 else "fail"
    return Check("quantified_achievements", status, title,
                 f"Only {n} of {len(lines)} statements contain numbers. Add metrics such as revenue, "
                 "time saved, volume or team size.")


def check_action_verbs(lines: List[str]) -> Check:
    title = "Weak openings"
    weak: List[Tuple[str, int]] = []
    for phrase in WEAK_OPENINGS:
        n = sum(1 for ln in lines if ln.lower().startswith(phrase))
        if n:
            weak.append((phrase, n))
    total = sum(n for _, n in weak)
    if total == 0:
        return Check("action_verbs", "pass", title, "No statements start with weak phrases like 'Responsible for'.")
    weak.sort(key=lambda w: -w[1])
    examples = ", ".join(f"'{p.capitalize()}' ({n})" for p, n in weak[:3])
    return Check("action_verbs", "warn" if total <= 2 else "fail", title,
                 f"{total} statement{'s start' if total > 1 else ' starts'} with weak phrases: {examples}. "
                 "Start with an action verb instead (built, led, reduced...).")


def check_length(text: str) -> Check:
    words = len(_WORD_RE.findall(text))
    title = "Length"
    if words < 150:
        return Check("length", "fail", title, f"About {words} words: too short to show your experience.")
    if words < 300:
        return Check("length", "warn", title, f"About {words} words: on the short side; add detail to key roles.")
    if words <= 1000:
        return Check("length", "pass", title, f"About {words} words: a good length.")
    if words <= 1500:
        return Check("length", "warn", title, f"About {words} words: consider trimming to the most relevant roles.")
    return Check("length", "fail", title, f"About {words} words: too long; aim for one or two pages.")


def check_skills(text: str) -> Check:
    n = len(extract_skills_from_text(text))
    title = "Recognised skills"
    if n >= 8:
        return Check("skills_count", "pass", title, f"{n} skills recognised.")
    if n >= 4:
        return Check("skills_count", "warn", title,
                     f"Only {n} skills recognised. Name your tools and technologies explicitly.")
    return Check("skills_count", "fail", title,
                 f"{n} skill{'s' if n != 1 else ''} recognised. Add a skills section listing tools and methods.")


def review_resume(text: str) -> Tuple[int, List[Check]]:
    lines = _lines(text)
    checks = [check_contact(text), check_sections(text), check_quantified(lines), check_length(text),
              check_skills(text), check_action_verbs(lines)]
    score = round(sum(WEIGHTS[c.id] * _STATUS_VALUE[c.status] for c in checks))
    return int(score), checks
