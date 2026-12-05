from billdecoder.explain import _TEXT, LANGUAGES, explain, explain_items
from billdecoder.schema import CHARGE_TYPES, TAX_TYPES


def test_every_line_type_has_both_languages():
    for line_type in (*CHARGE_TYPES, *TAX_TYPES):
        english, urdu = _TEXT[line_type]
        assert english and urdu


def test_explain_items_and_unknown_type():
    rows = explain_items([{"type": "gst", "label": "Sales Tax", "amount": 520.21}], LANGUAGES[1])
    assert rows == [{"Line": "Sales Tax", "Amount (PKR)": 520.21, "What it means": _TEXT["gst"][1]}]
    assert explain("not-a-type") == _TEXT["other"][0]
