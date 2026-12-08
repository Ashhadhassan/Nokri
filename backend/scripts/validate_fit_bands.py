"""
Validate fit bands against human labels.

For every (resume, job) pair of the human-labelled HF resume-job-fit split
(``data/raw/hf_fit_test.csv``; labels No Fit=0, Potential Fit=1, Good Fit=2),
each engine scores the pair, the score is converted to a percentile with the
engine's calibration (``models/score_calibration.json``) and blended with skill
coverage and experience fit exactly as the API does (backend/src/matching/fit.py).
The report is the mean human label per band; bands are valid when
strong > good > partial > weak.

    python -m backend.scripts.validate_fit_bands [--split test] [--engines tfidf,faiss,lgbm]
    python -m backend.scripts.validate_fit_bands --tune   # threshold/weight grid on the TRAIN split

``--tune`` only prints a grid; the constants in fit.py are edited by hand.
"""

import argparse
import itertools
import sys
from typing import Dict, List

import pandas as pd

from backend.scripts.evaluate import LABEL_MAP
from backend.src.config import get_settings
from backend.src.matching import fit as F
from backend.src.nlp.skill_extractor import extract_skills_from_text
from backend.src.parser.resume_parser import estimate_experience_years


def load_pairs(split: str, max_pairs: int = 0) -> pd.DataFrame:
    path = get_settings().data_dir / "raw" / f"hf_fit_{split}.csv"
    if not path.exists():
        sys.exit(f"{path} is missing: run python -m backend.scripts.download_materials")
    df = pd.read_csv(path)
    df["rel"] = df["label"].map(LABEL_MAP)
    df = df.dropna(subset=["rel"]).reset_index(drop=True)
    return df.head(max_pairs) if max_pairs else df


def components(engine, df: pd.DataFrame) -> pd.DataFrame:
    """Per pair: percentile, coverage, experience fit and the label."""
    cal = F.calibration_for(engine, persist=True)
    rows: List[Dict] = []
    for resume, g in df.groupby("resume_text", sort=False):
        scores = engine.score_pairs(resume, g["job_description_text"].tolist())
        r_skills = set(extract_skills_from_text(resume))
        years = estimate_experience_years(resume)
        for score, job, rel in zip(scores, g["job_description_text"], g["rel"]):
            j_skills = extract_skills_from_text(job)
            _, exp = F.experience_fit(job, years)
            rows.append({"percentile": cal.percentile(float(score)),
                         "coverage": F.skill_coverage(r_skills, j_skills),
                         "experience": exp, "rel": int(rel)})
    return pd.DataFrame(rows)


def assign(comp: pd.DataFrame, w=None, thresholds=None) -> pd.Series:
    w = w or (F.WEIGHT_PERCENTILE, F.WEIGHT_SKILLS, F.WEIGHT_EXPERIENCE)
    thresholds = thresholds or tuple(t for _, t in F.BAND_THRESHOLDS)
    out = []
    for p, c, e in zip(comp["percentile"], comp["coverage"], comp["experience"]):
        parts = [(w[0], p / 100.0)]
        if c is not None and not pd.isna(c):
            parts.append((w[1], c))
        if e is not None and not pd.isna(e):
            parts.append((w[2], e))
        s = sum(a * b for a, b in parts) / sum(a for a, _ in parts)
        out.append("strong" if s >= thresholds[0] else "good" if s >= thresholds[1]
                   else "partial" if s >= thresholds[2] else "weak")
    return pd.Series(out, index=comp.index)


def band_table(comp: pd.DataFrame, bands: pd.Series) -> pd.DataFrame:
    t = comp.assign(band=bands).groupby("band")["rel"].agg(
        pairs="size", mean_label="mean",
        good_fit_share=lambda r: (r == 2).mean(), no_fit_share=lambda r: (r == 0).mean())
    return t.reindex(["strong", "good", "partial", "weak"]).dropna(how="all")


def monotone(table: pd.DataFrame) -> bool:
    m = table["mean_label"].dropna().tolist()
    return all(a > b for a, b in zip(m, m[1:])) and len(m) == 4


def tune(comps: Dict[str, pd.DataFrame]) -> None:
    """Grid over weights/thresholds: keep settings monotone on every engine, rank by the
    smallest gap between adjacent bands' mean labels and by band balance."""
    results = []
    for wp, ws in itertools.product((0.4, 0.5, 0.6), (0.2, 0.3, 0.4)):
        we = round(1 - wp - ws, 2)
        if we < 0.1:
            continue
        for th in itertools.product((0.65, 0.70, 0.75), (0.50, 0.55, 0.60), (0.35, 0.40, 0.45)):
            ok, gaps, smallest_band = True, [], 1.0
            for comp in comps.values():
                t = band_table(comp, assign(comp, (wp, ws, we), th))
                if not monotone(t):
                    ok = False
                    break
                m = t["mean_label"].tolist()
                gaps.append(min(a - b for a, b in zip(m, m[1:])))
                smallest_band = min(smallest_band, (t["pairs"] / t["pairs"].sum()).min())
            if ok:
                results.append((min(gaps), smallest_band, (wp, ws, we), th))
    results.sort(key=lambda r: (-(r[0] > 0.1), -min(r[1], 0.08), -r[0]))
    print("min adjacent gap | smallest band share | weights (pct, skills, exp) | thresholds")
    for r in results[:15]:
        print(f"{r[0]:.3f} | {r[1]:.3f} | {r[2]} | {r[3]}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="test", choices=["test", "train"])
    ap.add_argument("--engines", default="", help="comma list; default all available")
    ap.add_argument("--max-pairs", type=int, default=0)
    ap.add_argument("--tune", action="store_true", help="grid search on the train split")
    args = ap.parse_args()

    from backend.src.engines import load_engines

    reg = load_engines(with_dense=args.engines != "tfidf")
    names = [e for e in (args.engines.split(",") if args.engines else reg.engines) if e in reg.engines]
    split = "train" if args.tune else args.split
    df = load_pairs(split, args.max_pairs)
    print(f"HF {split} split: {len(df)} labelled pairs, {df['resume_text'].nunique()} resumes "
          f"(labels: 0 = No Fit, 1 = Potential Fit, 2 = Good Fit)")
    print(f"Formula: fit = {F.WEIGHT_PERCENTILE} * percentile + {F.WEIGHT_SKILLS} * skill_coverage + "
          f"{F.WEIGHT_EXPERIENCE} * experience_fit (missing parts dropped, weights renormalised); "
          f"bands {dict(F.BAND_THRESHOLDS)}")
    comps = {name: components(reg.engines[name], df) for name in names}
    if args.tune:
        tune(comps)
        return 0

    all_ok = True
    for name, comp in comps.items():
        table = band_table(comp, assign(comp))
        ok = monotone(table)
        all_ok &= ok
        rho = comp["percentile"].corr(comp["rel"], method="spearman")
        print(f"\n== {name}: strong > good > partial > weak in mean label: {'YES' if ok else 'NO'} "
              f"(Spearman percentile vs label {rho:.3f})")
        print(table.to_string(float_format=lambda v: f"{v:.3f}"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
