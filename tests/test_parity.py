"""Parity and drift tests against TheItalianLawmakingProcessDataset (gated on DATASET_REPO)."""

import importlib.util
import json
import os
from pathlib import Path
import pytest

from annotator.adapters import load_annotations
from annotator.models import ACTIVITIES, CHAMBERS, SEDI, Event, validate_events
from annotator.storage import format_annotation_json

DATASET_REPO_ENV = os.environ.get("DATASET_REPO")
DATASET_REPO = Path(DATASET_REPO_ENV) if DATASET_REPO_ENV else None

pytestmark = pytest.mark.skipif(
    not DATASET_REPO or not DATASET_REPO.exists(),
    reason="Set DATASET_REPO=/path/to/TheItalianLawmakingProcessDataset to run parity tests",
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_vocabularies_match_dataset_config_eval():
    cfg = _load_module("dataset_config_eval", DATASET_REPO / "pipeline/03_evaluation/config_eval.py")
    assert set(ACTIVITIES) == cfg.ALLOWED_ACTIVITIES
    assert set(SEDI) | {None} == cfg.ALLOWED_SEDI
    assert set(CHAMBERS) == cfg.ALLOWED_CHAMBERS
    assert set(Event.model_fields.keys()) == set(cfg.REQUIRED_SCHEMA.keys())


def test_validation_parity_on_gold_standard():
    import sys

    eval_dir = str(DATASET_REPO / "pipeline/03_evaluation")
    if eval_dir not in sys.path:
        sys.path.insert(0, eval_dir)
    psc = _load_module(
        "dataset_psc",
        DATASET_REPO / "pipeline/03_evaluation/utils/prompt_schema_compliance.py",
    )

    gold_path = DATASET_REPO / "pipeline/data/gold_standard.json"
    gold = load_annotations(gold_path)

    ours_rejected: set[tuple[str, int]] = set()
    theirs_rejected: set[tuple[str, int]] = set()

    for case_id, events in gold.items():
        for row, _ in validate_events(events):
            if row is not None:
                ours_rejected.add((case_id, row))
        for idx, ev in enumerate(events):
            ok, _ = psc.verify_event_schema(ev)
            if not ok:
                theirs_rejected.add((case_id, idx))

    assert ours_rejected == theirs_rejected


def test_round_trip_byte_identical_on_gold_standard():
    gold_path = DATASET_REPO / "pipeline/data/gold_standard.json"
    raw_text = gold_path.read_text(encoding="utf-8")
    loaded = load_annotations(gold_path)
    casi = [{"case_id": cid, "eventi": evs} for cid, evs in loaded.items()]
    round_tripped = format_annotation_json(casi)
    assert round_tripped == raw_text


def test_adapters_load_published_jsonl_and_extraction_jsonl():
    prep_path = DATASET_REPO / "dataset/preparatory_work.jsonl"
    ext_path = DATASET_REPO / "pipeline/03_evaluation/extractions/extraction_few-shot_2026-08-13_19-59.jsonl"

    prep = load_annotations(prep_path)
    ext = load_annotations(ext_path)
    assert len(prep) > 1000
    assert len(ext) == 100
    # Spot-check translated Italian keys on preparatory_work.jsonl
    sample_evs = next(iter(prep.values()))
    assert sample_evs
    assert "sede" in sample_evs[0] and "persons" in sample_evs[0]
    assert validate_events(sample_evs) == []
