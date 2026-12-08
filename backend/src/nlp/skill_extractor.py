"""
N-gram hash-table skill extractor.

Maps 1- to 4-word phrases in free text onto canonical taxonomy skills with O(1)
dictionary lookups. Short or ordinary-English aliases (``go``, ``chef``,
``ml``...) only match when their surface form and context make the technical
sense likely, which removes the most common false positives.

A noise filter (``data/processed/skill_filters.json``, next to the taxonomy)
then removes what the taxonomy gets wrong for matching purposes:

* generic skills: ESCO transversal / soft skills ("Communication", "Think
  Creatively", "Report Facts"...) that nearly every job and resume "has", so
  they only add noise to coverage and missing-skill lists;
* blocked aliases: everyday words whose taxonomy sense is a different thing
  ("call" -> Computer Assisted Language Learning, "pos" -> proof of stake);
* ambiguous aliases: single words that need a given spelling and context.

Short acronyms of multi-word skills ("did", "call", "gold") must also be
written as acronyms (an upper-case letter after the first), so plain English
words don't fire.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, Iterator, List, Optional, Set, Tuple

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


_WORD_RE = re.compile(r"[a-z0-9\+#]+")

FILTERS_FILENAME = "skill_filters.json"
# Short single-token aliases of multi-word skills are treated as acronyms.
ACRONYM_MAX_LEN = 4


def _is_acronym_alias(alias: str, canonical: str) -> bool:
    if len(alias) > ACRONYM_MAX_LEN or not alias.isalpha():
        return False
    words = _WORD_RE.findall(canonical.lower())
    return len(words) >= 2 and alias != words[0]


def _looks_like_acronym(surface: str) -> bool:
    """'DID', 'VoIP', 'SaaS' yes; 'did', 'Did', 'gold' no."""
    return any(ch.isupper() for ch in surface[1:])


class SkillExtractor:
    """``apply_filters=False`` gives the raw taxonomy behaviour (used to measure the filter)."""

    def __init__(self, taxonomy_file: Optional[Path] = None, filters_file: Optional[Path] = None,
                 apply_filters: bool = True):
        self.taxonomy: Dict[str, str] = {}
        self.canonical_skills: Set[str] = set()
        self.generic_skills: FrozenSet[str] = frozenset()
        self.blocked_aliases: FrozenSet[str] = frozenset()
        self.ambiguous_aliases: Dict[str, Tuple[FrozenSet[str], FrozenSet[str]]] = dict(AMBIGUOUS_ALIASES)
        self.apply_filters = apply_filters
        taxonomy_path = Path(taxonomy_file) if taxonomy_file else get_settings().taxonomy_path
        self._load_taxonomy(taxonomy_path)
        if apply_filters:
            self._load_filters(Path(filters_file) if filters_file else taxonomy_path.with_name(FILTERS_FILENAME))

    def _load_taxonomy(self, filepath: Path) -> None:
        if not filepath.exists():
            raise FileNotFoundError(f"Skills taxonomy not found at {filepath}")
        with open(filepath, encoding="utf-8") as f:
            data = json.load(f)
        self.taxonomy = data.get("taxonomy", {})
        self.canonical_skills = set(data.get("canonical_skills", []))

    def _load_filters(self, filepath: Path) -> None:
        if not filepath.exists():
            raise FileNotFoundError(f"Skill filter file not found at {filepath}")
        with open(filepath, encoding="utf-8") as f:
            data = json.load(f)
        generic = data.get("generic_skills", {})
        groups: Iterable = generic.values() if isinstance(generic, dict) else [generic]
        self.generic_skills = frozenset(s for group in groups for s in group)
        self.blocked_aliases = frozenset(a.lower() for a in data.get("blocked_aliases", []))
        for alias, rule in data.get("ambiguous_aliases", {}).items():
            self.ambiguous_aliases[alias.lower()] = (
                frozenset(rule.get("surfaces", [])),
                frozenset(w.lower() for w in rule.get("veto", [])),
            )

    def is_generic(self, skill: str) -> bool:
        return skill in self.generic_skills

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
        rule = self.ambiguous_aliases.get(alias)
        if rule is None:
            if self.apply_filters and _is_acronym_alias(alias, self.taxonomy[alias]):
                return _looks_like_acronym(surfaces[idx].strip(".-"))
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
        return sorted({canonical for canonical, _, _ in self.iter_matches(text)})

    def skill_spans(self, text: str) -> List[Tuple[str, int, int]]:
        """Every recognised occurrence as (canonical skill, start, end) character
        offsets into ``text``, sorted by position. Uses the same matching as
        ``extract_skills``, so the set of skills is identical."""
        return sorted(set(self.iter_matches(text)), key=lambda m: (m[1], m[2], m[0]))

    def iter_matches(self, text: str) -> Iterator[Tuple[str, int, int]]:
        """Yield (canonical skill, start, end) for every match, generic skills excluded."""
        if not text or not isinstance(text, str):
            return

        text_lower = text.lower()

        def emit(canonical: str, start: int, end: int):
            if canonical in self.generic_skills:
                return None
            while start < end and text[start] in ".-":
                start += 1
            while end > start and text[end - 1] in ".-":
                end -= 1
            return canonical, start, end

        # Slash-joined (ci/cd) and dotted (.net) terms checked before tokenising.
        # Offsets come from the lower-cased text; clamped in the rare case lowering changed its length.
        n_chars = len(text)
        for m in _SLASH_TERM_RE.finditer(text_lower):
            term = m.group().strip(".-")
            if term in self.taxonomy and term not in self.blocked_aliases:
                hit = emit(self.taxonomy[term], min(m.start(), n_chars), min(m.end(), n_chars))
                if hit:
                    yield hit
        for m in _DOT_TERM_RE.finditer(text_lower):
            if m.group() in self.taxonomy and m.group() not in self.blocked_aliases:
                hit = emit(self.taxonomy[m.group()], min(m.start(), n_chars), min(m.end(), n_chars))
                if hit:
                    yield hit

        matches = list(_TOKEN_RE.finditer(text))
        if not matches:
            return
        surfaces = [m.group() for m in matches]
        lowers = [s.lower() for s in surfaces]
        starts = [m.start() for m in matches]
        n_tok = len(lowers)

        for n in range(1, min(4, n_tok) + 1):
            for i in range(n_tok - n + 1):
                phrase = " ".join(lowers[i:i + n]).strip(".-")
                canonical = self.taxonomy.get(phrase)
                if canonical is None or phrase in self.blocked_aliases:
                    continue
                if n == 1 and not self._single_token_ok(phrase, i, surfaces, lowers, starts, text):
                    continue
                hit = emit(canonical, starts[i], matches[i + n - 1].end())
                if hit:
                    yield hit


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
