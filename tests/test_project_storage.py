from collections import Counter
import csv
import json
from pathlib import Path

import pytest

from annotator.models import validate_events
from annotator.project import assign_documents, split_texts
from annotator.storage import format_annotation_json, freeze_files, sha256_file, validate_annotation_file

FIXTURES = Path(__file__).parent / "fixtures"


def _valid_event(**overrides) -> dict:
    ev = {
        "sequence_id": 1,
        "activity": "presentazione",
        "date": "1998-04-24",
        "commissions": [],
        "sede": None,
        "persons": ["RONCHI"],
        "co_firmatari": False,
        "con_modificazioni": False,
        "atti_unificati": [],
        "chamber": "camera",
    }
    ev.update(overrides)
    return ev


def _write_demo_csv(path: Path) -> Path:
    path.write_text(
        "case_id,lavori_preparatori,legislature\n"
        'LAW1,"Camera dei deputati (atto n. 1): Presentato il 24 aprile 1998.",13\n'
        'LAW2,"Senato della Repubblica (atto n. 2): Presentato, ""con virgolette"",\nil 25 aprile 1998.",13\n'
        'LAW3,"Camera dei deputati (atto n. 3): Presentato il 26 aprile 1998.",13\n',
        encoding="utf-8",
    )
    return path


def test_assign_documents_balanced_and_reproducible():
    docs = [f"LAW{i}" for i in range(6)]
    users = ["A", "B", "C", "D"]
    a1 = assign_documents(docs, users, per_doc=2, seed=42)
    assert a1 == assign_documents(docs, users, per_doc=2, seed=42)
    counts = Counter(d for assigned in a1.values() for d in assigned)
    assert set(counts) == set(docs)
    assert all(c == 2 for c in counts.values())
    assert all(len(v) == 3 for v in a1.values())


def test_split_writes_one_csv_per_user_preserving_rows(tmp_path: Path):
    src = _write_demo_csv(tmp_path / "all.csv")
    assignments = split_texts(src, ["A", "B"], tmp_path / "out", per_doc=1, seed=1)
    with src.open(encoding="utf-8", newline="") as f:
        original = {r["case_id"]: r for r in csv.DictReader(f)}

    seen = []
    for user in ("A", "B"):
        with (tmp_path / "out" / f"texts_{user}.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        assert [r["case_id"] for r in rows] == [d for d in original if d in assignments[user]]  # ordine del CSV
        assert all(r == original[r["case_id"]] for r in rows)  # testo identico, offset invariati
        seen += [r["case_id"] for r in rows]
    assert sorted(seen) == ["LAW1", "LAW2", "LAW3"]
    record = json.loads((tmp_path / "out" / "assignments.json").read_text(encoding="utf-8"))
    assert record["assignments"] == assignments and record["seed"] == 1


def test_validate_requires_every_document_and_valid_events(tmp_path: Path):
    texts = _write_demo_csv(tmp_path / "texts.csv")
    ann = tmp_path / "annotation_A.json"

    ann.write_text(format_annotation_json([{"case_id": "LAW1", "eventi": [_valid_event()]}]), encoding="utf-8")
    errors, _ = validate_annotation_file(texts, ann)
    assert {e["case_id"] for e in errors} == {"LAW2", "LAW3"}

    casi = [{"case_id": d, "eventi": [_valid_event()]} for d in ("LAW1", "LAW2", "LAW3")]
    ann.write_text(format_annotation_json(casi), encoding="utf-8")
    assert validate_annotation_file(texts, ann)[0] == []

    ann.write_text(format_annotation_json([{"case_id": "NOPE", "eventi": []}]), encoding="utf-8")
    with pytest.raises(ValueError, match="NOPE"):
        validate_annotation_file(texts, ann)


def test_validate_accepts_browser_draft_file(tmp_path: Path):
    texts = _write_demo_csv(tmp_path / "texts.csv")
    draft = {
        "user": "A",
        "spans": {},
        "status": {},
        "format": "event-annotator-work",
        "version": 1,
        "casi": [{"case_id": d, "eventi": [_valid_event()]} for d in ("LAW1", "LAW2", "LAW3")],
    }
    ann = tmp_path / "bozza_A.json"
    ann.write_text(json.dumps(draft), encoding="utf-8")
    assert validate_annotation_file(texts, ann)[0] == []


def test_format_is_byte_compatible(tmp_path: Path):
    raw = format_annotation_json([{"case_id": "LAW1", "eventi": [_valid_event(persons=["NICOLÒ"])]}])
    assert not raw.endswith("\n")
    assert "NICOLÒ" in raw


def test_freeze_copies_files_with_manifest(tmp_path: Path):
    a = tmp_path / "annotation_A.json"
    a.write_text("{}", encoding="utf-8")
    manifest = json.loads(freeze_files([a], tmp_path / "frozen").read_text(encoding="utf-8"))
    assert manifest["files"]["annotation_A.json"] == sha256_file(tmp_path / "frozen" / "annotation_A.json")


@pytest.mark.parametrize("case", json.loads((FIXTURES / "validation_cases.json").read_text(encoding="utf-8")), ids=lambda c: c["name"])
def test_shared_validation_cases(case):
    """Gli stessi casi girano in tests/logic.test.mjs: Python e browser devono essere d'accordo."""
    assert (validate_events([case["event"]]) == []) == case["valid"]
