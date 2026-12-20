import json
import pytest

from annotator.adapters import load_annotations_text, load_notes_text, parse_ref_event_rows
from annotator.models import validate_events


def _sample_it_event(**overrides) -> dict:
    base = {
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
    base.update(overrides)
    return base


def test_adapters_load_all_three_formats_identically():
    native_str = json.dumps({"casi": [{"case_id": "LAW1", "eventi": [_sample_it_event()]}]})
    en_jsonl = json.dumps(
        {
            "law_id": "LAW1",
            "events": [
                {
                    "sequence_id": 1,
                    "activity": "presentation",
                    "date": "1998-04-24",
                    "commissions": [],
                    "procedural_mode": None,
                    "sponsors": ["RONCHI"],
                    "has_co_sponsors": False,
                    "with_amendments": False,
                    "unified_bills": [],
                    "chamber": "camera",
                }
            ],
        }
    )
    ext_jsonl = json.dumps({"id": "LAW1", "output": {"events": [_sample_it_event()]}})

    d_nat, f_nat = load_annotations_text(native_str, valid_doc_ids={"LAW1"})
    d_en, f_en = load_annotations_text(en_jsonl, valid_doc_ids={"LAW1"})
    d_ext, f_ext = load_annotations_text(ext_jsonl, valid_doc_ids={"LAW1"})

    assert (f_nat, f_en, f_ext) == ("native", "preparatory_work_jsonl", "extraction_jsonl")
    assert d_nat == d_en == d_ext
    assert list(d_en["LAW1"][0].keys()) == list(_sample_it_event().keys())


def test_adapter_rejects_bad_format_and_unknown_ids():
    with pytest.raises(ValueError, match="Unrecognized"):
        load_annotations_text('{"wrong": 123}')

    native_str = json.dumps({"casi": [{"case_id": "UNKNOWN", "eventi": [_sample_it_event()]}]})
    with pytest.raises(ValueError, match="UNKNOWN"):
        load_annotations_text(native_str, valid_doc_ids={"LAW1"})


def test_adapter_preserves_missing_keys_for_schema_validation():
    broken = _sample_it_event()
    del broken["sede"]
    data, _ = load_annotations_text(json.dumps({"casi": [{"case_id": "LAW1", "eventi": [broken]}]}))
    assert "sede" not in data["LAW1"][0]
    errs = validate_events(data["LAW1"])
    assert any("sede" in msg for _, msg in errs)


def test_notes_loader_and_row_ranges():
    assert parse_ref_event_rows("") == []
    assert parse_ref_event_rows("3") == [2]
    assert parse_ref_event_rows("2-4") == [1, 2, 3]

    csv_text = (
        "law_id,ref_event,pred_event,attribute,verdict,note\n"
        "LAW1,1,,date,wrong,Check date\n"
        "LAW1,,,activity,missing,Missing approval\n"
    )
    notes = load_notes_text(csv_text)
    assert len(notes["LAW1"]) == 2
    assert notes["LAW1"][0]["rows"] == [0]
    assert notes["LAW1"][1]["rows"] == []
