import pytest

from billdecoder.calculator import CalcError, calculate
from billdecoder.facts import compute_facts
from billdecoder.validate import check_bill

# Figures from training bill KESC_0008 as described in the participant guide.
KESC_0008 = {
    "provider": "KE",
    "bill_month": "2026-03",
    "units_consumed": 151,
    "current_bill": 3430.24,
    "charges": [{"type": "energy", "label": "Energy", "amount": 2860.62}],
    "taxes": [
        {"type": "gst", "label": "Sales Tax", "amount": 520.21},
        {"type": "electricity_duty", "label": "Electricity Duty", "amount": 29.41},
        {"type": "municipal_tax", "label": "MUCT (KMC)", "amount": 20},
    ],
    "total_taxes": 569.62,
    "consumption_history": [
        {"month": "2025-07", "units": 239},
        {"month": "2025-08", "units": 203},
        {"month": "2025-09", "units": 180},
        {"month": "2026-02", "units": 120},
    ],
}


def test_tax_share_matches_guide_answer():
    facts = compute_facts(KESC_0008)
    assert facts["taxes_total_used"] == 569.62
    assert round(facts["tax_share_of_current_bill_pct"], 1) == 16.6


def test_history_facts():
    facts = compute_facts(KESC_0008)
    assert facts["history_max"] == {"month": "July 2025", "units": 239}
    assert facts["previous_month_units"] == 120
    assert facts["change_vs_previous_month_units"] == 31
    assert "ESTIMATE" in facts["estimate_bill_at_average_units"]["method"]


def test_calculator():
    assert calculate("round(569.62 / 3430.24 * 100, 1)") == 16.6
    assert calculate('count_if([239, 203, 151], ">", 200)') == 2
    assert calculate("avg([1, 2, 3])") == 2
    with pytest.raises(CalcError):
        calculate("__import__('os')")
    with pytest.raises(CalcError):
        calculate("1/0")


def test_checks_flag_mismatches_without_changing_values():
    data = dict(KESC_0008, total_taxes=600, previous_reading=100, current_reading=200, units_consumed=151)
    issues = {i.field for i in check_bill(data)}
    assert {"taxes", "units_consumed"} <= issues
    assert data["total_taxes"] == 600


def test_meter_multiplier_not_flagged():
    data = {"previous_reading": 100, "current_reading": 175, "units_consumed": 150}
    assert check_bill(data) == []
