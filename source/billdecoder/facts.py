"""Deterministic figures computed from an extracted bill.

The answering model gets these ready-made so common answers don't depend on
the model doing arithmetic. Every value is computed only from the bill.
"""

from __future__ import annotations

from datetime import date
from statistics import mean
from typing import Any

from .normalize import month_label


def _r(x: float | None, nd: int = 2) -> float | None:
    return None if x is None else round(x, nd)


def _pct(part: float | None, whole: float | None) -> float | None:
    if part is None or not whole:
        return None
    return round(part / whole * 100, 2)


def _days(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    try:
        return (date.fromisoformat(b) - date.fromisoformat(a)).days
    except ValueError:
        return None


def _prev_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def compute_facts(data: dict[str, Any]) -> dict[str, Any]:
    facts: dict[str, Any] = {}
    charges = data.get("charges") or []
    taxes = data.get("taxes") or []
    current = data.get("current_bill")
    units = data.get("units_consumed")

    # --- readings
    prev, cur = data.get("previous_reading"), data.get("current_reading")
    if prev is not None and cur is not None:
        facts["reading_difference"] = cur - prev

    # --- charges and taxes
    charge_sum = sum(c["amount"] for c in charges) if charges else None
    tax_sum = sum(t["amount"] for t in taxes) if taxes else None
    total_charges = data.get("total_charges") if data.get("total_charges") is not None else charge_sum
    total_taxes = data.get("total_taxes") if data.get("total_taxes") is not None else tax_sum
    facts["sum_of_charge_lines"] = _r(charge_sum)
    facts["sum_of_tax_lines"] = _r(tax_sum)
    facts["taxes_total_used"] = _r(total_taxes)
    facts["taxes_total_source"] = (
        "printed total" if data.get("total_taxes") is not None else ("sum of tax lines" if taxes else "not available")
    )
    facts["tax_share_of_current_bill_pct"] = _pct(total_taxes, current)
    facts["charges_share_of_current_bill_pct"] = _pct(total_charges, current)

    by_type: dict[str, float] = {}
    for item in charges + taxes:
        by_type[item["type"]] = round(by_type.get(item["type"], 0) + item["amount"], 2)
    facts["amount_by_line_type"] = by_type
    if current:
        facts["line_items_share_of_current_bill_pct"] = [
            {
                "label": i["label"] or i["type"],
                "type": i["type"],
                "amount": i["amount"],
                "pct": _pct(i["amount"], current),
            }
            for i in charges + taxes
        ]
    facts["subsidy_total"] = _r(sum(c["amount"] for c in charges if c["type"] == "subsidy")) if charges else None

    # --- per-unit costs
    if units:
        facts["current_bill_per_unit"] = _r(current / units) if current is not None else None
        energy = sum(c["amount"] for c in charges if c["type"] == "energy")
        facts["energy_charge_per_unit"] = _r(energy / units) if energy else None
        facts["total_charges_per_unit"] = _r(total_charges / units) if total_charges is not None else None

    # --- payment amounts
    within, after = data.get("payable_within_due_date"), data.get("payable_after_due_date")
    if within is not None and after is not None:
        facts["late_payment_extra"] = _r(after - within)
        facts["late_payment_extra_pct_of_payable"] = _pct(after - within, within)
    if within is not None and current is not None:
        facts["payable_minus_current_bill"] = _r(within - current)

    # --- dates
    facts["days_reading_to_issue"] = _days(data.get("reading_date"), data.get("issue_date"))
    facts["days_issue_to_due"] = _days(data.get("issue_date"), data.get("due_date"))
    facts["days_reading_to_due"] = _days(data.get("reading_date"), data.get("due_date"))

    # --- consumption history
    month = data.get("bill_month")
    history = [h for h in data.get("consumption_history") or [] if h.get("units") is not None]
    if month:
        # Keep the current month out of "previous months" statistics.
        previous = [h for h in history if h["month"] != month]
    else:
        previous = history
    if previous:
        values = [h["units"] for h in previous]
        hi = max(previous, key=lambda h: h["units"])
        lo = min(previous, key=lambda h: h["units"])
        facts["history_months_count"] = len(previous)
        facts["history_first_month"] = month_label(previous[0]["month"])
        facts["history_last_month"] = month_label(previous[-1]["month"])
        facts["history_average_units"] = _r(mean(values))
        facts["history_total_units"] = _r(sum(values))
        facts["history_max"] = {"month": month_label(hi["month"]), "units": hi["units"]}
        facts["history_min"] = {"month": month_label(lo["month"]), "units": lo["units"]}
        facts["history_units_by_month"] = [{"month": month_label(h["month"]), "units": h["units"]} for h in previous]
        if units is not None:
            facts["current_vs_history_average_units"] = _r(units - mean(values))
            facts["current_vs_history_average_pct"] = _pct(units - mean(values), mean(values))
            facts["history_months_above_current"] = sum(1 for v in values if v > units)
        if month:
            by_month = {h["month"]: h["units"] for h in history}
            last = by_month.get(_prev_month(month))
            if last is not None and units is not None:
                facts["previous_month_units"] = last
                facts["change_vs_previous_month_units"] = units - last
                facts["change_vs_previous_month_pct"] = _pct(units - last, last)
            same = by_month.get(f"{int(month[:4]) - 1}-{month[5:7]}")
            if same is not None and units is not None:
                facts["same_month_last_year_units"] = same
                facts["change_vs_same_month_last_year_units"] = units - same
                facts["change_vs_same_month_last_year_pct"] = _pct(units - same, same)
        # Estimate: average historical units priced at this bill's all-in cost per unit.
        if units and current is not None:
            est = mean(values) * (current / units)
            facts["estimate_bill_at_average_units"] = {
                "value": _r(est),
                "method": "ESTIMATE: average units of previous months x (current bill / units this month)",
            }

    return {k: v for k, v in facts.items() if v is not None and v != {} and v != []}
