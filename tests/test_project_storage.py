from collections import Counter
import json
from pathlib import Path
import pytest

from annotator.project import assign_documents, create_project, load_project
from annotator.storage import (
    export_user_annotations,
    freeze_project,
    load_user_annotations,
    save_user_doc,
    sha256_file,
)


def _valid_event(doc_idx: int = 1) -> dict:
    return {
        "sequence_id": doc_idx,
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


def _write_demo_csv(path: Path) -> Path:
    path.write_text(
        "case_id,lavori_preparatori,legislature\n"
        'LAW1,"Camera dei deputati (atto n. 1): Presentato il 24 aprile 1998.",13\n'
        'LAW2,"Senato della Repubblica (atto n. 2): Presentato il 25 aprile 1998.",13\n',
        encoding="utf-8",
    )
    return path


def test_assign_documents_balanced_and_reproducible():
    docs = [f"LAW{i}" for i in range(6)]
    users = ["A", "B", "C", "D"]
    a1 = assign_documents(docs, users, per_doc=2, seed=42)
    a2 = assign_documents(docs, users, per_doc=2, seed=42)
    assert a1 == a2

    counts = Counter(d for assigned in a1.values() for d in assigned)
    assert set(counts.keys()) == set(docs)
    assert all(c == 2 for c in counts.values())
    assert all(len(v) == 3 for v in a1.values())


def test_mode_derivation(tmp_path: Path):
    csv_path = _write_demo_csv(tmp_path / "texts.csv")
    p_ann = load_project(create_project(csv_path, ["A"], tmp_path / "p_ann"))
    assert p_ann.mode == "annotate"
    assert p_ann.blind is True

    fake_ann = tmp_path / "gold.json"
    fake_ann.write_text('{"casi": []}', encoding="utf-8")
    p_rev = load_project(create_project(csv_path, ["R"], tmp_path / "p_rev", annotation_path=fake_ann))
    assert p_rev.mode == "review"
    assert p_rev.blind is False


def test_save_backup_export_and_freeze(tmp_path: Path):
    csv_path = _write_demo_csv(tmp_path / "texts.csv")
    out_dir = tmp_path / "proj"
    proj = load_project(create_project(csv_path, ["A"], out_dir))

    save_user_doc(out_dir, "A", "LAW1", [_valid_event(99)], spans=[], status={"status": "done"})
    # Second save creates .bak and renumbers sequence_id
    save_user_doc(out_dir, "A", "LAW2", [_valid_event(5)], spans=[], status={"status": "done"})

    assert (out_dir / "annotation_A.json.bak").exists()
    saved = load_user_annotations(out_dir, "A")
    assert saved["LAW1"][0]["sequence_id"] == 1
    assert saved["LAW2"][0]["sequence_id"] == 1

    exported = tmp_path / "exported_A.json"
    export_user_annotations(proj, "A", exported)
    raw = exported.read_text(encoding="utf-8")
    assert not raw.endswith("\n")
    parsed = json.loads(raw)
    assert [c["case_id"] for c in parsed["casi"]] == ["LAW1", "LAW2"]

    manifest_path = freeze_project(proj)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    frozen_file = out_dir / "frozen" / "annotation_A.json"
    assert frozen_file.exists()
    assert manifest["files"]["annotation_A.json"] == sha256_file(frozen_file)


def test_export_refuses_missing_or_invalid_docs(tmp_path: Path):
    csv_path = _write_demo_csv(tmp_path / "texts.csv")
    out_dir = tmp_path / "proj"
    proj = load_project(create_project(csv_path, ["A"], out_dir))

    # Only LAW1 saved, LAW2 has 0 events -> must fail
    save_user_doc(out_dir, "A", "LAW1", [_valid_event()])
    with pytest.raises(ValueError, match="LAW2"):
        export_user_annotations(proj, "A", tmp_path / "out.json")
