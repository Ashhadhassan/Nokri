"""Skill noise filter and the hand-labelled extraction set."""

import json

import pytest

from backend.src.config import get_settings
from backend.src.nlp.skill_audit import load_gold, score_extraction
from backend.src.nlp.skill_extractor import FILTERS_FILENAME, SkillExtractor, get_skill_extractor


@pytest.fixture(scope="module")
def filtered() -> SkillExtractor:
    return get_skill_extractor()


@pytest.fixture(scope="module")
def unfiltered() -> SkillExtractor:
    return SkillExtractor(apply_filters=False)


@pytest.fixture(scope="module")
def gold():
    return load_gold()


def test_gold_set_is_sizeable_and_canonical(gold, unfiltered):
    vocab = set(unfiltered.taxonomy.values()) | unfiltered.canonical_skills
    assert len(gold) >= 50
    labels = {s for item in gold for s in item["skills"]}
    assert labels <= vocab, sorted(labels - vocab)


def test_filter_file_entries_exist_in_taxonomy(unfiltered):
    path = get_settings().taxonomy_path.with_name(FILTERS_FILENAME)
    data = json.loads(path.read_text(encoding="utf-8"))
    vocab = set(unfiltered.taxonomy.values())
    generic = {s for group in data["generic_skills"].values() for s in group}
    assert generic <= vocab, sorted(generic - vocab)
    aliases = set(data["blocked_aliases"]) | set(data["ambiguous_aliases"])
    assert aliases <= set(unfiltered.taxonomy), sorted(aliases - set(unfiltered.taxonomy))


def test_filter_improves_precision_without_losing_recall(gold, filtered, unfiltered):
    before = score_extraction(unfiltered, gold)
    after = score_extraction(filtered, gold)
    assert after["precision"] >= 0.85
    assert after["recall"] >= 0.80
    assert after["precision"] > before["precision"]
    assert after["recall"] >= before["recall"]


def test_generic_skills_never_extracted(filtered):
    text = ("Excellent communication, analyze data, think creatively, troubleshoot problems, "
            "plan and report facts with integrity. Skills: Python, Docker.")
    skills = filtered.extract_skills(text)
    assert set(skills) == {"Python", "Docker"}
    assert not any(filtered.is_generic(s) for s in skills)


@pytest.mark.parametrize("text,absent", [
    ("Answered 50 call requests a day.", "Computer Assisted Language Learning"),
    ("Did data entry and filing.", "Direct Inward Dialing"),
    ("Cashier at the POS terminal.", "Blockchain Consensus Mechanisms"),
    ("Work History: Sales associate.", "History"),
    ("Assembly line operator.", "Assembly (Computer Programming)"),
    ("Helped reduce waste.", "REDUCE"),
    ("Coded with less supervision.", "Less"),
    ("Gold award for service.", "Precious Metals"),
    ("Square footage calculations.", "Square"),
    ("ADA compliance audits.", "Ada"),
    ("Moved the data warehouse to the cloud.", "Perform Warehousing Operations"),
])
def test_everyday_words_do_not_fire(filtered, text, absent):
    assert absent not in filtered.extract_skills(text)


@pytest.mark.parametrize("text,present", [
    ("Configured DID routing on the PBX.", "Direct Inward Dialing"),
    ("Stylesheets in LESS and Sass.", "Less"),
    ("Taught World History to grade 10.", "History"),
    ("Low-level code in assembly and C.", "Assembly (Computer Programming)"),
    ("Payments via Square for the cafe.", "Square"),
    ("Real-time systems in Ada.", "Ada"),
    ("Designed renewable energy systems.", "Energy"),
    ("Deployed on AWS with VoIP telephony.", "Amazon Web Services"),
])
def test_technical_senses_still_fire(filtered, text, present):
    assert present in filtered.extract_skills(text)


def test_unfiltered_mode_keeps_raw_behaviour(unfiltered):
    assert "Communication" in unfiltered.extract_skills("Strong communication skills.")
