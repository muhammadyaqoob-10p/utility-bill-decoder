# Coding-agent prompts

Tool: Claude Code (desktop app), model Claude Opus 5.5.

## 2026-12-04 (Friday)

1. **Prompt:** Pasted the full "10P App Challenge — Challenge 001 Participant Guide" and asked: "read this and create complete todo list plan for this app".
   **Result:** `TODO.md`, a phased plan covering setup, Level 1 extraction, Level 2 answers, batch CSV generation, the Streamlit app, testing, submission and a timeline.

2. **Prompt:** "Yes, scaffold it"
   **Result:** Project skeleton: `source/billdecoder` package (config, image preprocessing, extraction schema and prompts, normalizers, consistency checks, verify pass, facts, calculator tool, answering, CSV I/O, pipeline), `run_batch.py`, `validate_outputs.py`, `eval_extraction.py`, Streamlit `app.py`, unit tests, README, `.env.example`.

<!-- Add each further prompt below, in order. -->
