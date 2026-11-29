"""
N-gram hash-table skill extractor.

Maps 1- to 4-word phrases in free text onto canonical taxonomy skills with O(1)
dictionary lookups. Short or ordinary-English aliases (``go``, ``chef``,
``ml``...) only match when their surface form and context make the technical
sense likely, which removes the most common false positives.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

from backend.src.config import get_settings

# Aliases that are never trusted as a single token: either wrong in most
# resumes ("cv" = curriculum vitae, not Computer Vision) or mapped to a vague
# soft skill ("design" -> "Think Creatively").
BLOCKED_SINGLE_TOKEN_ALIASES: FrozenSet[str] = frozenset({"cv", "xv", "lead", "design"})

# alias -> (allowed surface forms, context words that veto the match)
AMBIGUOUS_ALIASES: Dict[str, Tuple[FrozenSet[str], FrozenSet[str]]] = {
    "go": (frozenset({"Go", "GO"}), frozenset({
        "to", "through", "live", "ahead", "beyond", "back", "out", "over", "on",
        "above", "into", "get", "let", "will", "can", "the", "-",
    })),
    "chef": (frozenset({"Chef"}), frozenset({
        "executive", "sous", "head", "pastry", "line", "personal", "private", "de",
        "partie", "kitchen", "cook", "chef", "culinary", "restaurant", "assistant",
    })),
    "spring": (frozenset({"Spring"}), frozenset({"semester", "summer", "fall", "winter", "break", "season"})),
    "swift": (frozenset({"Swift"}), frozenset({"response", "action", "delivery", "and"})),
    "ml": (frozenset({"ML"}), frozenset()),
    "dl": (frozenset({"DL"}), frozenset()),
    "qa": (frozenset({"QA"}), frozenset()),
    "js": (frozenset({"JS"}), frozenset()),
    "ts": (frozenset({"TS"}), frozenset()),
    "py": (frozenset({"Py"}), frozenset()),
}

_TOKEN_RE = re.compile(r"[A-Za-z0-9\.\+#\-/]+")
_SLASH_TERM_RE = re.compile(r"[a-z0-9\.\+#\-]+(?:/[a-z0-9\.\+#\-]+)+")
_DOT_TERM_RE = re.compile(r"\.[a-z][a-z0-9\.\+#\-]*")
_SENTENCE_BREAK = set(".!?:;\n•|")


class SkillExtractor:
    def __init__(self, taxonomy_file: Optional[Path] = None):
        self.taxonomy: Dict[str, str] = {}
        self.canonical_skills: Set[str] = set()
        self._load_taxonomy(Path(taxonomy_file) if taxonomy_file else get_settings().taxonomy_path)

    def _load_taxonomy(self, filepath: Path) -> None:
        if not filepath.exists():
            raise FileNotFoundError(f"Skills taxonomy not found at {filepath}")
        with open(filepath, encoding="utf-8") as f:
            data = json.load(f)
        self.taxonomy = data.get("taxonomy", {})
        self.canonical_skills = set(data.get("canonical_skills", []))

    @staticmethod
    def _sentence_initial(text: str, start: int) -> bool:
        i = start - 1
        while i >= 0 and text[i] in " \t\r":
            i -= 1
        return i < 0 or text[i] in _SENTENCE_BREAK

    def _single_token_ok(self, alias: str, idx: int, surfaces: List[str], lowers: List[str],
                         starts: List[int], text: str) -> bool:
        if alias in BLOCKED_SINGLE_TOKEN_ALIASES:
            return False
        rule = AMBIGUOUS_ALIASES.get(alias)
        if rule is None:
            return True
        allowed, veto = rule
        if surfaces[idx].strip(".-") not in allowed:
            return False
        if self._sentence_initial(text, starts[idx]):
            return False
        neighbours = {lowers[j].strip(".-,") for j in (idx - 1, idx + 1) if 0 <= j < len(lowers)}
        return not (neighbours & veto)

    def extract_skills(self, text: str) -> List[str]:
        """Return sorted canonical skills found in ``text``."""
        if not text or not isinstance(text, str):
            return []

        text_lower = text.lower()
        found: Set[str] = set()

        # Slash-joined (ci/cd) and dotted (.net) terms checked before tokenising.
        for m in _SLASH_TERM_RE.finditer(text_lower):
            term = m.group().strip(".-")
            if term in self.taxonomy:
                found.add(self.taxonomy[term])
        for m in _DOT_TERM_RE.finditer(text_lower):
            if m.group() in self.taxonomy:
                found.add(self.taxonomy[m.group()])

        matches = list(_TOKEN_RE.finditer(text))
        if not matches:
            return sorted(found)
        surfaces = [m.group() for m in matches]
        lowers = [s.lower() for s in surfaces]
        starts = [m.start() for m in matches]
        n_tok = len(lowers)

        for n in range(1, min(4, n_tok) + 1):
            for i in range(n_tok - n + 1):
                phrase = " ".join(lowers[i:i + n]).strip(".-")
                canonical = self.taxonomy.get(phrase)
                if canonical is None:
                    continue
                if n == 1 and not self._single_token_ok(phrase, i, surfaces, lowers, starts, text):
                    continue
                found.add(canonical)

        return sorted(found)


@lru_cache(maxsize=1)
def get_skill_extractor() -> SkillExtractor:
    return SkillExtractor()


@lru_cache(maxsize=4096)
def _extract_cached(text: str) -> Tuple[str, ...]:
    return tuple(get_skill_extractor().extract_skills(text))


def extract_skills_from_text(text: str) -> List[str]:
    """Cached: one request extracts the same resume several times (API, ranker, explainer)."""
    if not text or not isinstance(text, str):
        return []
    return list(_extract_cached(text))
