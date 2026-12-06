"""Utility Bill Decoder - customer screen.

A simple, single-page app for bill payers: upload (or photograph) your bill, see what you owe
and why, and ask questions in plain language. No developer tools, file paths or JSON.

    streamlit run customer_app.py
"""

from __future__ import annotations

from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

from billdecoder.answer import answer_questions
from billdecoder.errors import BillDecoderError, ConfigError
from billdecoder.explain import LANGUAGES, explain_items
from billdecoder.extract import extract_bill
from billdecoder.facts import compute_facts
from billdecoder.normalize import month_label, provider_from_bill_id
from billdecoder.preprocess import prepare_image

st.set_page_config(page_title="Understand your electricity bill", page_icon="⚡", layout="centered")

PROVIDER_NAMES = {"KE": "K-Electric", "LESCO": "LESCO", "IESCO": "IESCO"}
SUGGESTED = [
    "Why is my bill this amount?",
    "How much of my bill is taxes?",
    "What happens if I pay late?",
    "Am I using more electricity than usual?",
    "How can I estimate next month's bill?",
]

st.markdown(
    """
    <style>
      .bill-hero {background:#0f766e;color:#fff;border-radius:16px;padding:22px 26px;margin:6px 0 14px}
      .bill-hero .label {font-size:15px;opacity:.9}
      .bill-hero .amount {font-size:40px;font-weight:700;line-height:1.15;margin:2px 0}
      .bill-hero .due {font-size:17px}
      .bill-hero .late {font-size:14px;opacity:.9;margin-top:8px}
      .muted {color:#6b7280;font-size:14px}
    </style>
    """,
    unsafe_allow_html=True,
)


def money(value) -> str:
    if value is None:
        return "—"
    return f"PKR {value:,.2f}".replace(".00", "")


def nice_date(value: str | None) -> str:
    if not value:
        return "—"
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d %B %Y").lstrip("0")
    except ValueError:
        return value


@st.cache_data(show_spinner=False)
def read_bill(raw: bytes, name: str):
    extraction = extract_bill(prepare_image(raw), name)
    return extraction.data, len(extraction.issues)


# ---------------------------------------------------------------- header
top_left, top_right = st.columns([3, 1])
with top_left:
    st.title("⚡ Understand your bill")
    st.caption("K-Electric · LESCO · IESCO electricity bills")
with top_right:
    language = st.radio("Explanations", LANGUAGES, horizontal=False, label_visibility="collapsed")

st.write(
    "Upload a clear photo or screenshot of your electricity bill. "
    "We'll show what you owe, why, and answer your questions."
)

source = st.radio("How would you like to add your bill?", ["Upload a file", "Take a photo"], horizontal=True)
if source == "Upload a file":
    uploaded = st.file_uploader("Your bill (PNG or JPG)", type=["png", "jpg", "jpeg"])
else:
    uploaded = st.camera_input("Point your camera at the whole bill")

st.markdown(
    '<p class="muted">🔒 Your bill image is sent to an AI service only to read it. Names, addresses, account, '
    "reference and meter numbers are never shown in your results or answers.</p>",
    unsafe_allow_html=True,
)

if uploaded is None:
    st.stop()

raw = uploaded.getvalue()
name = getattr(uploaded, "name", "bill") or "bill"
name = name.rsplit(".", 1)[0]

try:
    with st.spinner("Reading your bill… this can take a minute or two."):
        data, issue_count = read_bill(raw, name)
except ConfigError:
    st.error("The bill reader isn't set up right now. Please try again later.")
    st.stop()
except BillDecoderError as exc:
    st.error(f"Sorry, we couldn't read this bill. Try a clearer, straight photo of the whole bill. ({exc})")
    st.stop()

facts = compute_facts(data)
within, after = data.get("payable_within_due_date"), data.get("payable_after_due_date")
provider = PROVIDER_NAMES.get(data.get("provider") or provider_from_bill_id(name) or "", "Your electricity company")

# ---------------------------------------------------------------- what you owe
late_line = ""
if after is not None and within is not None and after > within:
    late_line = f"After the due date you'll pay {money(after)} — {money(after - within)} more."
st.markdown(
    f"""
    <div class="bill-hero">
      <div class="label">{provider} · {month_label(data.get("bill_month"))}</div>
      <div class="amount">{money(within)}</div>
      <div class="due">to pay by <b>{nice_date(data.get("due_date"))}</b></div>
      <div class="late">{late_line}</div>
    </div>
    """,
    unsafe_allow_html=True,
)
if within is not None and within < 0:
    st.info("A negative amount means you have credit with your electricity company: nothing to pay this month.")
if issue_count:
    st.warning("Some numbers on this bill didn't add up when we checked them. Please compare with your paper bill.")

c1, c2, c3 = st.columns(3)
c1.metric("Units used", f"{data['units_consumed']:,}" if data.get("units_consumed") is not None else "—")
c2.metric("This month's bill", money(data.get("current_bill")))
avg = facts.get("history_average_units")
diff = facts.get("current_vs_history_average_units")
c3.metric(
    "Your monthly average",
    f"{avg:,.0f} units" if avg is not None else "—",
    delta=f"{diff:+,.0f} units this month" if diff is not None else None,
    delta_color="inverse",
)
if data.get("arrears"):
    st.caption(f"Includes previous dues (arrears) of {money(data['arrears'])}.")

# ---------------------------------------------------------------- where the money goes
st.subheader("Where your money goes")
total_charges, total_taxes = data.get("total_charges"), data.get("total_taxes")
if total_charges is not None and total_taxes is not None:
    share = facts.get("tax_share_of_current_bill_pct")
    st.write(
        f"**{money(total_charges)}** is for the electricity itself and **{money(total_taxes)}** is taxes and "
        f"government charges" + (f" (about {share:.0f}% of this month's bill)." if share is not None else ".")
    )
for key, title in (("charges", "Electricity charges"), ("taxes", "Taxes and government charges")):
    items = data.get(key) or []
    if not items:
        continue
    with st.expander(f"{title} — {len(items)} line(s)", expanded=key == "charges"):
        rows = explain_items(items, language)
        for row in rows:
            row["Amount (PKR)"] = money(row["Amount (PKR)"]).removeprefix("PKR ")
        st.table(pd.DataFrame(rows).set_index("Line"))

history = [h for h in data.get("consumption_history") or [] if h.get("units") is not None]
if history:
    st.subheader("Your usage over the past year")
    frame = pd.DataFrame(
        [{"Month": month_label(h["month"])[:3] + " " + h["month"][2:4], "Units": h["units"]} for h in history]
    )
    chart = (
        alt.Chart(frame)
        .mark_bar(color="#0f766e", cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X("Month:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("Units:Q", title="Units"),
            tooltip=["Month", "Units"],
        )
        .properties(height=240)
    )
    st.altair_chart(chart, width="stretch")
    high = facts.get("history_max")
    if high:
        st.caption(f"Highest month: {high['month']} ({high['units']:,} units).")

# ---------------------------------------------------------------- questions
st.subheader("Ask about your bill")
history_key = f"chat::{hash(raw)}"
st.session_state.setdefault(history_key, [])

picked = st.pills("Try one of these", SUGGESTED, key=f"pick::{hash(raw)}::{len(st.session_state[history_key])}")
typed = st.chat_input("Type your question, e.g. “Why did my bill go up?”")
question = typed or picked

for past_q, past_a in st.session_state[history_key]:
    st.chat_message("user").write(past_q)
    st.chat_message("assistant").write(past_a)

if question:
    st.chat_message("user").write(question)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Looking at your bill…"):
                reply = answer_questions(data, facts, [("Q", question)], prepare_image(raw))[0].answer
        except BillDecoderError:
            reply = "Sorry, I couldn't answer that right now. Please try again in a minute."
        st.write(reply)
    st.session_state[history_key].append((question, reply))

st.divider()
st.caption(
    "Answers use only the figures printed on your bill; estimates are labelled. "
    "For billing disputes, contact your electricity company."
)
