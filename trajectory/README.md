# LLM trajectory, prompts and coding-agent prompts

The challenge asks for three things (guide section 8.4). They live here:

| What | Where |
|---|---|
| AI API prompts used by the solution | `source/billdecoder/prompts/*.md` (system prompts and the verify prompt), plus the JSON schema in `source/billdecoder/schema.py` and the calculator tool in `source/billdecoder/calculator.py` |
| Coding-agent prompts (what I asked Claude Code to do) | `coding_agent_prompts.md` in this folder |
| LLM interaction history | Export the Claude Code session transcript into this folder before submitting (`transcripts/`) |

Keep `coding_agent_prompts.md` up to date as you work: paste each prompt you give the coding assistant, in order, with the date and a one-line note on what came out of it.
