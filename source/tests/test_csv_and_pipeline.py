"""CSV round trip and the batch pipeline with the model call stubbed out."""

import csv
import json

from billdecoder import pipeline
from billdecoder.answer import Answer
from billdecoder.csv_io import json_cell, read_rows, write_rows
from billdecoder.extract import Extraction
from billdecoder.normalize import normalize_extraction
from validate_outputs import validate


def test_json_cell_quotes_are_doubled(tmp_path):
    path = tmp_path / "level1.csv"
    write_rows(path, ["bill_id", "json"], [{"bill_id": "KESC_0008", "json": json_cell({"provider": "KE", "x": [1]})}])
    text = path.read_text(encoding="utf-8")
    assert 'KESC_0008,"{""provider"":""KE"",""x"":[1]}"' in text
    _, rows = read_rows(path)
    assert json.loads(rows[0]["json"]) == {"provider": "KE", "x": [1]}


def _templates(tmp_path):
    tpl = tmp_path / "csv"
    tpl.mkdir()
    with open(tpl / "level1.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["bill_id", "json"])
        w.writerows([["KESC_0001", ""], ["LESCO_0002", ""]])
    with open(tpl / "level2.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["bill_id", "question_id", "question", "answer"])
        for b in ("KESC_0001", "LESCO_0002"):
            w.writerow([b, "Q1", "How much, in total?", ""])
            w.writerow([b, "Q2", 'Is "this" right?', ""])
    return tpl


def test_generate_outputs_never_leaves_empty_cells(tmp_path, monkeypatch):
    bills = tmp_path / "bills"
    bills.mkdir()
    (bills / "KESC_0001.png").write_bytes(b"x")  # LESCO_0002 is missing on purpose

    class FakeImage:
        sha256 = "x"

    monkeypatch.setattr(pipeline, "load_image", lambda p: FakeImage())
    monkeypatch.setattr(
        pipeline,
        "extract_bill",
        lambda img, bid: Extraction(bid, normalize_extraction({"current_bill": 100, "units_consumed": 10}, bid)),
    )
    monkeypatch.setattr(
        pipeline,
        "answer_questions",
        lambda data, facts, qs, img: [Answer(qid, q, f"Answer to {q}") for qid, q in qs],
    )

    tpl = _templates(tmp_path)
    out = tmp_path / "out"
    results = pipeline.generate_outputs(bills, tpl / "level1.csv", tpl / "level2.csv", out, workers=2)
    assert [r.bill_id for r in results] == ["KESC_0001", "LESCO_0002"]
    assert validate(tpl, out) == []

    _, l1 = read_rows(out / "level1.csv")
    assert json.loads(l1[0]["json"])["current_bill"] == 100
    assert json.loads(l1[1]["json"])["provider"] == "LESCO"  # unreadable bill still has every key
    _, l2 = read_rows(out / "level2.csv")
    assert l2[1]["question"] == 'Is "this" right?'
    assert "couldn't read this bill" in l2[2]["answer"]
