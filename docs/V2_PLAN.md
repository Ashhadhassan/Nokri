# v2 Plan: Better Design, New Features, Parallel Delivery

Status: **implemented** on branch `feature/v2` (P0 and P1 features, plus resume health check and admin dashboard from P2). Not done: AI tailoring tips, skill vocabulary cleanup, real job ingestion (P3). Builds on v1.2 (PR #2): one-command launcher, three engines, smoke test, production infra.

---

## 1. Where the project stands

**Strong already**
- Backend: FastAPI with `/parse`, `/match`, `/rank`, `/feedback`, auth, rate limits, cache, metrics.
- Three engines (tfidf, faiss, lgbm), evaluated against a random baseline with confidence intervals.
- Runs with one command (`run.ps1` / `run.sh`) or Docker Compose. CI builds the images and smoke-tests them.
- Privacy: resumes are never stored, and feedback keeps only a hashed resume ID.

**Weak spots seen while using the UI**

| # | Problem | Why it matters |
|---|---|---|
| 1 | The resume sits in a cramped sidebar while the main area shows a sample job | The main task (upload a resume, see jobs) isn't the obvious first step |
| 2 | Users must pick an "engine" (TF-IDF / FAISS / LightGBM) | It exposes ML internals that mean nothing to a job seeker |
| 3 | Scores aren't comparable across engines: the same top job scores 23.7 on tfidf, 44.7 on faiss and 67.8 on lgbm | "23/100" reads as a bad fit even when it's the best match available |
| 4 | Results are a stack of expanders | You can't sort, filter by company or title (the API already supports it), or read the full job |
| 5 | Detected skills are cut off at 10 and can't be edited | A wrong or missed skill silently skews every result |
| 6 | Missing-skill lists include noisy ESCO labels (e.g. "Apply Information Security Policies") | Advice looks auto-generated and untrustworthy |
| 7 | The 👍/👎 buttons give no lasting state; the benchmarks page sits next to user features | Feels like a demo, not a product |
| 8 | Streamlit limits layout, mobile support, theming and speed (every click reruns the whole script) | The design ceiling is low |
| 9 | Only 337 distinct synthetic jobs | Even a perfect UI shows a thin market |

---

## 2. Design direction

**Decision: replace the Streamlit UI with a React single-page app** (Vite + TypeScript + Tailwind, with accessible headless components). The FastAPI backend stays as it is. Streamlit is kept only as an internal admin and benchmarks tool, so nothing is lost.

Why not just restyle Streamlit: problems 1, 4, 7 and 8 come from its rerun-the-whole-script model. A custom theme would fix colours, not the flow.

### New user flow
```
 ┌───────────── Landing ─────────────┐
 │  Drop your resume (PDF/DOCX/TXT)  │──► Profile ──► Jobs ──► Job detail
 │  or paste text · try a sample     │      │          │          │
 └───────────────────────────────────┘      ▼          ▼          ▼
                                     edit skills   filters,   score breakdown,
                                     & experience  sort,      highlighted JD,
                                                   shortlist  gap + tailoring tips
                                                       │
                                                       ▼
                                              Insights: skill roadmap,
                                              "what if I learn X?"
```

### Layout (desktop; on mobile it stacks into one column)
```
┌──────────────────────────────────────────────────────────────────────┐
│ Nokri        Jobs   Insights   Shortlist (3)              ☾  Profile │
├───────────────┬──────────────────────────────────────────────────────┤
│ FILTERS       │ 42 matches for "Backend Engineer · 5 yrs"  Sort: Fit ▾│
│ Location  [ ] │ ┌──────────────────────────────────────────────────┐ │
│ Company   [ ] │ │ Back-End Developer · Whitehaven Coal  ● Strong fit│ │
│ Role      [ ] │ │ Tbilisi · 5–15 yrs        ✓ 9 skills  ✗ 2 missing │ │
│ Experience ▭  │ │ [Python][Docker][AWS] … +6   ☆ Save   Compare □   │ │
│ Fit ≥ Good ▭  │ └──────────────────────────────────────────────────┘ │
│               │ ┌─ card ─┐ …                                         │
└───────────────┴──────────────────────────────────────────────────────┘
```

### Design system
- **Tokens:** neutral greys with one brand accent. Status colours are always paired with an icon or text, never colour alone. Light and dark themes, an 8 px spacing grid, Inter for text and JetBrains Mono for numbers.
- **Fit bands instead of raw numbers:** "Strong / Good / Partial / Weak", taken from each engine's score percentile over the corpus. The raw score is still shown on hover. This fixes problem 3.
- **Components:** JobCard, SkillChip (matched / missing / editable), FitBadge, ScoreBreakdown bar, FilterPanel, Drawer, EmptyState, Skeleton loaders, Toasts.
- **Quality bar:** WCAG AA contrast, full keyboard navigation, every page usable at 375 px wide, first page interactive in under 2 s.
- **Engine choice moves to Settings → Advanced**, defaulting to the best engine. Normal users never see it (problem 2).

---

## 3. New features (prioritised)

| Pri | Feature | What the user gets | Backend work |
|---|---|---|---|
| P0 | **Editable profile** | See every detected skill, add or remove skills, fix years of experience. Results update instantly | `/match` and `/rank` accept `skills_override` and `experience_years` |
| P0 | **Job explorer** | Search, filter (location, company, role, experience band, fit band), sort, paginate, open full job detail | `GET /jobs` (search and facets), `GET /jobs/{id}` |
| P0 | **Score breakdown** | "Why this score": skills, semantic similarity, experience fit, title fit | `/match` and `/rank` return `components{}` plus `fit_band` |
| P0 | **Calibrated fit bands** | Scores mean the same thing on every engine | Per-engine percentile table built in `build_artifacts` |
| P1 | **Skill-gap roadmap** | "Learn Kubernetes, AWS and CI/CD to qualify for 14 more jobs", from missing skills across your top N jobs | `POST /insights/gaps` |
| P1 | **What-if simulator** | Tick "I learned Kubernetes" and see your rank and fit change | Reuses `skills_override` |
| P1 | **Experience fit** | Flags "job wants 5–15 yrs, you have 3" | Parse the `experience` column into a min/max range |
| P1 | **Shortlist, compare and export** | Save jobs, compare up to 3 side by side, export a PDF or CSV report | None: kept in browser `localStorage`, in line with the no-storage privacy stance |
| P1 | **Highlighted job description** | Matched skills highlighted in the job text | `/jobs/{id}` returns skill character spans |
| P2 | **Resume health check** | Missing sections, no quantified achievements, too long, scanned PDF | `POST /resume/review` (rule-based) |
| P2 | **AI tailoring tips (optional)** | Suggested keywords and rewritten bullets for a chosen job | `POST /tailor`, behind an LLM API key env var; off by default. The UI warns that text is sent to a third party |
| P2 | **Admin dashboard** | Feedback stats, thumbs-up rate per engine, cache hit rate, benchmarks | `GET /admin/stats` (admin key). The current Streamlit page moves here |
| P2 | **Cleaner skill vocabulary** | Fewer odd ESCO labels in "missing" lists | Extend `skill_filters.json`; down-rank verbose ESCO phrases |
| P3 | **Real job ingestion** | A real, refreshable job market instead of 337 synthetic jobs | Adapter interface and a CSV/JSON importer, with dedupe and incremental index rebuild (overlaps M7) |

v2 ships P0 and P1. P2 is a fast follow. P3 is its own milestone, because it depends on choosing data sources (licensing).

---

## 4. Parallel delivery plan

The trick that lets five tracks run at once: **freeze the API contract first**. The frontend tracks then build against a mock server generated from the OpenAPI spec, so they never wait for the backend.

### Phase 0: Foundation (sequential, ~½ day, done by me in this session)
Everything else depends on this, so it runs first and alone:
1. **API contract:** add the new request/response models to `backend/src/api/models.py` with stub endpoints that return fixtures, then export `openapi.json`.
2. **Web scaffold:** `web/` with Vite, React, TypeScript, Tailwind, router, a typed API client generated from `openapi.json`, an MSW mock server fed by the fixtures, and ESLint, Vitest and Playwright set up.
3. **Design tokens and the base layout shell** (header, theme toggle, page frame), so every UI track uses the same look.
4. **File ownership map:** each track gets its own directories (below), so tracks never edit the same files.

### Phase 1: Five parallel tracks (each in its own git worktree and branch, ~3–5 days)

| Track | Owns (only these paths) | Delivers | Depends on |
|---|---|---|---|
| **A · Backend API** | `backend/src/**`, `backend/tests/**`, `backend/scripts/build_artifacts.py` | Real `/jobs` search and facets, `/jobs/{id}` with spans, score `components` and `fit_band`, percentile calibration, `skills_override`, experience parsing, `/insights/gaps`, `/resume/review`, `/admin/stats`; tests for each | Phase 0 contract only |
| **B · Resume & match UI** | `web/src/features/profile/**`, `web/src/features/match/**`, `web/src/pages/{Landing,Profile,Match}.tsx` | Upload and drag-drop, editable skill chips, experience editor, match page with ScoreBreakdown, samples picker | Phase 0 mocks |
| **C · Job explorer UI** | `web/src/features/jobs/**`, `web/src/features/shortlist/**`, `web/src/pages/{Jobs,JobDetail,Shortlist,Compare}.tsx` | Filter panel, job cards, sort, pagination, detail drawer with highlighted text, shortlist, compare, PDF/CSV export, feedback with lasting state | Phase 0 mocks |
| **D · Insights & admin UI** | `web/src/features/insights/**`, `web/src/features/admin/**`, `web/src/pages/{Insights,Admin}.tsx` | Skill-gap roadmap chart, what-if simulator, admin dashboard (feedback, metrics, benchmarks) | Phase 0 mocks |
| **E · Platform & quality** | `web/Dockerfile`, `docker-compose.yml`, `.github/workflows/**`, `run.ps1`, `run.sh`, `web/e2e/**`, `frontend/**` (Streamlit → admin-only) | nginx image serving the SPA and proxying `/api`; CI jobs for web lint, unit tests, build, Playwright e2e and Lighthouse budget (performance and accessibility ≥ 90); launcher starts the new web app | Phase 0 scaffold |

The P2 items (AI tailoring, vocabulary cleanup) can be a sixth track F (`backend/src/tailoring/**`, `web/src/features/tailor/**`) if you want them in v2.

**Why this is fast:** five tracks run at once, and no track waits on another. UI tracks use mocks, and the backend works to a frozen contract. Rough estimate: about 4–6 days of calendar time, against roughly 3 weeks done one after another.

**Rules for every track** (same as v1.2):
- Edit only the paths you own.
- Work in your own worktree branch.
- Run tests and lint before reporting.
- Commit as `ashhadhassan`, with no tool or AI attribution.
- Never push; I merge.

### Phase 2: Integration (sequential, ~1 day, me)
1. Merge A first (the real backend), then B, C and D, then E. Because ownership is disjoint, only lock files and the router index should conflict.
2. Turn off the MSW mocks and point the web app at the real API.
3. Run every test suite, the Playwright e2e flow (upload sample → edit skills → filter jobs → open detail → shortlist → export), the smoke test and the Lighthouse budget.
4. Check it by hand in the browser at desktop and mobile widths, in light and dark themes.
5. Update the README, screenshots and benchmarks; then open the v2 PR.

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| The contract changes mid-flight and breaks UI tracks | The contract is frozen at the end of Phase 0. Any change goes through me and is broadcast to all tracks |
| Fit bands hide meaningful differences | Raw score on hover; bands validated against the human-labelled set (Strong should mostly be "Good Fit") |
| Node toolchain added to a Python repo | Isolated in `web/`; Docker multi-stage build; `run.ps1` checks for Node 20+ and explains how to install it |
| Corpus is still small | Stated honestly in the UI ("337 distinct jobs, synthetic"); P3 ingestion milestone |
| An LLM feature leaks resume text | Off by default, explicit opt-in, no logging of prompts, documented |

---

## 5. Definition of done for v2
- A new user goes from landing page to a shortlisted job in under 60 seconds without reading docs.
- Every P0 and P1 feature has API tests and is covered by the e2e flow.
- Lighthouse performance and accessibility are ≥ 90; the app is usable at 375 px wide and in both themes.
- `run.ps1` / `run.sh` and `docker compose up` both start the full new app, and CI passes, including e2e.
- The benchmarks do not regress, and the fit bands are validated on the human-labelled split.
