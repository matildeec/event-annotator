import json
from pathlib import Path

import pytest

from annotator.models import validate_events
from annotator.storage import format_annotation_json, validate_annotation_file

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


@pytest.mark.parametrize("case", json.loads((FIXTURES / "validation_cases.json").read_text(encoding="utf-8")), ids=lambda c: c["name"])
def test_shared_validation_cases(case):
    """Gli stessi casi girano in tests/logic.test.mjs: Python e browser devono essere d'accordo."""
    assert (validate_events([case["event"]]) == []) == case["valid"]
