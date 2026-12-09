"""
Measures the skill noise filter (``data/processed/skill_filters.json``).

    python -m backend.src.nlp.skill_audit [--top 60]

Prints, with the filter off and on: average skills per distinct job and per
resume, jobs left with no skills, precision/recall on the hand-labelled
sentence set, and the most frequent skills still extracted (the list to review
when curating the filter).
"""

import argparse
import collections
import json
from pathlib import Path
from typing import Dict, Iterable, List, Sequence

import pandas as pd

from backend.src.config import get_settings
from backend.src.nlp.skill_extractor import SkillExtractor

GOLD_PATH = Path(__file__).resolve().parents[2] / "tests" / "data" / "skill_extraction_gold.json"


def load_gold(path: Path = GOLD_PATH) -> List[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)["sentences"]


def score_extraction(extractor: SkillExtractor, sentences: Iterable[dict]) -> Dict[str, float]:
    """Micro-averaged precision/recall of extracted vs labelled canonical skills."""
    tp = fp = fn = 0
    for s in sentences:
        gold = set(s["skills"])
        pred = set(extractor.extract_skills(s["text"]))
        tp += len(gold & pred)
        fp += len(pred - gold)
        fn += len(gold - pred)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}


def _doc_frequency(skill_lists: Sequence[List[str]]) -> collections.Counter:
    return collections.Counter(s for lst in skill_lists for s in set(lst))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--top", type=int, default=40, help="how many frequent skills to list")
    args = parser.parse_args()

    from backend.src.ranking.corpus import job_document_text, prepare_corpus

    settings = get_settings()
    docs = prepare_corpus(pd.read_parquet(settings.jobs_path))
    job_texts = [job_document_text(r) for r in docs.to_dict(orient="records")]
    resumes_path = settings.processed_dir / "resumes_clean.parquet"
    resume_texts = pd.read_parquet(resumes_path)["raw_text"].tolist() if resumes_path.exists() else []
    gold = load_gold()

    results = {}
    for label, extractor in (("unfiltered", SkillExtractor(apply_filters=False)), ("filtered", SkillExtractor())):
        jobs = [extractor.extract_skills(t) for t in job_texts]
        resumes = [extractor.extract_skills(t) for t in resume_texts]
        results[label] = jobs
        lens = pd.Series([len(x) for x in jobs])
        print(f"== {label}")
        print(f"  distinct jobs {len(jobs)}: {lens.mean():.2f} skills/job, {int((lens == 0).sum())} with none")
        if resumes:
            print(f"  resumes {len(resumes)}: {sum(map(len, resumes)) / len(resumes):.2f} skills/resume")
        m = score_extraction(extractor, gold)
        print(f"  gold ({len(gold)} sentences): precision {m['precision']:.3f}  recall {m['recall']:.3f}  "
              f"f1 {m['f1']:.3f}  (tp {m['tp']}, fp {m['fp']}, fn {m['fn']})")

    df = _doc_frequency(results["filtered"])
    print(f"\nMost frequent job skills after filtering (share of {len(job_texts)} jobs):")
    for skill, count in df.most_common(args.top):
        print(f"  {count / len(job_texts):6.1%}  {skill}")


if __name__ == "__main__":
    main()
