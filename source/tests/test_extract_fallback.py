from types import SimpleNamespace

from billdecoder import cache, extract
from billdecoder.errors import ModelError

# Charges don't add up to the printed total, so a re-read is triggered.
FIRST_READ = {
    "provider": "LESCO",
    "charges": [{"type": "energy", "label": "Cost", "amount": 100}],
    "total_charges": 150,
    "current_bill": 150,
}
IMAGE = SimpleNamespace(sha256="abc")


def _no_cache(monkeypatch):
    monkeypatch.setattr(cache, "get", lambda *a, **k: None)
    monkeypatch.setattr(cache, "put", lambda *a, **k: None)


def test_failed_reread_keeps_first_read(monkeypatch):
    _no_cache(monkeypatch)
    monkeypatch.setattr(extract, "_first_pass", lambda image, bill_id: dict(FIRST_READ))

    def fail(*args, **kwargs):
        raise ModelError("cut off")

    monkeypatch.setattr(extract, "_verify_pass", fail)
    result = extract.extract_bill(IMAGE, "LESCO_0001")
    assert result.data["total_charges"] == 150
    assert result.issues and not result.verified


def test_reread_used_when_it_lines_up(monkeypatch):
    _no_cache(monkeypatch)
    monkeypatch.setattr(extract, "_first_pass", lambda image, bill_id: dict(FIRST_READ))
    fixed = dict(FIRST_READ, charges=[{"type": "energy", "label": "Cost", "amount": 150}])
    monkeypatch.setattr(extract, "_verify_pass", lambda *a: fixed)
    result = extract.extract_bill(IMAGE, "LESCO_0001")
    assert result.data["charges"][0]["amount"] == 150
    assert result.verified and not any(i.field == "charges" for i in result.issues)


def test_reread_that_blanks_a_value_is_rejected(monkeypatch):
    _no_cache(monkeypatch)
    monkeypatch.setattr(extract, "_first_pass", lambda image, bill_id: dict(FIRST_READ))
    monkeypatch.setattr(extract, "_verify_pass", lambda *a: dict(FIRST_READ, total_charges=None))
    # KE: no layout rule fills a blank total, so the blanked re-read must be rejected on its own merits.
    result = extract.extract_bill(IMAGE, "KESC_0001")
    assert result.data["total_charges"] == 150


def test_answers_split_into_smaller_groups_when_all_at_once_fails(monkeypatch):
    from billdecoder import answer

    calls = []

    def fake_group(data, facts, questions, image):
        calls.append(len(questions))
        if len(questions) > 6:
            raise ModelError("cut off")
        return [answer.Answer(qid, q, f"answer {qid}", []) for qid, q in questions]

    monkeypatch.setattr(answer, "_answer_group", fake_group)
    questions = [(f"Q{i}", f"question {i}") for i in range(1, 13)]
    result = answer.answer_questions({}, {}, questions)
    assert [a.question_id for a in result] == [q for q, _ in questions]
    assert calls == [12, 6, 6]


def test_payable_check_allows_separately_added_fpa():
    from billdecoder.validate import check_bill

    data = {
        "charges": [{"type": "energy", "amount": 29807}, {"type": "fpa", "amount": 370.76}],
        "current_bill": 38323,
        "arrears": 31203,
        "payable_within_due_date": 69897,
    }
    data["total_charges"] = 29807
    assert check_bill(data) == []
