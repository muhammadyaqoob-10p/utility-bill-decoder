"""Plain-language explanations of bill line items, in English and Urdu.

These are fixed descriptions of each charge/tax type, so they cost no model calls
and never contain numbers that could disagree with the bill.
"""

from __future__ import annotations

from typing import Any

LANGUAGES = ("English", "اردو")

_TEXT: dict[str, tuple[str, str]] = {
    # charges
    "energy": (
        "The cost of the units (kWh) you used this month, at your tariff's rates.",
        "اس مہینے استعمال ہونے والے یونٹس کی قیمت، آپ کے ٹیرف کے مطابق۔",
    ),
    "fixed": (
        "A fixed monthly charge for keeping the connection, whatever you use.",
        "کنکشن برقرار رکھنے کا مقررہ ماہانہ چارج، استعمال چاہے جتنا بھی ہو۔",
    ),
    "fpa": (
        "Fuel price adjustment: the change in fuel cost for an earlier month, passed on to customers.",
        "فیول پرائس ایڈجسٹمنٹ: کسی پچھلے مہینے کی ایندھن کی لاگت میں تبدیلی جو صارفین سے لی جاتی ہے۔",
    ),
    "quarterly_adjustment": (
        "Quarterly tariff adjustment set by the regulator, added per unit for a few months.",
        "ریگولیٹر کی طرف سے سہ ماہی ٹیرف ایڈجسٹمنٹ، جو کچھ مہینوں تک فی یونٹ لگتی ہے۔",
    ),
    "surcharge": (
        "An extra government-approved surcharge on electricity, usually per unit.",
        "بجلی پر حکومت کی منظور شدہ اضافی سرچارج، عموماً فی یونٹ۔",
    ),
    "meter_rent": (
        "Monthly rent for the meter or service connection.",
        "میٹر یا سروس کنکشن کا ماہانہ کرایہ۔",
    ),
    "subsidy": (
        "A government subsidy or relief that reduces your bill.",
        "حکومتی سبسڈی یا رعایت جو آپ کا بل کم کرتی ہے۔",
    ),
    "other": (
        "Another charge printed in the charges section of the bill.",
        "بل کے چارجز والے حصے میں درج کوئی اور چارج۔",
    ),
    # taxes
    "gst": (
        "General sales tax charged on your electricity cost.",
        "بجلی کی لاگت پر لگنے والا جنرل سیلز ٹیکس۔",
    ),
    "electricity_duty": (
        "Electricity duty collected for the provincial government.",
        "صوبائی حکومت کے لیے وصول کی جانے والی الیکٹریسٹی ڈیوٹی۔",
    ),
    "income_tax": (
        "Advance income tax collected with the bill.",
        "بل کے ساتھ وصول کیا جانے والا ایڈوانس انکم ٹیکس۔",
    ),
    "municipal_tax": (
        "A local or municipal charge collected with the bill (for example KMC tax in Karachi).",
        "بل کے ساتھ وصول کیا جانے والا مقامی یا میونسپل چارج (مثلاً کراچی میں کے ایم سی ٹیکس)۔",
    ),
    "other_tax": (
        "Another tax or government charge, such as extra tax, further tax or TV fee.",
        "کوئی اور ٹیکس یا سرکاری چارج، جیسے ایکسٹرا ٹیکس، فردر ٹیکس یا ٹی وی فیس۔",
    ),
}


def explain(line_type: str | None, language: str = LANGUAGES[0]) -> str:
    """One-sentence explanation of a charge or tax type."""
    english, urdu = _TEXT.get(line_type or "", _TEXT["other"])
    return urdu if language == LANGUAGES[1] else english


def explain_items(items: list[dict[str, Any]], language: str = LANGUAGES[0]) -> list[dict[str, Any]]:
    """Rows for a table: label, amount and what the line means."""
    return [
        {
            "Line": item.get("label") or item.get("type"),
            "Amount (PKR)": item.get("amount"),
            "What it means": explain(item.get("type"), language),
        }
        for item in items
    ]
