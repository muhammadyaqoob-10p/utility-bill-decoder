"""Field lists and the JSON schema the model must fill in.

The model extracts a superset of the Level 1 fields (raw labels, consumption
history, other printed values). Only the 19 official keys go to level1.csv.
"""

from __future__ import annotations

from typing import Any

PROVIDERS = ("KE", "LESCO", "IESCO")

CHARGE_TYPES = (
    "energy",
    "fixed",
    "fpa",
    "quarterly_adjustment",
    "surcharge",
    "meter_rent",
    "subsidy",
    "other",
)

TAX_TYPES = ("gst", "electricity_duty", "income_tax", "municipal_tax", "other_tax")

# Official Level 1 keys, in the order of the participant guide (section 5.1).
LEVEL1_KEYS = (
    "provider",
    "tariff",
    "sanctioned_load_kw",
    "bill_month",
    "reading_date",
    "issue_date",
    "due_date",
    "previous_reading",
    "current_reading",
    "units_consumed",
    "charges",
    "total_charges",
    "taxes",
    "total_taxes",
    "current_bill",
    "arrears",
    "payable_within_due_date",
    "payable_after_due_date",
)

NUMBER_FIELDS = (
    "sanctioned_load_kw",
    "previous_reading",
    "current_reading",
    "units_consumed",
    "total_charges",
    "total_taxes",
    "current_bill",
    "arrears",
    "payable_within_due_date",
    "payable_after_due_date",
)

DAY_FIELDS = ("reading_date", "issue_date", "due_date")
MONTH_FIELDS = ("bill_month",)


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


_NUM = _nullable({"type": "number"})
_STR = _nullable({"type": "string"})


def _line_item(types: tuple[str, ...]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": list(types)},
            "label": {"type": "string", "description": "Line label as printed, translated to English if in Urdu"},
            "amount": {"type": "number"},
        },
        "required": ["type", "label", "amount"],
        "additionalProperties": False,
    }


EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "provider": _nullable({"type": "string", "enum": list(PROVIDERS)}),
        "tariff": _STR,
        "sanctioned_load_kw": _NUM,
        "bill_month": _STR,
        "reading_date": _STR,
        "issue_date": _STR,
        "due_date": _STR,
        "previous_reading": _NUM,
        "current_reading": _NUM,
        "units_consumed": _NUM,
        "charges": {"type": "array", "items": _line_item(CHARGE_TYPES)},
        "total_charges": _NUM,
        "taxes": {"type": "array", "items": _line_item(TAX_TYPES)},
        "total_taxes": _NUM,
        "current_bill": _NUM,
        "arrears": _NUM,
        "payable_within_due_date": _NUM,
        "payable_after_due_date": _NUM,
        "late_payment_amounts": {
            "type": "array",
            "items": {"type": "number"},
            "description": "Every amount printed as payable after the due date",
        },
        "consumption_history": {
            "type": "array",
            "description": (
                "Monthly history table printed on the bill, oldest first; "
                "exclude the current month unless printed in the table"
            ),
            "items": {
                "type": "object",
                "properties": {
                    "month": {"type": "string", "description": "YYYY-MM"},
                    "units": _NUM,
                    "bill_amount": _NUM,
                    "payment": _NUM,
                },
                "required": ["month", "units", "bill_amount", "payment"],
                "additionalProperties": False,
            },
        },
        "other_printed_values": {
            "type": "array",
            "description": (
                "Other useful non-identifying values, e.g. percentage splits, per-unit rates, "
                "meter multiplier, billing days, peak/off-peak units"
            ),
            "items": {
                "type": "object",
                "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
                "required": ["label", "value"],
                "additionalProperties": False,
            },
        },
        "reading_notes": {
            "type": "string",
            "description": "Short note on anything hard to read, covered or ambiguous",
        },
    },
    "required": [
        *LEVEL1_KEYS,
        "late_payment_amounts",
        "consumption_history",
        "other_printed_values",
        "reading_notes",
    ],
    "additionalProperties": False,
}


def empty_level1() -> dict[str, Any]:
    """A Level 1 object with every field present and unknown."""
    return {key: ([] if key in ("charges", "taxes") else None) for key in LEVEL1_KEYS}
