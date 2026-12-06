# Utility Bill Decoder

Reads K-Electric, LESCO and IESCO electricity bills (scans, screenshots or photos), extracts the billing details as JSON (Level 1), and answers customer questions about the bill in plain English (Level 2). A Streamlit app wraps the same logic that generates the submission CSVs.

## Requirements

- Python 3.14 (tested with Python 3.14.6 on Windows 11; 3.12+ should work)
- One of: an Anthropic API key (or `ant auth login` credentials); an [OpenRouter](https://openrouter.ai) key (free `:free` models work for testing); or [Ollama](https://ollama.com) with a local vision model for free, offline use
- Exact dependency versions are pinned in `requirements.txt`

## Setup

From the `source/` folder:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Then open `.env` and set `ANTHROPIC_API_KEY`. Every variable the code reads is listed in `.env.example`.

### Testing with a free OpenRouter model

Set these in `.env`:

```
MODEL_PROVIDER=openrouter
MODEL_NAME=nvidia/nemotron-3.5-super-vl:free
OPENROUTER_API_KEY=...
```

Free OpenRouter keys allow about 50 requests a day to `:free` models (a full run of 10 test bills needs roughly 30-40), and free models are sometimes busy; the app waits and retries on rate limits. Any other OpenRouter vision model can be used through `MODEL_NAME`.

### Using a local model instead (Ollama)

No API key needed, but it's slower (minutes per bill on CPU) and less accurate than Claude:

```powershell
ollama pull qwen3-vl:8b-instruct
```

Then in `.env` set `MODEL_PROVIDER=ollama` and `MODEL_NAME=qwen3-vl:8b-instruct`. The submitted CSVs should be generated with the Anthropic provider.

Put the challenge data in `../data` (see `../data/README.md`): bills in `data/test/bills`, templates in `data/test/csv`.

## Run the app

There are two screens, both using the same code:

### Customer screen (for bill payers)

```powershell
streamlit run customer_app.py --server.port 8502
```

Opens at http://localhost:8502. A simple single page for real users, laid out for phones too: upload or photograph a bill, see the amount to pay and the due date (and the extra if paid late), units used against your monthly average, where the money goes (every charge and tax explained in English or Urdu), the usage history, and a chat box with suggested questions. No file paths, JSON or developer tools.

### Full app (decoding, comparing and generating the challenge CSVs)

```powershell
streamlit run app.py
```

The app opens at http://localhost:8501.

- **Decode a bill**: upload a PNG/JPG (or pick one from the data folder) to see the image, summary amounts, dates, readings, the charges and taxes tables with a plain-language explanation of every line (switch between English and Urdu in the sidebar), the consumption history chart, and the Level 1 JSON. Ask questions in the chat box or use the quick-question buttons.
- **Compare two bills**: pick two bills from the data folder to see units, charges, taxes, payable amounts, cost per unit and tax share side by side, with the differences.
- **Generate CSV results**: choose the bills and templates folders and press **Generate results** to write `level1.csv` and `level2.csv`, with download buttons.

## Demo

`../demo/demo.mp4` (2 min 32 s, narrated, captioned): a short animated intro, then the customer screen (uploading a bill, amount to pay and due date, late-payment cost, usage against the average, every charge and tax explained in English and Urdu, the tax share and usage history, and a question answered), then the full app (the Level 1 JSON, comparing two bills, and generating both CSVs), and an animated outro. The intro and outro are also in `../demo/intro.mp4` and `../demo/outro.mp4`.

## Results

The submitted `output/` CSVs were generated with the free OpenRouter model `nvidia/nemotron-3.5-super-vl:free` (no Anthropic key was available in time).

- Level 1, test bills: every field of all 10 bills compared by hand with the bill images: 178 of 180 fields correct (98.9%). The two misses are one misread digit on KESC_0003 (electricity duty 299.93 vs printed 299.83, and the tax total with it); the exact charges + taxes = current bill check flags this bill.
- Level 1, training bills: `eval_extraction.py` against the hand-read gold files: 66 of 69 checked fields correct (95.7%).
- Level 2: 120 answers, none empty; answers were spot-checked by recomputing their figures from the bills.

## Generate the CSV files (command line)

```powershell
python run_batch.py --bills ..\data\test\bills --templates ..\data\test\csv --out ..\output
```

This fills both templates in their original row order, writes `../output/level1.csv` and `../output/level2.csv`, then validates them (row counts, unchanged columns, no empty cells, valid one-line JSON with every key). Options: `--level1-only`, `--workers N`, `-v`.

Check existing outputs on their own:

```powershell
python validate_outputs.py --templates ..\data\test\csv --out ..\output
```

Results are cached in `source/.cache` (keyed by image hash, model and prompt version). Delete that folder, or set `USE_CACHE=false`, to force a fresh run.

## Measure extraction accuracy

`../data/gold/` holds hand-read Level 1 values for the five training bills (only fields that can be read with certainty; used only for scoring, never copied into the CSVs). Run:

```powershell
python eval_extraction.py --bills ..\data\train\bills --gold ..\data\gold
```

## Tests

```powershell
python -m pytest -q
```

The tests cover parsing rules, calculations, CSV quoting, the batch pipeline, the re-read fallback, the OpenRouter message conversion and the line explanations, with the model stubbed out, so they need no API key.

Lint and formatting use [ruff](https://docs.astral.sh/ruff/) (config in `ruff.toml`):

```powershell
pip install ruff==0.17.6
ruff check .
ruff format --check .
```

## How it works

```
image ─► preprocess ─► Claude (vision, JSON schema) ─► normalize ─► consistency checks
                                                                         │ problems?
                                                                         ▼
                                                     Claude re-reads the flagged fields (verify pass)
                                                                         │
                         level1.csv ◄── 18 official keys ◄── extended record (labels, history, extra values)
                                                                         │
                                                         facts computed in Python
                                                                         ▼
                        level2.csv ◄── Claude answers (+ calculator tool, + image) ◄── questions
```

1. **Preprocessing** (`preprocess.py`): fixes phone-photo rotation (EXIF), converts colour modes, scales very small or very large images, and rejects unreadable files with a clear message.
2. **Extraction** (`extract.py`, `prompts/extraction_system.md`, `schema.py`): one vision call with structured output, so the response always matches the JSON schema. The prompt contains all of the guide's extraction and classification rules. The schema asks for more than Level 1 needs (raw line labels, consumption history, printed percentages and rates) because Level 2 questions need them.
3. **Normalization** (`normalize.py`): parses amounts (`Rs. 19,964` → 19964, `38209CR` → -38209), dates and months, drops zero lines, makes subsidies negative, keeps the highest late-payment amount, and takes the provider from the file name prefix (`KESC_` → `KE`). A few layout rules then restore figures the model is known to miss, each of which is printed on the bill in a fixed way: a section subtotal returned as an extra line is dropped; on LESCO/IESCO bills a blank charges total becomes the printed "Net Electricity Charges" (charge lines after subsidy, with "Total FPA" printed beside it) and a blank arrears becomes 0 when the payable equals the current bill (+ FPA); KE payable amounts are whole rupees (17,296.50 is printed as 17,297).
4. **Checks and verify pass** (`validate.py`): readings vs units, line items vs printed totals, charges + taxes vs current bill (exact, to catch a misread digit), current bill + arrears (+ FPA) vs payable, a missing usage history, date order. Checks only flag; they never change printed values. If any check fails, the model is shown the problems and re-reads the bill once, with instructions not to "fix" the bill's own arithmetic. The re-read is kept only if it lines up at least as well as the first read; if the re-read fails, the first read is kept with its warnings.
5. **Facts** (`facts.py`): tax share, per-unit costs, late-payment difference, day counts, history average/min/max, change vs last month and same month last year, and a clearly labelled estimate, all computed in Python.
6. **Answers** (`answer.py`): all of a bill's questions go in one conversation with the extracted data, the facts, and the bill image. The model has a `calculate` tool (a safe arithmetic evaluator, `calculator.py`) for any other maths. Numbers in the answers are checked against the bill data, facts and calculator results; untraceable numbers are logged. Long digit runs (account/CNIC-like numbers) are masked.
7. **Batch** (`pipeline.py`, `run_batch.py`): bills run in parallel. A bill that can't be read still gets a complete JSON object of nulls and explanatory answers, so no cell is ever empty. A bad API key stops the run immediately.

## AI usage

| Category | Used |
|---|---|
| LLM in the solution | Default: Anthropic Claude Opus 5.5 (`claude-opus-5-5`) through the Anthropic Messages API (`anthropic` Python SDK): image input, structured JSON output, tool use (calculator), prompt caching, and server-side refusal fallback (`server-side-fallback-2026-07-01` beta). Model is configurable with `MODEL_NAME`. Optional for testing: free vision models on OpenRouter (default `nvidia/nemotron-3.5-super-vl:free`) through its OpenAI-compatible Chat Completions API, selected with `MODEL_PROVIDER=openrouter`; or Qwen3-VL 8B (`qwen3-vl:8b-instruct`) served locally by Ollama, selected with `MODEL_PROVIDER=ollama`. |
| OCR libraries | none |
| Other AI / cloud services | None in the solution (no invoice or receipt extraction services). For the demo video only: ElevenLabs text-to-speech for the voice-over. |
| AI coding tools used to write the code | Claude Code (desktop app) with Claude Opus 5.5. Prompts are in `../trajectory/`. |

## Key design decisions

- **The model reads, code calculates.** Vision extraction is where an LLM adds the most value; arithmetic is done in Python (facts, calculator tool) so numbers are exact and repeatable.
- **Structured outputs** remove JSON parsing failures; normalizers then enforce the guide's formatting rules deterministically.
- **Flag, don't fix.** Consistency checks trigger one targeted re-read, but printed values are never recalculated, because the guide scores values as printed.
- **Null over guessing.** The prompt and normalizers turn anything unreadable or covered into `null`.
- **Caching** makes re-runs cheap and the CSVs reproducible.

## Known limitations

- Extraction quality depends on image quality; heavily blurred or cropped bills may produce nulls.
- The provider layout hints in the extraction prompt are general and should be refined after studying the training bills.
- The numbers check on answers logs untraceable numbers but does not regenerate the answer.
- The OpenRouter path asks for the JSON schema in the prompt (free models rarely support structured outputs) and has no calculator tool, so its answers rely on the pre-calculated facts.
- The Ollama path has no structured-output guarantee when tools are offered, so answers fall back to a second JSON-only request; local models are also much less accurate at reading small print.
- Refusal fallback uses the API's `"default"` setting; on models without fallback support the request simply runs on the chosen model. Set `ENABLE_REFUSAL_FALLBACK=false` to send plain (non-beta) requests.
