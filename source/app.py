"""Utility Bill Decoder - Streamlit app.

streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from billdecoder.answer import answer_questions
from billdecoder.config import PROJECT_DIR, settings
from billdecoder.csv_io import json_cell
from billdecoder.errors import BillDecoderError, ConfigError
from billdecoder.explain import LANGUAGES, explain_items
from billdecoder.extract import extract_bill
from billdecoder.facts import compute_facts
from billdecoder.normalize import month_label, provider_from_bill_id
from billdecoder.pipeline import BillResult, generate_outputs
from billdecoder.preprocess import SUPPORTED_SUFFIXES, prepare_image

st.set_page_config(page_title="Utility Bill Decoder", page_icon="⚡", layout="wide")

DATA_DIR = PROJECT_DIR / "data"
SAMPLE_DIRS = [DATA_DIR / "train" / "bills", DATA_DIR / "test" / "bills"]
QUICK_QUESTIONS = [
    "Why is my bill this amount?",
    "How much of my bill is taxes?",
    "How much extra will I pay if I pay late?",
    "How does this month's usage compare with my history?",
    "What is my average cost per unit?",
]


def money(value) -> str:
    return "—" if value is None else f"PKR {value:,.2f}".replace(".00", "")


def show(value, suffix: str = "") -> str:
    return "—" if value is None else f"{value:,}{suffix}" if isinstance(value, (int, float)) else str(value)


@st.cache_data(show_spinner=False)
def run_extraction(raw: bytes, bill_id: str):
    image = prepare_image(raw)
    extraction = extract_bill(image, bill_id)
    return extraction.data, [str(i) for i in extraction.issues], extraction.level1


def sample_files() -> list[Path]:
    files: list[Path] = []
    for folder in SAMPLE_DIRS:
        if folder.exists():
            files += sorted(p for p in folder.iterdir() if p.suffix.lower() in SUPPORTED_SUFFIXES)
    return files


def ollama_status() -> tuple[bool, str]:
    """(ready, message) for the local Ollama server and model."""
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(settings.ollama_host.rstrip("/") + "/api/tags", timeout=3) as r:
            names = {m["name"] for m in json.load(r).get("models", [])}
    except OSError:
        return False, f"Can't reach Ollama at {settings.ollama_host}. Start the Ollama app."
    wanted = settings.model_name if ":" in settings.model_name else settings.model_name + ":latest"
    if wanted not in names:
        return False, f"Model `{settings.model_name}` isn't installed. Run `ollama pull {settings.model_name}`."
    return True, "Local model ready. Reading a bill can take a few minutes on CPU."


def credentials_banner() -> None:
    if settings.model_provider == "ollama":
        ready, message = ollama_status()
        (st.info if ready else st.error)(message)
        return
    if settings.model_provider == "openrouter":
        if settings.openrouter_api_key:
            st.info("OpenRouter key found. Free models allow about 50 requests a day; a bill takes 1-3 minutes.")
        else:
            st.error("No OPENROUTER_API_KEY found in source/.env. Add it and restart the app.")
        return
    if settings.model_provider != "anthropic":
        st.error(
            f"MODEL_PROVIDER '{settings.model_provider}' isn't supported. "
            "Use anthropic, openrouter or ollama in source/.env."
        )
        st.stop()
    if not settings.api_key:
        st.warning(
            "No ANTHROPIC_API_KEY found in source/.env. The app will try `ant auth login` credentials; "
            "if that fails, add your key (see .env.example) and restart."
        )


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("⚡ Bill Decoder")
    st.caption("K-Electric · LESCO · IESCO")
    st.write(f"Provider: `{settings.model_provider}` · model: `{settings.model_name}`")
    if settings.model_provider == "anthropic":
        st.write(f"Extraction effort: `{settings.extraction_effort}` · answer effort: `{settings.answer_effort}`")
    credentials_banner()
    st.divider()
    language = st.radio("Line item explanations", LANGUAGES, horizontal=True)


# ---------------------------------------------------------------- decode tab
def render_decode() -> None:
    left, right = st.columns([2, 3], gap="large")
    with left:
        uploaded = st.file_uploader("Upload a bill image", type=["png", "jpg", "jpeg"])
        samples = sample_files()
        sample = None
        if samples:
            sample = st.selectbox(
                "…or pick a bill from the data folder",
                [None] + samples,
                format_func=lambda p: "—" if p is None else f"{p.parent.parent.name}/{p.name}",
            )
        if uploaded is not None:
            raw, name = uploaded.getvalue(), Path(uploaded.name).stem
        elif sample is not None:
            raw, name = sample.read_bytes(), sample.stem
        else:
            raw, name = None, None

        if raw:
            st.image(raw, caption=name, width="stretch")

    with right:
        if not raw:
            st.info("Upload a K-Electric, LESCO or IESCO bill (PNG or JPG) to see its details.")
            return
        try:
            with st.spinner("Reading the bill…"):
                data, issues, level1 = run_extraction(raw, name)
        except ConfigError as exc:
            st.error(f"Configuration problem: {exc}")
            return
        except BillDecoderError as exc:
            st.error(f"Couldn't read this bill: {exc}")
            return

        provider = data.get("provider") or provider_from_bill_id(name) or "Unknown provider"
        st.subheader(f"{provider} · {month_label(data.get('bill_month'))}")
        # Two rows of two cards stay readable on narrow screens and phones.
        c1, c2 = st.columns(2)
        c3, c4 = st.columns(2)
        c1.metric("Payable by due date", money(data.get("payable_within_due_date")))
        c2.metric("Payable after due date", money(data.get("payable_after_due_date")))
        c3.metric("Current bill", money(data.get("current_bill")))
        c4.metric("Units used", show(data.get("units_consumed")))

        if issues:
            with st.expander(f"⚠️ {len(issues)} consistency check(s) to review", expanded=False):
                st.caption("Values are shown as printed. These checks flag places where the numbers don't line up.")
                for issue in issues:
                    st.write("•", issue)

        d1, d2 = st.columns(2)
        with d1:
            st.markdown("**Account & dates**")
            st.table(
                pd.DataFrame(
                    [
                        ("Tariff", show(data.get("tariff"))),
                        ("Sanctioned load", show(data.get("sanctioned_load_kw"), " kW")),
                        ("Reading date", show(data.get("reading_date"))),
                        ("Issue date", show(data.get("issue_date"))),
                        ("Due date", show(data.get("due_date"))),
                    ],
                    columns=["Field", "Value"],
                ).set_index("Field")
            )
        with d2:
            st.markdown("**Meter & totals**")
            st.table(
                pd.DataFrame(
                    [
                        ("Previous reading", show(data.get("previous_reading"))),
                        ("Current reading", show(data.get("current_reading"))),
                        ("Total charges", money(data.get("total_charges"))),
                        ("Total taxes", money(data.get("total_taxes"))),
                        ("Arrears", money(data.get("arrears"))),
                    ],
                    columns=["Field", "Value"],
                ).set_index("Field")
            )

        for key, title in (("charges", "Charges"), ("taxes", "Taxes & government charges")):
            st.markdown(f"**{title}**")
            items = data.get(key) or []
            if items:
                rows = explain_items(items, language)
                for row in rows:
                    row["Amount (PKR)"] = money(row["Amount (PKR)"]).removeprefix("PKR ")
                st.table(pd.DataFrame(rows).set_index("Line"))
            else:
                total = data.get("total_charges" if key == "charges" else "total_taxes")
                combined = f" The bill shows one combined amount: {money(total)}." if total else ""
                st.caption("No separate lines printed." + combined)

        history = data.get("consumption_history") or []
        if any(h.get("units") is not None for h in history):
            st.markdown("**Consumption history**")
            frame = pd.DataFrame(
                [{"Month": h["month"], "Units": h["units"]} for h in history if h.get("units") is not None]
            ).set_index("Month")
            st.bar_chart(frame)

        with st.expander("Level 1 JSON"):
            st.json(level1)
            st.download_button("Download JSON", json_cell(level1), file_name=f"{name}.json", mime="application/json")

        # ------------------------------------------------------------ Q&A
        st.divider()
        st.subheader("Ask about this bill")
        history_key = f"qa::{name}"
        st.session_state.setdefault(history_key, [])
        quick_cols = st.columns(len(QUICK_QUESTIONS))
        clicked = None
        for col, q in zip(quick_cols, QUICK_QUESTIONS, strict=True):
            if col.button(q, width="stretch"):
                clicked = q
        typed = st.chat_input("Type a question about this bill")
        question = typed or clicked

        for past_q, past_a in st.session_state[history_key]:
            st.chat_message("user").write(past_q)
            st.chat_message("assistant").write(past_a)

        if question:
            st.chat_message("user").write(question)
            with st.chat_message("assistant"):
                try:
                    with st.spinner("Working it out…"):
                        image = prepare_image(raw)
                        facts = compute_facts(data)
                        reply = answer_questions(data, facts, [("Q", question)], image)[0].answer
                except BillDecoderError as exc:
                    reply = f"Sorry, something went wrong: {exc}"
                st.write(reply)
            st.session_state[history_key].append((question, reply))


# ---------------------------------------------------------------- compare tab
COMPARE_ROWS = [
    ("Provider", "provider", show),
    ("Bill month", "bill_month", month_label),
    ("Tariff", "tariff", show),
    ("Units used", "units_consumed", show),
    ("Total charges", "total_charges", money),
    ("Total taxes", "total_taxes", money),
    ("Current bill", "current_bill", money),
    ("Arrears", "arrears", money),
    ("Payable by due date", "payable_within_due_date", money),
    ("Payable after due date", "payable_after_due_date", money),
]
COMPARE_FACTS = [
    ("Current bill per unit", "current_bill_per_unit", money),
    ("Taxes as % of current bill", "tax_share_of_current_bill_pct", lambda v: show(v, "%")),
    ("Extra if paid late", "late_payment_extra", money),
    ("Average units, history", "history_average_units", show),
]


def render_compare() -> None:
    st.write("Pick two bills to see them side by side. Each bill is read once and then cached.")
    samples = sample_files()
    if len(samples) < 2:
        st.info("Put at least two bills in the data folder (data/train/bills or data/test/bills) to compare them.")
        return
    label = lambda p: f"{p.parent.parent.name}/{p.name}"  # noqa: E731
    c1, c2 = st.columns(2)
    first = c1.selectbox("First bill", samples, index=0, format_func=label, key="cmp_a")
    second = c2.selectbox("Second bill", samples, index=1, format_func=label, key="cmp_b")
    if first == second:
        st.warning("Pick two different bills.")
        return
    if not st.button("Compare", type="primary"):
        return

    bills = []
    for path in (first, second):
        try:
            with st.spinner(f"Reading {path.name}…"):
                data, _, _ = run_extraction(path.read_bytes(), path.stem)
        except BillDecoderError as exc:
            st.error(f"Couldn't read {path.name}: {exc}")
            return
        bills.append((path.stem, data, compute_facts(data)))

    (name_a, data_a, facts_a), (name_b, data_b, facts_b) = bills
    rows = []
    for title, key, fmt in COMPARE_ROWS:
        a, b = data_a.get(key), data_b.get(key)
        diff = money(b - a) if fmt is money and None not in (a, b) else ""
        if key == "units_consumed" and None not in (a, b):
            diff = f"{b - a:+,}"
        rows.append((title, fmt(a), fmt(b), diff))
    for title, key, fmt in COMPARE_FACTS:
        rows.append((title, fmt(facts_a.get(key)), fmt(facts_b.get(key)), ""))
    st.table(pd.DataFrame(rows, columns=["", name_a, name_b, "Difference (2nd − 1st)"]).set_index(""))

    i1, i2 = st.columns(2)
    for col, path in ((i1, first), (i2, second)):
        col.image(path.read_bytes(), caption=path.stem, width="stretch")


# ---------------------------------------------------------------- batch tab
def render_batch() -> None:
    st.write("Run the solution on a folder of bills and fill the challenge CSV templates.")
    bills_dir = Path(st.text_input("Bills folder", str(DATA_DIR / "test" / "bills")))
    templates_dir = Path(st.text_input("Templates folder (level1.csv, level2.csv)", str(DATA_DIR / "test" / "csv")))
    out_dir = Path(st.text_input("Output folder", str(PROJECT_DIR / "output")))
    with_level2 = st.checkbox("Answer the Level 2 questions too", value=True)

    if st.button("Generate results", type="primary"):
        missing = [p for p in (bills_dir, templates_dir / "level1.csv") if not p.exists()]
        if with_level2 and not (templates_dir / "level2.csv").exists():
            missing.append(templates_dir / "level2.csv")
        if missing:
            st.error("Not found: " + ", ".join(map(str, missing)))
        else:
            bar = st.progress(0.0, text="Starting…")
            log_box = st.empty()
            lines: list[str] = []

            def progress(done: int, total: int, res: BillResult) -> None:
                status = "❌ " + res.error if res.error else "✅"
                if res.extraction and res.extraction.issues:
                    status += f" ({len(res.extraction.issues)} check warning(s))"
                lines.append(f"{res.bill_id}: {status}")
                bar.progress(done / total, text=f"{done}/{total} bills")
                log_box.code("\n".join(lines))

            try:
                results = generate_outputs(
                    bills_dir,
                    templates_dir / "level1.csv",
                    templates_dir / "level2.csv" if with_level2 else None,
                    out_dir,
                    progress=progress,
                )
            except ConfigError as exc:
                st.error(f"Configuration problem: {exc}")
            except (OSError, ValueError, KeyError) as exc:
                st.error(f"Couldn't process the templates: {exc}")
            else:
                failed = [r for r in results if r.error]
                (st.warning if failed else st.success)(
                    f"Done: {len(results) - len(failed)}/{len(results)} bills read. Files written to {out_dir}."
                )
                for fname in ("level1.csv", "level2.csv") if with_level2 else ("level1.csv",):
                    path = out_dir / fname
                    if path.exists():
                        st.download_button(f"Download {fname}", path.read_bytes(), file_name=fname, mime="text/csv")


tab_decode, tab_compare, tab_batch = st.tabs(["Decode a bill", "Compare two bills", "Generate CSV results"])
with tab_decode:
    render_decode()
with tab_compare:
    render_compare()
with tab_batch:
    render_batch()
