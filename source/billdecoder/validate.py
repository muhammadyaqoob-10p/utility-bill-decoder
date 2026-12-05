"""Consistency checks on an extracted bill.

Checks only flag problems. They never overwrite printed values: the rules say
to extract values as printed, even if the bill's own arithmetic is off.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Issue:
    field: str
    message: str

    def __str__(self) -> str:
        return f"{self.field}: {self.message}"


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(1.0, abs(b) * 0.005)


def check_bill(data: dict[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    prev, cur, units = data.get("previous_reading"), data.get("current_reading"), data.get("units_consumed")
    if prev is not None and cur is not None and units is not None:
        diff = cur - prev
        # A meter multiplier (e.g. x2) or a meter change makes this legitimately differ.
        if diff >= 0 and not _close(diff, units) and not (diff and units % diff == 0):
            issues.append(Issue("units_consumed", f"current - previous reading = {diff}, but units read as {units}"))
        if diff < 0:
            issues.append(Issue("current_reading", f"current reading {cur} is below previous reading {prev}"))

    charges = data.get("charges") or []
    total_charges = data.get("total_charges")
    if charges and total_charges is not None:
        s = sum(c["amount"] for c in charges)
        fpa_lines = sum(c["amount"] for c in charges if c.get("type") == "fpa")
        # Some bills print the fuel adjustment beside, not inside, the charges total (e.g. IESCO "Total FPA").
        if not _close(s, total_charges) and not (fpa_lines and _close(s - fpa_lines, total_charges)):
            issues.append(Issue("charges", f"charge lines add up to {s:g}, printed total is {total_charges:g}"))

    taxes = data.get("taxes") or []
    total_taxes = data.get("total_taxes")
    if taxes and total_taxes is not None:
        s = sum(t["amount"] for t in taxes)
        if not _close(s, total_taxes):
            issues.append(Issue("taxes", f"tax lines add up to {s:g}, printed total is {total_taxes:g}"))

    current, arrears, within = data.get("current_bill"), data.get("arrears"), data.get("payable_within_due_date")
    if current is not None and within is not None:
        expected = current + (arrears or 0)
        # Some bills (e.g. IESCO "Total FPA") add the fuel adjustment on top of the current bill.
        fpa = sum(c["amount"] for c in data.get("charges") or [] if c.get("type") == "fpa")
        if not _close(expected, within) and not (fpa and _close(expected + fpa, within)):
            issues.append(
                Issue(
                    "payable_within_due_date",
                    f"current bill {current:g} + arrears {arrears or 0:g} = {expected:g}, payable read as {within:g}",
                )
            )

    # The bill's own subtotals add up exactly to the current bill on every layout seen, so a
    # difference of a few paisa or more usually means a misread digit.
    if current is not None and total_charges is not None and total_taxes is not None:
        if abs(total_charges + total_taxes - current) > 0.05 and _close(total_charges + total_taxes, current):
            issues.append(
                Issue(
                    "current_bill",
                    f"charges {total_charges:g} + taxes {total_taxes:g} = {total_charges + total_taxes:.2f}, "
                    f"current bill read as {current:.2f} (a digit may be misread)",
                )
            )

    # Every KE, LESCO and IESCO layout seen prints about 12 months of usage history.
    history = [h for h in data.get("consumption_history") or [] if h.get("units") is not None]
    if data.get("provider") in ("KE", "LESCO", "IESCO") and len(history) < 6:
        issues.append(
            Issue(
                "consumption_history",
                f"only {len(history)} month(s) of usage read; the bill prints a 12-13 month usage history "
                "(on KE bills it is a bar chart with the units written on each bar)",
            )
        )

    after = data.get("payable_after_due_date")
    if within is not None and after is not None and after < within:
        issues.append(Issue("payable_after_due_date", f"{after:g} is less than payable within due date {within:g}"))

    r, i, d = data.get("reading_date"), data.get("issue_date"), data.get("due_date")
    if r and i and r > i:
        issues.append(Issue("reading_date", f"reading date {r} is after issue date {i}"))
    if i and d and i > d:
        issues.append(Issue("due_date", f"issue date {i} is after due date {d}"))

    month = data.get("bill_month")
    if month and d and not (month <= d[:7]):
        issues.append(Issue("bill_month", f"bill month {month} is after the due date {d}"))
    return issues
