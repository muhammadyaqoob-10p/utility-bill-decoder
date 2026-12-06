"""Utility Bill Decoder - customer screen.

A simple, single-page app for bill payers: upload (or photograph) your bill, see what you owe
and why, and ask questions in plain language. No developer tools, file paths or JSON.

    streamlit run customer_app.py
"""

from __future__ import annotations

import base64
import re
from datetime import datetime
from html import escape

import altair as alt
import streamlit as st

from billdecoder.answer import answer_questions
from billdecoder.errors import BillDecoderError, ConfigError
from billdecoder.explain import LANGUAGES, explain_items
from billdecoder.extract import extract_bill
from billdecoder.facts import compute_facts
from billdecoder.normalize import month_label, provider_from_bill_id
from billdecoder.preprocess import prepare_image

st.set_page_config(page_title="Understand your electricity bill", page_icon="⚡", layout="wide")

PROVIDER_NAMES = {"KE": "K-Electric", "LESCO": "LESCO", "IESCO": "IESCO"}
SUGGESTED = [
    "Why is my bill this amount?",
    "How much of my bill is taxes?",
    "What happens if I pay late?",
    "Am I using more electricity than usual?",
    "How can I estimate next month's bill?",
]
BLUE, GREEN, RED, AMBER = "#1677FF", "#15803D", "#C62828", "#B45309"

CSS = """
<style>
  :root {--ink:#14233A; --muted:#5A6B82; --blue:#1677FF; --blue-d:#0B5BD3; --green:#15803D; --red:#C62828;
         --amber:#B45309; --card:rgba(255,255,255,.62); --edge:rgba(255,255,255,.85); --rule:rgba(20,35,58,.09);}
  html, body, .stApp, .stApp * {
    font-family:"Segoe UI",Inter,system-ui,-apple-system,Roboto,"Helvetica Neue",Arial,sans-serif}
  .stApp {background:linear-gradient(160deg,#BFE0FB 0%,#DCEEFF 38%,#EAF5FF 70%,#CFE6FB 100%) fixed}
  [data-testid="stHeader"] {background:transparent}
  .block-container {max-width:1180px; padding-top:2.2rem; padding-bottom:5rem}
  h1,h2,h3,h4 {letter-spacing:0; color:var(--ink)}
  .material-symbols-rounded, [data-testid="stIconMaterial"] {font-family:"Material Symbols Rounded" !important}

  /* sidebar */
  [data-testid="stSidebar"] {background:rgba(255,255,255,.42); backdrop-filter:blur(14px);
                             border-right:1px solid var(--edge)}
  .logo {display:flex; align-items:center; gap:10px; margin:6px 0 22px}
  .logo .mark {width:38px; height:38px; border-radius:12px; background:var(--blue); color:#fff; font-size:20px;
               display:flex; align-items:center; justify-content:center; box-shadow:0 6px 14px rgba(22,119,255,.35)}
  .logo b {font-size:17px; color:var(--ink); line-height:1.1}
  .logo span {display:block; font-size:12px; color:var(--muted)}
  .lab {font-size:12px; font-weight:600; letter-spacing:.09em; text-transform:uppercase; color:var(--muted)}
  .nav {margin:8px 0 18px}
  .nav div {display:flex; align-items:center; gap:10px; padding:10px 12px; border-radius:12px; margin-bottom:4px;
            color:var(--ink); font-size:15px}
  .nav div i {font-style:normal; width:24px; height:24px; border-radius:50%; background:rgba(22,119,255,.12);
              color:var(--blue-d); font-size:13px; font-weight:600; display:flex; align-items:center;
              justify-content:center}
  .nav div.on {background:#fff; box-shadow:0 4px 14px rgba(22,119,255,.14); font-weight:600}
  .nav div.on i {background:var(--blue); color:#fff}
  .nav div.done i {background:rgba(21,128,61,.15); color:var(--green)}
  .side-note {font-size:13px; line-height:1.5; color:var(--muted); border-top:1px solid var(--rule);
              padding-top:14px; margin-top:22px}

  /* cards */
  .card, [class*="st-key-card"] {background:var(--card); border:1px solid var(--edge) !important;
        border-radius:20px !important; box-shadow:0 8px 28px rgba(40,100,170,.10); backdrop-filter:blur(12px)}
  .card {padding:20px 22px; margin-bottom:16px}
  [class*="st-key-card"] {padding:10px 12px; margin-bottom:16px}
  .card .lab, [class*="st-key-card"] .lab {margin-bottom:12px}
  .hero-title {font-size:1.9rem; font-weight:700; line-height:1.15; margin:0 0 6px}
  .sub {color:var(--muted); font-size:15px; line-height:1.5}
  .tips ul {margin:0; padding-left:1.2rem; color:var(--ink); font-size:15px; line-height:1.75}

  /* KPI row */
  .kpis {display:grid; grid-template-columns:repeat(auto-fit,minmax(230px,1fr)); gap:16px; margin-bottom:16px}
  .kpi {background:var(--card); border:1px solid var(--edge); border-radius:20px; padding:18px 20px;
        box-shadow:0 8px 28px rgba(40,100,170,.10); display:flex; flex-direction:column;
        justify-content:space-between; gap:10px}
  .kpi .top {display:flex; justify-content:space-between; align-items:flex-start; gap:8px}
  .kpi .big {font-size:2.1rem; font-weight:700; line-height:1.1; color:var(--ink); white-space:nowrap}
  .kpi .row {display:flex; justify-content:space-between; align-items:baseline; gap:8px; flex-wrap:wrap;
             font-size:14px; color:var(--muted)}
  .kpi .avatar {width:40px; height:40px; border-radius:50%; background:var(--blue); color:#fff; font-size:20px;
                display:flex; align-items:center; justify-content:center; margin-bottom:14px}
  .up {color:var(--red); font-weight:600} .down {color:var(--green); font-weight:600} .same {color:var(--muted)}
  .kpi svg {flex:none}

  /* table */
  .tbl {width:100%; border-collapse:collapse; font-size:15px; color:var(--ink)}
  .tbl th {text-align:left; font-weight:500; color:var(--muted); font-size:14px; padding:8px 10px;
           border-bottom:1px solid var(--rule)}
  .tbl td {padding:13px 10px; border-bottom:1px solid var(--rule); vertical-align:top}
  .tbl tr:last-child td {border-bottom:0}
  .tbl td.name {font-weight:600} .tbl td.amt {white-space:nowrap; font-variant-numeric:tabular-nums}
  .tbl td.mean {color:var(--muted); line-height:1.5}
  .pill {display:inline-block; border:1.5px solid; border-radius:10px; padding:2px 11px; font-size:13px;
         font-weight:600;
         background:rgba(255,255,255,.55); white-space:nowrap}
  .pill.charge {color:var(--blue-d); border-color:var(--blue)} .pill.tax {color:var(--amber); border-color:#E39A3B}
  .pill.credit {color:var(--green); border-color:#3FAE6A}
  .split {display:flex; height:16px; border-radius:999px; overflow:hidden;
           background:rgba(20,35,58,.08); margin:4px 0 12px}
  .split .a {background:var(--blue)} .split .b {background:#E39A3B}
  .legend div {display:flex; justify-content:space-between; gap:12px; padding:7px 0; font-size:15px;
               border-bottom:1px solid var(--rule)}
  .legend div:last-child {border-bottom:0}
  .legend i {display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:8px}
  .legend b {font-variant-numeric:tabular-nums}

  [data-testid="stFileUploaderDropzone"] {background:rgba(255,255,255,.7); border:1.5px dashed #8DBBF0;
                                         border-radius:16px}
  [data-testid="stChatMessage"] {background:rgba(255,255,255,.7); border:1px solid var(--edge); border-radius:16px}
  [data-testid="stBottom"] > div {background:transparent}

  @media (max-width:640px) {
    .block-container {padding:3rem .8rem 5rem}
    .hero-title {font-size:1.5rem} .kpi .big {font-size:1.9rem}
    .tbl thead {display:none}
    .tbl, .tbl tbody, .tbl tr, .tbl td {display:block; width:100%}
    .tbl tr {padding:10px 0; border-bottom:1px solid var(--rule)} .tbl tr:last-child {border-bottom:0}
    .tbl td {border:0; padding:3px 4px} .tbl td.name {display:inline-block; width:auto; max-width:60%}
    .tbl td.amt {float:right; width:auto} .tbl td.type {clear:both}
  }
</style>
"""
st.html(CSS)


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


def sparkline(values: list[float], color: str) -> str:
    if len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    w, h, pad = 120, 44, 4
    pts = " ".join(
        f"{pad + i * (w - 2 * pad) / (len(values) - 1):.1f},{h - pad - (v - lo) / span * (h - 2 * pad):.1f}"
        for i, v in enumerate(values)
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.5" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    uri = base64.b64encode(svg.encode()).decode()
    return f'<img src="data:image/svg+xml;base64,{uri}" width="{w}" height="{h}" alt="Usage trend, last 12 months">'


# ---------------------------------------------------------------- sidebar
STEPS = ["Add your bill", "What you owe", "Ask a question"]
with st.sidebar:
    st.html(
        '<div class="logo"><div class="mark">⚡</div>'
        "<div><b>Bill Decoder</b><span>Electricity bills, explained</span></div></div>"
    )
    st.html('<div class="lab">Main</div>')
    nav_slot = st.empty()
    st.html('<div class="lab">Explain bill items in</div>')
    language = st.radio("Explain bill items in", LANGUAGES, horizontal=True, label_visibility="collapsed")
    st.html(
        '<div class="side-note">🔒 Your bill image is sent to an AI service only to read it. Names, addresses, '
        "account, reference and meter numbers are never shown in your results or answers.</div>"
    )


def render_nav(active: int) -> None:
    items = ""
    for i, t in enumerate(STEPS, 1):
        cls = "on" if i == active else "done" if i < active else ""
        items += f'<div class="{cls}"><i>{"✓" if i < active else i}</i>{t}</div>'
    nav_slot.html(f'<div class="nav">{items}</div>')


# ---------------------------------------------------------------- header + add your bill
st.html(
    '<div class="card"><div class="lab">Step 1 · Add your bill</div>'
    '<h1 class="hero-title">Understand your electricity bill</h1>'
    '<div class="sub">Upload a clear photo or screenshot of your K-Electric, LESCO or IESCO bill. '
    "We'll show what you owe, why, and answer your questions in plain words.</div></div>"
)
with st.container(key="card_add"):
    source = st.radio("How would you like to add your bill?", ["Upload a file", "Take a photo"], horizontal=True)
    if source == "Upload a file":
        uploaded = st.file_uploader("Your bill (PNG or JPG)", type=["png", "jpg", "jpeg"])
    else:
        uploaded = st.camera_input("Point your camera at the whole bill")

if uploaded is None:
    render_nav(1)
    st.html(
        '<div class="card tips"><div class="lab">For a quick, correct reading</div><ul>'
        "<li>Lay the bill flat in good daylight, with no shadow across it.</li>"
        "<li>Fit the <b>whole bill</b> in the picture, including the amounts and the usage history.</li>"
        "<li>Hold the phone straight above it so the text is not tilted or blurry.</li>"
        "<li>A screenshot of your online or app bill works too.</li></ul>"
        '<p class="sub" style="margin:10px 0 0">Works with K-Electric, LESCO and IESCO bills, as PNG or JPG. '
        "Your image is only used to read the bill.</p></div>"
    )
    st.stop()

render_nav(2)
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
late_html = ""
if after is not None and within is not None and after > within:
    late_html = f'<span class="up">+{money(after - within)} if paid late</span>'
history = [h for h in data.get("consumption_history") or [] if h.get("units") is not None]
avg = facts.get("history_average_units")
diff = facts.get("current_vs_history_average_units")
units = f"{data['units_consumed']:,}" if data.get("units_consumed") is not None else "—"
delta_html = '<span class="same">&nbsp;</span>'
spark_color = BLUE
if diff is not None:
    kind = "up" if diff > 0 else "down" if diff < 0 else "same"
    arrow = "▲" if diff > 0 else "▼" if diff < 0 else "="
    delta_html = f'<span class="{kind}">{arrow} {diff:+,.0f} units vs average</span>'
    spark_color = RED if diff > 0 else GREEN if diff < 0 else BLUE
avg_line = f"Your monthly average: {avg:,.0f} units" if avg is not None else "Your monthly average: —"
due = escape(nice_date(data.get("due_date")))
late_total = (
    f'<div class="sub" style="font-size:14px">After the due date you\'ll pay {money(after)}.</div>' if late_html else ""
)
st.html(
    f"""<div class="kpis">
      <div class="kpi">
        <div><div class="avatar">⚡</div><div class="lab">Your bill</div></div>
        <div><div style="font-size:1.35rem;font-weight:700">{escape(provider)}</div>
        <div class="sub">Bill for {escape(month_label(data.get("bill_month")))}</div></div>
      </div>
      <div class="kpi">
        <div class="top"><div class="lab">Amount to pay</div></div>
        <div class="big">{money(within)}</div>
        <div class="row"><span>Pay by <b style="color:var(--ink)">{due}</b></span>{late_html}</div>
        {late_total}
        <div class="row" style="border-top:1px solid var(--rule);padding-top:8px">
          <span>This month's bill</span><b style="color:var(--ink)">{money(data.get("current_bill"))}</b></div>
      </div>
      <div class="kpi">
        <div class="top"><div class="lab">Units used</div>{sparkline([h["units"] for h in history], spark_color)}</div>
        <div class="big">{units}</div>
        <div class="row">{delta_html}</div>
        <div class="row" style="border-top:1px solid var(--rule);padding-top:8px"><span>{avg_line}</span></div>
      </div>
    </div>"""
)
if within is not None and within < 0:
    st.info("A negative amount means you have credit with your electricity company: nothing to pay this month.")
if issue_count:
    st.warning("Some numbers on this bill didn't add up when we checked them. Please compare with your paper bill.")
if data.get("arrears"):
    st.caption(f"Includes previous dues (arrears) of {money(data['arrears'])}.")

# ---------------------------------------------------------------- the lines
rows_html = ""
for key, kind_label in (("charges", "Charge"), ("taxes", "Tax")):
    for row in explain_items(data.get(key) or [], language):
        amount = row["Amount (PKR)"]
        if amount is not None and amount < 0:
            pill, label = "credit", "Credit"
        else:
            pill, label = "tax" if key == "taxes" else "charge", kind_label
        meaning = str(row["What it means"] or "")
        rtl = ' dir="rtl" style="text-align:right"' if re.search(r"[؀-ۿ]", meaning) else ""
        rows_html += (
            f'<tr><td class="name">{escape(str(row["Line"] or ""))}</td>'
            f'<td class="amt">{escape(money(amount).removeprefix("PKR "))}</td>'
            f'<td class="type"><span class="pill {pill}">{label}</span></td>'
            f'<td class="mean"{rtl}>{escape(meaning)}</td></tr>'
        )
if rows_html:
    st.html(
        '<div class="card"><div class="lab">What is on your bill (amounts in PKR)</div>'
        '<table class="tbl"><thead><tr><th>Line</th><th>Amount</th><th>Type</th><th>What it means</th></tr></thead>'
        f"<tbody>{rows_html}</tbody></table></div>"
    )

# ---------------------------------------------------------------- split + usage
left, right = st.columns(2)
with left:
    total_charges, total_taxes = data.get("total_charges"), data.get("total_taxes")
    if total_charges is not None and total_taxes is not None:
        share = facts.get("tax_share_of_current_bill_pct")
        total = total_charges + total_taxes
        bar = ""
        if total > 0:
            pct = total_charges / total * 100
            bar = (
                f'<div class="split" role="img" aria-label="Electricity {pct:.0f}%, taxes {100 - pct:.0f}%">'
                f'<div class="a" style="width:{pct:.1f}%"></div>'
                f'<div class="b" style="width:{100 - pct:.1f}%"></div></div>'
            )
        st.html(
            f"""<div class="card"><div class="lab">Where your money goes</div>{bar}
            <div class="legend">
              <div><span><i style="background:{BLUE}"></i>Electricity itself</span><b>{money(total_charges)}</b></div>
              <div><span><i style="background:#E39A3B"></i>Taxes and government charges</span><b>{
                money(total_taxes)
            }</b></div>
            </div>
            <p class="sub" style="margin:10px 0 0">{
                f"Taxes are about {share:.0f}% of this month's bill." if share is not None else ""
            }</p></div>"""
        )
with right:
    if history:
        frame = [{"Month": month_label(h["month"])[:3] + " " + h["month"][2:4], "Units": h["units"]} for h in history]
        with st.container(key="card_usage"):
            st.html('<div class="lab" style="padding:8px 8px 0">Your usage over the past year</div>')
            chart = (
                alt.Chart(alt.Data(values=frame))
                .mark_bar(color=BLUE, cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                .encode(
                    x=alt.X("Month:N", sort=None, title=None, axis=alt.Axis(labelAngle=-45, labelColor="#5A6B82")),
                    y=alt.Y("Units:Q", title="Units", axis=alt.Axis(labelColor="#5A6B82", titleColor="#5A6B82")),
                    tooltip=["Month:N", "Units:Q"],
                )
                .properties(height=220, background="transparent")
                .configure_view(stroke=None)
                .configure_axis(gridColor="rgba(20,35,58,.09)", domain=False)
            )
            st.altair_chart(chart, width="stretch")
            high = facts.get("history_max")
            if high:
                st.caption(f"Highest month: {high['month']} ({high['units']:,} units).")

# ---------------------------------------------------------------- questions
history_key = f"chat::{hash(raw)}"
st.session_state.setdefault(history_key, [])
ask_card = st.container(key="card_ask")
typed = st.chat_input("Type your question, e.g. “Why did my bill go up?”")
with ask_card:
    st.html('<div class="lab" style="padding:8px 8px 0">Ask about your bill</div>')
    picked = st.pills("Try one of these", SUGGESTED, key=f"pick::{hash(raw)}::{len(st.session_state[history_key])}")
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
        render_nav(3)
    elif st.session_state[history_key]:
        render_nav(3)

st.caption(
    "Answers use only the figures printed on your bill; estimates are labelled. "
    "For billing disputes, contact your electricity company."
)
