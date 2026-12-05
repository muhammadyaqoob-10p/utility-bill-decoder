"""Turn raw model output into clean, rule-compliant values (guide section 5.2).

These functions never invent values: anything that can't be parsed becomes None.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any

from .schema import (
    CHARGE_TYPES,
    DAY_FIELDS,
    LEVEL1_KEYS,
    MONTH_FIELDS,
    NUMBER_FIELDS,
    PROVIDERS,
    TAX_TYPES,
)

_BLANK = {"", "-", "--", "n/a", "na", "nil", "null", "none"}
_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for m in names
}


def to_number(value: Any) -> int | float | None:
    """Parse an amount: 'Rs. 19,964' -> 19964, '38209CR' -> -38209, '' -> None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).strip().lower()
        if text in _BLANK:
            return None
        negative = False
        if re.search(r"\bcr\b|cr$", text):
            negative = True
            text = re.sub(r"cr\b|cr$", "", text)
        if text.startswith("(") and text.endswith(")"):
            negative = True
            text = text[1:-1]
        text = re.sub(r"(rs\.?|pkr|kwh|kw|units?)", "", text)
        text = text.replace(",", "").replace(" ", "")
        if text.startswith("-"):
            negative = True
            text = text[1:]
        if not re.fullmatch(r"\d+(\.\d+)?", text):
            return None
        number = float(text)
        if negative:
            number = -number
    if number != number:  # NaN
        return None
    return int(number) if number.is_integer() else round(number, 4)


def _year(text: str) -> int | None:
    year = int(text)
    if year < 100:
        year += 2000
    return year if 2000 <= year <= 2100 else None


def to_day(value: Any) -> str | None:
    """Parse a date into YYYY-MM-DD. '22nd Sep 2026' -> '2026-09-22'."""
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in _BLANK:
        return None
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        pass
    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text, flags=re.I)
    cleaned = re.sub(r"[,\.]", " ", cleaned)
    # 22 Sep 2026 / 22-SEP-26
    m = re.fullmatch(r"\s*(\d{1,2})[\s\-/]+([A-Za-z]+)[\s\-/]+(\d{2,4})\s*", cleaned)
    if m and m.group(2).lower() in _MONTHS:
        year = _year(m.group(3))
        if year:
            return _safe_date(year, _MONTHS[m.group(2).lower()], int(m.group(1)))
    # Sep 22 2026
    m = re.fullmatch(r"\s*([A-Za-z]+)[\s\-/]+(\d{1,2})[\s\-/]+(\d{2,4})\s*", cleaned)
    if m and m.group(1).lower() in _MONTHS:
        year = _year(m.group(3))
        if year:
            return _safe_date(year, _MONTHS[m.group(1).lower()], int(m.group(2)))
    # 22/09/2026 or 22-09-26 (Pakistani bills print day first)
    m = re.fullmatch(r"\s*(\d{1,2})[\-/ ](\d{1,2})[\-/ ](\d{2,4})\s*", cleaned)
    if m:
        year = _year(m.group(3))
        if year:
            return _safe_date(year, int(m.group(2)), int(m.group(1)))
    return None


def _safe_date(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def to_month(value: Any) -> str | None:
    """Parse a billing month into YYYY-MM. 'MAR 2026' -> '2026-03'."""
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in _BLANK:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(-\d{1,2})?", text)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    cleaned = re.sub(r"[,\.'’]", " ", text)
    m = re.fullmatch(r"\s*([A-Za-z]+)[\s\-/]*(\d{2,4})\s*", cleaned)
    if m and m.group(1).lower() in _MONTHS:
        year = _year(m.group(2))
        if year:
            return f"{year:04d}-{_MONTHS[m.group(1).lower()]:02d}"
    m = re.fullmatch(r"\s*(\d{1,2})[\-/ ](\d{2,4})\s*", cleaned)
    if m and 1 <= int(m.group(1)) <= 12:
        year = _year(m.group(2))
        if year:
            return f"{year:04d}-{int(m.group(1)):02d}"
    day = to_day(text)
    return day[:7] if day else None


def provider_from_bill_id(bill_id: str) -> str | None:
    """KESC_0002 -> KE, LESCO_0005 -> LESCO, IESCO_0004 -> IESCO."""
    prefix = bill_id.split("_", 1)[0].upper()
    if prefix in ("KESC", "KE"):
        return "KE"
    return prefix if prefix in PROVIDERS else None


def _items(raw: Any, allowed: tuple[str, ...], fallback: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for entry in raw or []:
        if not isinstance(entry, dict):
            continue
        amount = to_number(entry.get("amount"))
        if amount is None or amount == 0:
            continue  # rule: skip blank lines and lines printed as 0
        kind = str(entry.get("type") or "").strip().lower()
        if kind not in allowed:
            kind = fallback
        if kind == "subsidy" and amount > 0:
            amount = -amount  # rule: subsidies are negative
        items.append({"type": kind, "label": str(entry.get("label") or "").strip(), "amount": amount})
    return items


def normalize_extraction(raw: dict[str, Any], bill_id: str | None = None) -> dict[str, Any]:
    """Clean the model's extraction. Returns the full (extended) record."""
    data: dict[str, Any] = {}
    provider = str(raw.get("provider") or "").strip().upper()
    provider = "KE" if provider in ("KESC", "K-ELECTRIC", "KELECTRIC") else provider
    from_id = provider_from_bill_id(bill_id) if bill_id else None
    # The file name prefix is authoritative when present.
    data["provider"] = from_id or (provider if provider in PROVIDERS else None)

    tariff = raw.get("tariff")
    data["tariff"] = str(tariff).strip() if tariff not in (None, "") else None

    for key in NUMBER_FIELDS:
        data[key] = to_number(raw.get(key))
    for key in DAY_FIELDS:
        data[key] = to_day(raw.get(key))
    for key in MONTH_FIELDS:
        data[key] = to_month(raw.get(key))

    data["charges"] = _items(raw.get("charges"), CHARGE_TYPES, "other")
    data["taxes"] = _items(raw.get("taxes"), TAX_TYPES, "other_tax")

    late = [n for n in (to_number(v) for v in raw.get("late_payment_amounts") or []) if n is not None]
    data["late_payment_amounts"] = late
    if late:
        # Rule: if several late amounts are shown, use the highest.
        highest = max(late)
        if data["payable_after_due_date"] is None or highest > data["payable_after_due_date"]:
            data["payable_after_due_date"] = highest

    history = []
    for row in raw.get("consumption_history") or []:
        if not isinstance(row, dict):
            continue
        month = to_month(row.get("month"))
        if not month:
            continue
        history.append(
            {
                "month": month,
                "units": to_number(row.get("units")),
                "bill_amount": to_number(row.get("bill_amount")),
                "payment": to_number(row.get("payment")),
            }
        )
    history.sort(key=lambda r: r["month"])
    data["consumption_history"] = history

    data["other_printed_values"] = [
        {"label": str(v.get("label", "")).strip(), "value": str(v.get("value", "")).strip()}
        for v in raw.get("other_printed_values") or []
        if isinstance(v, dict) and v.get("label")
    ]
    data["reading_notes"] = str(raw.get("reading_notes") or "").strip()
    return repair(data)


def _near(a: float, b: float, tolerance: float = 0.011) -> bool:
    return abs(a - b) <= tolerance


def _drop_subtotal_line(items: list[dict[str, Any]], printed_total: float | None) -> list[dict[str, Any]]:
    """Remove a line that is really the section subtotal (its amount equals the sum of the other lines)."""
    if len(items) < 3:
        return items
    for i, item in enumerate(items):
        others = sum(o["amount"] for j, o in enumerate(items) if j != i)
        matches_total = printed_total is None or _near(item["amount"], printed_total, 0.05)
        if _near(item["amount"], others, 0.05) and matches_total:
            return items[:i] + items[i + 1 :]
    return items


def repair(data: dict[str, Any]) -> dict[str, Any]:
    """Fix known, layout-specific reading mistakes without inventing values.

    Every rule here restores a figure that is printed on the bill in a fixed way:
    - A section subtotal ("Electricity Charges", "Taxes and Duties") returned as an extra line is dropped.
    - LESCO/IESCO bills print "Net Electricity Charges" (= the charge lines after subsidy, with
      "Total FPA" shown beside it), which is the charges subtotal when the model left it blank.
    - LESCO/IESCO bills always print an Arrears figure; when it was left blank and the payable
      amount equals the current bill (+ FPA), the printed arrears is 0.
    - KE prints the payable amounts in whole rupees (17,296.50 is printed as 17,297).
    """
    data = dict(data)
    data["charges"] = _drop_subtotal_line(list(data.get("charges") or []), data.get("total_charges"))
    data["taxes"] = _drop_subtotal_line(list(data.get("taxes") or []), data.get("total_taxes"))

    provider = data.get("provider")
    charges = data["charges"]
    if provider in ("LESCO", "IESCO") and charges:
        fpa = sum(c["amount"] for c in charges if c["type"] == "fpa")
        if data.get("total_charges") is None:
            net = round(sum(c["amount"] for c in charges if c["type"] != "fpa"), 2)
            data["total_charges"] = int(net) if float(net).is_integer() else net
        current, within = data.get("current_bill"), data.get("payable_within_due_date")
        if data.get("arrears") is None and current is not None and within is not None:
            if _near(current + fpa, within, 1.0) or _near(current, within, 1.0):
                data["arrears"] = 0

    if provider == "KE":
        for key in ("payable_within_due_date", "payable_after_due_date"):
            value = data.get(key)
            if isinstance(value, float) and not value.is_integer():
                data[key] = int(math.floor(value + 0.5))  # KE rounds half up to whole rupees
    return data


def to_level1(data: dict[str, Any]) -> dict[str, Any]:
    """Project the extended record onto the 18 official Level 1 keys, in order."""
    out: dict[str, Any] = {}
    for key in LEVEL1_KEYS:
        value = data.get(key)
        if key in ("charges", "taxes"):
            value = [{"type": i["type"], "amount": i["amount"]} for i in value or []]
        out[key] = value
    return out


def month_label(month: str | None) -> str:
    """'2025-07' -> 'July 2025'."""
    if not month:
        return "unknown month"
    try:
        return datetime.strptime(month, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return month
