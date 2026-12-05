from billdecoder.normalize import (
    normalize_extraction,
    provider_from_bill_id,
    to_day,
    to_level1,
    to_month,
    to_number,
)
from billdecoder.schema import LEVEL1_KEYS


def test_numbers():
    assert to_number("Rs. 19,964") == 19964
    assert to_number("38209CR") == -38209
    assert to_number("38,209 CR") == -38209
    assert to_number("3430.24") == 3430.24
    assert to_number(3.0) == 3
    assert to_number("") is None
    assert to_number("-") is None
    assert to_number("abc") is None
    assert to_number(None) is None


def test_dates():
    assert to_day("22nd Sep 2026") == "2026-09-22"
    assert to_day("2026-09-22") == "2026-09-22"
    assert to_day("05/10/26") == "2026-10-05"
    assert to_day("22-SEP-26") == "2026-09-22"
    assert to_day("31/02/2026") is None
    assert to_day("") is None


def test_months():
    assert to_month("MAR 2026") == "2026-03"
    assert to_month("Mar-26") == "2026-03"
    assert to_month("2026-3") == "2026-03"
    assert to_month("03/2026") == "2026-03"
    assert to_month("nonsense") is None


def test_provider_from_bill_id():
    assert provider_from_bill_id("KESC_0002") == "KE"
    assert provider_from_bill_id("LESCO_0005") == "LESCO"
    assert provider_from_bill_id("IESCO_0004") == "IESCO"
    assert provider_from_bill_id("OTHER_1") is None


def test_normalize_extraction_rules():
    raw = {
        "provider": "K-Electric",
        "tariff": "A1-R",
        "sanctioned_load_kw": "3",
        "bill_month": "MAR 2026",
        "due_date": "22nd Sep 2026",
        "charges": [
            {"type": "energy", "label": "Energy", "amount": "2,860.62"},
            {"type": "subsidy", "label": "Relief", "amount": 100},
            {"type": "meter_rent", "label": "Meter rent", "amount": 0},
            {"type": "bogus", "label": "X", "amount": 5},
        ],
        "taxes": [{"type": "gst", "label": "Sales Tax", "amount": 520.21}],
        "payable_after_due_date": 100,
        "late_payment_amounts": [150, "200"],
        "consumption_history": [{"month": "Aug 2025", "units": 203}, {"month": "Jul 2025", "units": "239"}],
    }
    data = normalize_extraction(raw, "KESC_0008")
    assert data["provider"] == "KE"
    assert data["sanctioned_load_kw"] == 3
    assert data["bill_month"] == "2026-03"
    assert data["due_date"] == "2026-09-22"
    types = [c["type"] for c in data["charges"]]
    assert types == ["energy", "subsidy", "other"]  # zero line skipped, unknown type -> other
    assert data["charges"][1]["amount"] == -100  # subsidies negative
    assert data["payable_after_due_date"] == 200  # highest late amount
    assert [h["month"] for h in data["consumption_history"]] == ["2025-07", "2025-08"]

    level1 = to_level1(data)
    assert list(level1) == list(LEVEL1_KEYS)
    assert level1["charges"][0] == {"type": "energy", "amount": 2860.62}
    assert level1["arrears"] is None


def test_repair_known_layout_mistakes():
    from billdecoder.normalize import repair

    ke = repair(
        {
            "provider": "KE",
            "charges": [
                {"type": "fixed", "label": "", "amount": 1000},
                {"type": "energy", "label": "", "amount": 500},
                {"type": "other", "label": "Electricity Charges", "amount": 1500},
            ],
            "total_charges": 1500,
            "taxes": [],
            "payable_within_due_date": 17296.5,
        }
    )
    assert [c["amount"] for c in ke["charges"]] == [1000, 500]
    assert ke["payable_within_due_date"] == 17297

    wapda = repair(
        {
            "provider": "IESCO",
            "charges": [
                {"type": "energy", "label": "", "amount": 7711},
                {"type": "subsidy", "label": "", "amount": -1002},
                {"type": "fpa", "label": "", "amount": 599},
            ],
            "total_charges": None,
            "taxes": [],
            "current_bill": 8004,
            "arrears": None,
            "payable_within_due_date": 8603,
        }
    )
    assert wapda["total_charges"] == 6709
    assert wapda["arrears"] == 0
