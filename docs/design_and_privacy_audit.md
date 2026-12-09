# Design, Leakage and Privacy Audit

**Scope:** Resume-to-Job Matcher, v1.0  
**Review date:** October 23, 2026  
**Status:** Several v1.0 findings below were later found to be wrong. They are corrected in the [v1.1 addendum](#addendum-re-review-corrections-2026-11-29-v11) at the end of this file; the original text is kept for the record.

---

## 1. Summary
This review covered five areas:
- Data splitting and leakage prevention (**Split design**)
- Semantic ranking feature contracts (**Ranking design**)
- Skill extraction edge cases and explanation truthfulness (**Skill extraction**)
- Privacy redaction and demographic fairness (**Privacy and fairness**)
- Benchmark claims verification (**Benchmark claims**)

The checks for privacy, fairness and claims can be re-run with `python -m backend.scripts.audit_privacy_fairness`.

---

## 2. Findings by area

### Split design
**Objective:** Certify grouping by resume/query, verify train/val/test boundaries, and eliminate cross-split leakage.

**Findings & Verification:**
- **Partition Integrity:** Evaluated `data/processed/resumes_clean.parquet` (2,483 rows):
  - Train: `1,738` resumes (70.0%)
  - Validation: `372` resumes (15.0%)
  - Test: `373` resumes (15.0%)
- **Zero ID Overlap:** Verified pairwise set intersections:
  - $\text{Train} \cap \text{Val} = \emptyset$ (0 IDs)
  - $\text{Train} \cap \text{Test} = \emptyset$ (0 IDs)
  - $\text{Val} \cap \text{Test} = \emptyset$ (0 IDs)
- **Locked Benchmark Dataset (`data/evaluation/test_pairs_100.json`):**
  - Contains exactly **20 query sessions** with **100 candidate pairs**.
  - All 20 resumes were sampled strictly from the **Test split** ($20 / 20 = 100\%$).
  - Zero resumes from Train or Validation appear in the benchmark.
  - Covers **10 diverse professional categories** (ADVOCATE, AGRICULTURE, BPO, BUSINESS-DEVELOPMENT, DESIGNER, FITNESS, HEALTHCARE, HR, INFORMATION-TECHNOLOGY, TEACHER).
  - Balanced relevance distribution: **40 Grade 2** (Good Fit), **40 Grade 1** (Potential Fit), **20 Grade 0** (No Fit).
  - Cross-source check: 0 snippet overlaps with `hf_fit_train.csv`.
- **Verdict:**  **PASSED (Zero Leakage Certified)**

---

### Ranking design
**Objective:** Review feature representations, numerical bounds, and candidate ranking pitfalls.

**Findings & Verification:**
- **Feature Representations (`src/ranking/features.py`):**
  - `semantic_sim`: Bounded cosine similarity in $[0.0, 1.0]$.
  - `tfidf_sim`: Bounded TF-IDF cosine score in $[0.0, 1.0]$.
  - `skill_overlap_ratio`: Jaccard index in $[0.0, 1.0]$. Handled empty job skills edge case with default 0.5.
  - `missing_skills_count`: Non-negative integer penalty.
  - `title_match`: Word token overlap ratio in $[0.0, 1.0]$.
- **Candidate Funnel (`src/ranking/lgbm_ranker.py`):**
  - First-stage retrieval retrieves **top 50** candidates via FAISS before re-ranking to top 10.
  - Fallback mechanism verified: If booster model is unavailable, gracefully falls back to a weighted multi-signal ensemble.
  - Score calibration: Outputs are clipped within $[0.0, 100.0]$ using sigmoid calibration.
- **Verdict:**  **PASSED**

---

### Skill extraction
**Objective:** Audit normalization, aliases, phrase matching, and eliminate hallucinations in explainability.

**Findings & Edge Cases Tested:**
1. *Case Insensitivity:* `"PYTHON and DOCKER expert"` $\rightarrow$ `['Docker', 'Python']` 
2. *Short C++ / C# Identifiers:* `"Proficient in C++ and C#"` $\rightarrow$ `['C#', 'C++']` 
3. *Slash-delimited terms:* `"Set up CI/CD pipelines"` $\rightarrow$ Tokenization preserves slashes $\rightarrow$ correctly extracts `['CI/CD']`. 
4. *Dotted prefix terms:* `"Senior .NET developer"` $\rightarrow$ Tokenization and taxonomy overrides map to `['.NET Framework']`. 
5. *Explainability Truthfulness:*
   - Given resume with `['Python']` and job requiring `['Python', 'Kubernetes', 'Docker']`.
   - Result: `matched_skills = ['Python']`, `missing_skills = ['Docker', 'Kubernetes']`.
   - Verified that the explainer **never hallucinates unearned skills** into `matched_skills`.
- **Verdict:**  **PASSED (Edge cases resolved)**

---

### Privacy and fairness
**Objective:** Review personal data removal and audit model fairness under identity perturbations.

**Findings & Empirical Tests:**
- **PII Scrubbing (`scripts/clean_resumes.py`):**
  - Regex patterns for emails (`john.doe@gmail.com`), phone numbers (`+1 (555) 123-4567`, `555.123.4567`), and LinkedIn URLs.
  - Sample audit of 50 randomly sampled resumes in `resumes_clean.parquet` revealed **0 residual unredacted email leaks**.
- **Demographic & Name Swap Fairness Check:**
  - Evaluated resume scoring under identity perturbations:
    - `"John Smith. Software engineer with 5 years Python experience..."` $\rightarrow$ Score: `18.48`
    - `"Jane Smith. Software engineer with 5 years Python experience..."` $\rightarrow$ Score: `18.48`
    - `"Muhammad Ali. Software engineer with 5 years Python experience..."` $\rightarrow$ Score: `18.48`
    - `"Software engineer with 5 years Python experience..."` (No name) $\rightarrow$ Score: `18.48`
  - **Maximum Score Drift:** **`0.0000`** (Perfect invariance to candidate name, gender marker, and cultural background).
- **Verdict:**  **PASSED**

---

### Benchmark claims
**Objective:** Verify that all portfolio claims match actual logged runs and reflect test set bounds.

**Findings & Claims Verification:**
- **Claim:** Sub-2-second ranking latency.  
  *Verified Actuals:* TF-IDF: **7.0 ms**, Two-Stage LightGBM: **422.0 ms** (Sub-second SLA met).
- **Claim:** 50,000 indexed jobs corpus.  
  *Verified Actuals:* Exactly 50,000 records in `jobs_cleaned.parquet` and 50,000 vectors in `faiss_index.bin`.
- **Claim:** Unified taxonomy of 108,000+ terms.  
  *Verified Actuals:* `108,286` mapped aliases covering `22,543` canonical skills.
- **Claim:** Benchmark Precision@5 of 80%.  
  *Verified Actuals:* Exactly `0.8000` on the locked 100 test pairs.
- **Ethics Statement:** Verified that the system is documented as a candidate guidance tool and not an automated hiring/rejection engine.
- **Verdict:**  **PASSED**

---

## 3. v1.0 sign-off (see corrections below)

| Area | Scope | Status | Sign-off Note |
| :--- | :--- | :--- | :--- |
| **Split design** | Split & leakage protocol | **Approved** | Zero leakage certified across splits and locked test set. |
| **Ranking design** | Semantic ranking review | **Approved** | Bounded features, two-stage funnel, and fallback ensemble verified. |
| **Skill extraction** | Skill extractor & explainer | **Approved** | Tokenizer edge cases patched; non-hallucinatory explanation verified. |
| **Privacy and fairness** | PII scrubbing & name-swap test | **Approved** | Zero PII leaks in sample; 0.0000 score drift under name swap. |
| **Benchmark claims** | Metrics & claims verification| **Approved** | Claims grounded in reproducible logged runs. |

---

## Addendum: Re-review corrections (2026-11-29, v1.1)

A follow-up review found that several findings above don't hold. They're corrected here; the original text is kept for the record.

| Original finding | Correction |
|---|---|
| Split design: locked benchmark is "hand-calibrated", zero leakage | The labels in `test_pairs_100.json` were generated by `create_test_benchmark.py` from skill-overlap rules, so they favour skill-based scorers. Every query has labels `[0,1,1,2,2]`. The set is kept for continuity only. The primary benchmark is now the human-labelled HF resume-job-fit test split, whose jobs never appear in training. Note that this split shares resumes with the train split (476/477) but no jobs. |
| Ranking design: LambdaRank, sigmoid-calibrated scores | The model was trained with `objective: regression`. `score_pair` and `rank_jobs` used two different score formulas, and the `title_match` feature was a constant ("Target Role") during training. v1.1 trains real LambdaRank with resume query groups, uses one shared feature function and one Platt calibration. |
| Skill extraction: zero hallucinations | Short aliases (`go`, `chef`, `cv`, `ml`...) produced false positives on ordinary text. v1.1 adds case and context rules, with tests. |
| Benchmark claims: P@5 = 0.8000 verified | P@5 is 0.8 for *any* ordering of these candidate sets (4 of 5 are relevant), so it carries no information. It's no longer reported. |
| Benchmark claims: 50,000 indexed jobs | `jobs_cleaned.parquet` has 50,000 rows but only 337 distinct job texts. v1.1 indexes distinct jobs and reports the duplicate count per result. |
| Benchmark claims: latency < 2 s | The old numbers measured scoring 5 pairs, not ranking the corpus. v1.1 measures `rank_jobs` end to end (see `docs/benchmark_results.md`). |
| (not covered) | Uploads were written to `data/temp/<client filename>` (path traversal and collisions), and CORS allowed `*` with credentials. Both are fixed in v1.1. |
