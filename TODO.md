# Utility Bill Decoder — Build Plan & TODO

**Deadline:** Sunday 06/12/2026, 11:59 PM PKT (no late submissions)
**Deliverables:** `output/level1.csv` (10 rows), `output/level2.csv` (120 rows), working app, `source/README.md`, `source/.env.example`, LLM trajectory/prompts, optional `demo/demo.mp4` (≤ 3 min)

---

## 0. Key decisions (decide first, Friday)

- [ ] **Stack:** Python 3.12 + Streamlit (fastest path to a working UI; same Python package for CLI + app)
- [ ] **Model:** one vision-capable LLM for extraction (e.g. Claude Sonnet / Gemini 2.x / GPT-4.1). Pin the exact model name in `.env`
- [ ] **Architecture principle:** LLM *reads* the bill → strict JSON. **Code** does all math. LLM *phrases* Level 2 answers from pre-computed facts
- [ ] **No prohibited services** (no Azure prebuilt-invoice, Textract AnalyzeExpense, Mindee). Local OCR (Tesseract/PaddleOCR) optional only
- [ ] Decide: GitHub public repo vs ZIP (repo recommended — commit often, last commit before deadline counts)

---

## 1. Setup (Friday)

- [ ] Download from app-challenge.10pearls.com: `train/bills/*` (5), `test/bills/*` (10), `test/csv/level1.csv`, `test/csv/level2.csv`
- [ ] Create folder structure:
  ```
  App-challenge/
  ├── output/            level1.csv, level2.csv (generated)
  ├── source/
  │   ├── README.md
  │   ├── .env.example
  │   ├── requirements.txt   (pinned ==x.y.z)
  │   ├── billdecoder/       core package
  │   │   ├── config.py      env loading, model/provider
  │   │   ├── llm.py         provider client, retries, timeouts
  │   │   ├── preprocess.py  load/rotate/resize/enhance image
  │   │   ├── schema.py      pydantic models for Level 1 + extended fields
  │   │   ├── extract.py     Level 1 extraction
  │   │   ├── normalize.py   numbers, dates, CR→negative, nulls
  │   │   ├── facts.py       deterministic calculations for Level 2
  │   │   ├── answer.py      Level 2 answering
  │   │   ├── prompts/       all prompt templates (versioned text files)
  │   │   └── cache.py       cache extraction per bill (hash → JSON)
  │   ├── run_batch.py       CLI: folder of bills → both CSVs
  │   ├── app.py             Streamlit UI
  │   └── tests/
  ├── data/              train/, test/ (not committed if large)
  ├── trajectory/        LLM history, API prompts, coding-agent prompts
  └── demo/demo.mp4
  ```
- [ ] Python 3.12 venv, `git init`, `.gitignore` (`.env`, `.venv`, `__pycache__`, cache dir)
- [ ] Get API key, put in `.env`; create `.env.example` with placeholders
- [ ] Start logging prompts / coding-agent prompts into `trajectory/` from now on (required deliverable)

---

## 2. Study the data (Friday)

- [ ] Open all 5 training bills + 10 test bills; note per provider (KE / LESCO / IESCO):
  - [ ] Where tariff, sanctioned load, bill month, reading/issue/due dates appear
  - [ ] Charges section lines and how each maps to `energy | fixed | fpa | quarterly_adjustment | surcharge | meter_rent | subsidy | other`
  - [ ] Tax/government section lines → `gst | electricity_duty | income_tax | municipal_tax | other_tax`
  - [ ] Where totals, current bill, arrears, payable within/after due date sit; multiple late amounts (take highest)
  - [ ] Consumption history table (12 months), Urdu text, tilted scans, grey boxes
- [ ] Read all 12 questions in `level2.csv` — **design extended extraction around them** (history, percentages, rates, etc.)
- [ ] Hand-label 2–3 training bills (incl. KESC_0008 from the guide) as a gold set for regression checks — **for evaluation only, never used as output**

---

## 3. Level 1 — Extraction (Friday night → Saturday)

### 3.1 Schema
- [ ] Pydantic model with all 18 required fields (always present, `null` allowed)
- [ ] `charges[]` / `taxes[]` with enum-validated `type` and numeric `amount`
- [ ] **Extended (internal) fields** for Level 2, not written to level1.csv: consumption history `[{month, units, bill_amount?}]`, printed percentage splits, per-unit rates if printed, raw line labels, provider-specific extras
- [ ] Field-order-stable serializer for the CSV JSON (only the 18 official keys)

### 3.2 Image preprocessing
- [ ] Load PNG/JPG, EXIF orientation fix, deskew/rotate if tilted, upscale small images, convert to RGB
- [ ] Optional: send both full image and cropped/zoomed halves for small-text sections
- [ ] Reject unreadable/corrupt images with a clear error

### 3.3 Extraction prompt
- [ ] System prompt containing the full rules from guide §5.2–5.4 (as printed, no recalculation, commas removed, CR → negative, dates formats, null for grey-boxed/unreadable, no PII, section decides charge vs tax, skip 0/blank lines, keep duplicates, combined-tax-only → `[]` + total_taxes)
- [ ] Provider-specific hints (KE vs LESCO vs IESCO layouts, label synonyms: Sanc Load / S.Load / San Load, FPA/FCA, QTA, PHL, KMC/MUCT, TV fee, ED)
- [ ] Few-shot: KESC_0008 example JSON from the guide
- [ ] Force JSON output (tool-use / JSON mode / response schema), temperature 0
- [ ] Ask model to also return raw labels per line (for audit + UI explanations)

### 3.4 Post-processing & validation (code)
- [ ] Normalize numbers (strip "Rs.", commas, "CR" → negative), dates → `YYYY-MM-DD` / `YYYY-MM`
- [ ] Provider from filename prefix as cross-check (`KESC_` → `KE`)
- [ ] Consistency checks (flag, don't overwrite printed values):
  - [ ] `current_reading − previous_reading ≈ units_consumed` (watch multipliers / meter changes)
  - [ ] `sum(charges) ≈ total_charges`, `sum(taxes) ≈ total_taxes`
  - [ ] `current_bill + arrears ≈ payable_within_due_date`
  - [ ] `payable_after_due_date ≥ payable_within_due_date`
  - [ ] dates ordered: reading ≤ issue ≤ due
- [ ] If checks fail → one targeted re-ask to the model ("re-read field X, here is the conflict") or a second-pass self-verify; else keep printed value
- [ ] PII scrub: assert no names/CNIC/account/reference/meter numbers leaked
- [ ] Cache extraction result per image hash (saves cost, makes re-runs deterministic)

### 3.5 Evaluate
- [ ] Script comparing output vs gold labels on training bills, per-field accuracy
- [ ] Iterate on prompt until training-bill accuracy is high; inspect every test bill output by eye (compare to image — do **not** hand-edit CSVs)

---

## 4. Level 2 — Answers (Saturday)

### 4.1 Deterministic facts layer (`facts.py`)
- [ ] From extracted JSON compute: tax share %, charge share %, each line's share, units diff vs previous month / same month last year, avg/min/max of history, count of months above threshold (with & without current month), effective cost per unit (`current_bill / units`, energy-only per unit), late-payment penalty (`after − within`), days between dates, arrears impact, simple next-month estimate (e.g. avg of history × effective rate) **labelled as estimate**
- [ ] Unit tests for every calculation (KESC_0008 sample answers from guide §6.2 as tests)

### 4.2 Question handling
- [ ] Map each of the 12 known questions (Q1–Q12) to the needed facts; keep a generic fallback path for free-form app questions
- [ ] Optionally: LLM classifies a free-form question → which calculation tool(s) to call (tool-use / function calling), code executes, LLM phrases answer
- [ ] Answer prompt rules (guide §6.1): use only bill data + computed facts, exact numbers with PKR formatting, state estimates + method, state interpretation if ambiguous (or answer both), say clearly when the bill doesn't show a value, English only, no PII, no outside tariff info
- [ ] Post-check: every number in the answer exists in the facts (regex scan), otherwise regenerate
- [ ] Never leave an answer empty — fall back to "The bill does not show …" message

---

## 5. Batch runner — generate CSVs (Saturday)

- [ ] `python run_batch.py --bills <folder> --level1 <template> --level2 <template> --out output/`
- [ ] Read templates with `csv` module; keep column names, row order, `bill_id`, `question_id`, `question` untouched
- [ ] Resolve `bill_id` → `.png` or `.jpg`
- [ ] Write JSON as one line (`json.dumps(..., separators=(",", ":"), ensure_ascii=False)`); csv writer handles quote doubling
- [ ] UTF-8, `QUOTE_MINIMAL` or `QUOTE_ALL`
- [ ] Retries with backoff, per-bill error isolation, progress logging, concurrency limit
- [ ] Final validator script: 10 rows / 120 rows, order matches template, no empty cells, every JSON parses and has all 18 keys with right types

---

## 6. The app — Streamlit (Saturday → Sunday morning)

### Required (§7.1)
- [ ] Upload bill (png/jpg) **or** pick a sample from the bills folder; show image
- [ ] Show Level 1 details: summary cards (provider, tariff, month, payable within/after due date, due date), dates, readings + units, charges table, taxes table, totals, arrears; validation warnings shown
- [ ] Raw JSON expander + download button
- [ ] Question box → Level 2-style answer (same `answer.py` logic), plus quick-pick buttons for the 12 standard questions; chat history
- [ ] "Generate results" page/button: choose bills folder + templates → runs batch → progress bar → download level1.csv / level2.csv
- [ ] Clear error handling: missing/invalid API key, unreadable/unsupported image, model timeout/rate limit/error, invalid JSON from model, missing template

### Stretch (§7.2) — only after required items are done
- [ ] Plain-language explanation per line item (English + Urdu toggle)
- [ ] Consumption history chart (bar chart, current month highlighted)
- [ ] Compare two bills side by side
- [ ] Mobile-friendly layout
- [ ] Deploy to Streamlit Community Cloud / HF Spaces, link in README (use secrets, not committed keys)

---

## 7. Quality & tests (Sunday)

- [ ] Unit tests: normalizers (dates, CR, commas), facts calculations, CSV writer quoting
- [ ] Integration test: run on training bills, compare to gold labels
- [ ] Lint/format (ruff), type hints, docstrings on public functions
- [ ] Remove dead code, debug prints; consistent logging

---

## 8. Final run & submission package (Sunday)

- [ ] Clear cache → full fresh run on 10 test bills → `output/level1.csv`, `output/level2.csv`
- [ ] Run validator; spot-check every bill's JSON against its image and read all 120 answers
- [ ] **README.md** (`source/`):
  - [ ] Runtime (Python 3.12), install: `pip install -r requirements.txt` (pinned versions)
  - [ ] Exact command to start app: `streamlit run app.py`
  - [ ] Exact command to generate CSVs
  - [ ] AI usage: models/APIs used in solution, OCR (or "none"), AI coding tools used (Claude Code, etc.) — must match code
  - [ ] Key design decisions (LLM reads, code calculates; validation loop; caching) and known limitations
  - [ ] Public URL if deployed
- [ ] **.env.example**: every env var the code reads (`MODEL_PROVIDER`, `MODEL_NAME`, `API_KEY`, timeouts, etc.), placeholders for keys
- [ ] **Trajectory** folder: LLM interaction history, API prompt files, coding-agent prompts
- [ ] **Demo video** (≤ 3 min, readable): start app → upload bill (image visible) → extracted details → a few Q&A → generate both CSVs
- [ ] Security sweep: no `.env`, no real keys in git history, no `node_modules`/venv/cache in ZIP
- [ ] Fresh-clone test: follow README exactly on a clean venv; app starts and batch runs
- [ ] Push to public repo (or build ZIP and open it to verify folders) → submit at app-challenge.10pearls.com/submit **well before 11:59 PM PKT**

---

## Suggested timeline

| When | Focus |
|---|---|
| Fri evening | Setup, download data, study bills + 12 questions, schema, first extraction prompt |
| Sat morning | Extraction validation loop, eval on training bills, batch runner + Level 1 CSV |
| Sat afternoon | Facts layer + Level 2 answering, Level 2 CSV |
| Sat night | Streamlit app (required features), error handling |
| Sun morning | Tests, stretch goals (chart, explanations), README, .env.example |
| Sun afternoon | Final fresh run, validation, trajectory, demo video |
| Sun evening | Fresh-clone test, push/ZIP, **submit early**, resubmit if improved |

## Final checklist (from guide §9.1)
- [ ] Both CSVs generated by code, valid, no empty `json`/`answer` cells
- [ ] level1.csv = 10 rows, level2.csv = 120 rows, original order
- [ ] App starts from README commands and covers the required flow
- [ ] README has setup, run commands, AI usage section
- [ ] `.env.example` included; no real keys / `.env`
- [ ] LLM trajectory, API prompts, coding-agent prompts included
- [ ] Repo public (or ZIP checked)
- [ ] Demo plays, ≤ 3 min
- [ ] Submitted before Sunday 11:59 PM PKT
