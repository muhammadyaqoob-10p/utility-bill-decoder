# Coding-agent prompts

Tool: Claude Code (desktop app), model Claude Opus 5.5.

## 2026-12-04 (Friday)

1. **Prompt:** Pasted the full "10P App Challenge — Challenge 001 Participant Guide" and asked: "read this and create complete todo list plan for this app".
   **Result:** `TODO.md`, a phased plan covering setup, Level 1 extraction, Level 2 answers, batch CSV generation, the Streamlit app, testing, submission and a timeline.

2. **Prompt:** "Yes, scaffold it"
   **Result:** Project skeleton: `source/billdecoder` package (config, image preprocessing, extraction schema and prompts, normalizers, consistency checks, verify pass, facts, calculator tool, answering, CSV I/O, pipeline), `run_batch.py`, `validate_outputs.py`, `eval_extraction.py`, Streamlit `app.py`, unit tests, README, `.env.example`.

3. **Prompt:** "Commit the working tree changes with a sensible message." / "give me repo url" / "from which account you push repo ?" / "i login in chrom check it" / "yes create and push it"
   **Result:** First commit; public GitHub repo `utility-bill-decoder` created from the signed-in account and `master` pushed.

4. **Prompt:** "run this app" / "Done, test a bill" / "Added them now" / "Upload in the app"
   **Result:** Streamlit app started; found no API key or data yet; fixed a crash when no credentials exist and a tab-rendering bug (`st.stop()` hid the batch tab).

## 2026-12-05 (Saturday)

5. **Prompt:** "for now use ollama api i will add key later" / "it will work for image qwen3-vl:8b?"
   **Result:** Added an Ollama provider (local vision model) alongside Anthropic, with clear errors for a missing model or server, and tightened the answer prompt after the local model copied example numbers.

6. **Prompt:** "downloaded test bills" / "show me model progress"
   **Result:** First real bill run timed out. Diagnosis: the `qwen3-vl:8b` tag is a thinking build that ignores `think=false` and never produces an answer. Switched the default to `qwen3-vl:8b-instruct`, added a clear error for thinking-only replies, stopped retrying after timeouts, capped output length.

7. **Prompt:** "search on web any company giveing free API token for free just testing" / "can you check this api ki" (OpenRouter key) / "Yes, add it"
   **Result:** Compared free vision-model APIs; verified the OpenRouter key (free tier, 50 requests/day); added an `openrouter` provider (OpenAI-compatible chat API, rate-limit retries); end-to-end test on training bill LESCO_0006 gave 18/18 correct fields and 12/12 correct answers.

8. **Prompt:** "genrate csv for all bills" / "as per our plan our development is complete and we are on which level?" / "do optional and tell me is it ready for submittion or not?"
   **Result:** Batch run on the 10 test bills; fixed a bug where a failed re-read discarded a good first read; added ruff lint/format config, plain-language line-item explanations with an Urdu toggle, a "Compare two bills" tab, hand-labelled gold files for the training bills and an accuracy run, CSV validation and a readiness review.

9. **Prompt:** "training of agents is completed or not?" / "check accuracy on all bills and tell me on code level is it ready for submission?" / "did you check accuracy for all bills?" / "let me inform when all done"
   **Result:** Explained that nothing is trained (prompted vision model + code; training bills are for evaluation). Compared every extracted test bill with its image by hand (94.4% of fields right before fixes); added layout repair rules (subtotal line, LESCO/IESCO net charges and arrears, KE whole-rupee payables), an exact charges + taxes = current bill check and a missing-history check that trigger a re-read; rebuilt level1.csv from cache (98.8% of fields right on the 9 bills read). Kept bill images out of git. The free OpenRouter quota (50/day) ran out before LESCO_0008 and some answers.

## 2026-12-06 (Sunday)

10. **Prompt:** "what is remaing ?" / "okay start step by step so we will submit it before time" / "olny video task is remainig any other thing?"
    **Result:** Final batch run after the daily quota reset: all 10 test bills read, 120 answers, outputs validated; LESCO_0008 checked against its image (18/18). Training-bill eval: 95.7%.

11. **Prompt:** "can you do this demo video for me?" / "can we add voice over in video" / "Closed, go ahead"
    **Result:** Scripted a demo recording with Playwright driving the installed Edge browser (on-screen captions, model waits cut out), narrated with the built-in Windows text-to-speech voice and mixed with ffmpeg into `demo/demo.mp4` (2:48). README updated with the demo and measured accuracy.

12. **Prompt:** "do one more thing make one screen for end user so where real user come upload his bill get information and ask questions"
    **Result:** Added `customer_app.py`, a single-page customer screen (upload or camera photo, amount due and due date, late-payment difference, usage vs average, where the money goes with English/Urdu explanations, usage chart in month order, suggested-question pills and chat), checked on desktop and phone widths with automated screenshots; hid Streamlit's developer menu.

13. **Prompt:** "now use designer agent to make its UI human design"
    **Result:** Delegated a visual redesign of `customer_app.py` to a UI-designer subagent (warm cream and deep-green palette, serif headings, step cues, photo tips before upload, receipt-style amount card with due-date pill and late-payment note, metric tiles, charges-vs-taxes split bar); all data logic unchanged. Reviewed its desktop and phone screenshots, removed heading anchor icons, and re-tested a question end to end.

14. **Prompt:** (shared a reference dashboard image) "make UI like tis" / earlier redesign kept uncommitted ("Not now")
    **Result:** Sent the reference to the UI-designer subagent, which restyled `customer_app.py` in that style: sky-blue gradient, frosted rounded cards, one blue accent, sidebar with step navigation and language toggle, KPI cards (your bill, amount to pay with late-payment difference, units used with trend and sparkline), a list-style table of charges and taxes with type pills, money-split and usage cards, and a question card. Reviewed desktop (1280/900) and phone (390) screenshots and re-tested a question.

15. **Prompt:** "now make complete video along with end user screen with voice"
    **Result:** Wrote a tighter 12-line narration covering both screens, generated it with Windows text-to-speech, recorded one continuous Playwright walkthrough (customer screen on port 8502, then the full app on 8501) with captions, cut the one model wait, and mixed the voice in with ffmpeg: `demo/demo.mp4`, 2:20. Checked frames and audio levels across the whole video.

16. **Prompt:** (shared an ElevenLabs-voiced version of the demo) "i have updated video voice hover now i want to use claude motion and create starting and ending animation which i can add this video" / "join and then we will commit"
    **Result:** A motion-director subagent built a 5.6 s intro and a 6.4 s outro in the app's style (HTML/CSS animation rendered frame by frame with Playwright, encoded with ffmpeg to match the video: 1440x1080, 30 fps, silent stereo AAC). Checked their frames and stream specs, joined intro + the ElevenLabs video + outro into `demo/demo.mp4` (2:36) and checked the joins and voice levels. README AI-usage table now discloses ElevenLabs for the demo voice-over.

17. **Prompt:** "also remove elevenlab watermark"
    **Result:** Measured the corner mark (inside the black letterbox bar) and the end logo card (from 140 s); covered the mark with a black box, cut the video at 140 s (voice ends ~128 s, audio padded to keep the outro in sync) and re-joined intro + video + outro: `demo/demo.mp4`, 2:32. Verified the corner stays black throughout and the voice is intact. The README keeps the ElevenLabs credit.

<!-- Add each further prompt below, in order. -->
