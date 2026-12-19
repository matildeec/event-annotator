from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from annotator.models import validate_events
from annotator.project import ProjectConfig, load_texts


def atomic_write_text(path: Path, content: str) -> None:
    """Scrive in modo atomico (file temporaneo + os.replace) mantenendo un .bak."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))

    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def format_annotation_json(casi: list[dict]) -> str:
    """Formato byte-compatibile con gold_standard.json (indent 2, UTF-8, senza newline finale)."""
    return json.dumps({"casi": casi}, indent=2, ensure_ascii=False)


def _read_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def user_paths(output_dir: Path, user: str) -> dict[str, Path]:
    return {
        "annotations": output_dir / f"annotation_{user}.json",
        "spans": output_dir / f"spans_{user}.json",
        "status": output_dir / f"status_{user}.json",
    }


def load_user_annotations(output_dir: Path, user: str) -> dict[str, list[dict]]:
    data = _read_json(user_paths(output_dir, user)["annotations"], {"casi": []})
    return {c["case_id"]: c["eventi"] for c in data.get("casi", [])}


def load_user_spans(output_dir: Path, user: str) -> dict[str, list[dict]]:
    return _read_json(user_paths(output_dir, user)["spans"], {})


def load_user_status(output_dir: Path, user: str) -> dict[str, dict]:
    return _read_json(user_paths(output_dir, user)["status"], {})


def renumber_events(events: list[dict]) -> list[dict]:
    return [{**ev, "sequence_id": i} for i, ev in enumerate(events, start=1)]


def save_user_doc(
    output_dir: Path,
    user: str,
    doc_id: str,
    events: list[dict],
    spans: list[dict] | None = None,
    status: dict | None = None,
    doc_order: list[str] | None = None,
) -> list[dict]:
    """Salva eventi (rinumerando sequence_id) e sidecar per un singolo documento."""
    paths = user_paths(output_dir, user)
    numbered = renumber_events(events)

    all_ann = load_user_annotations(output_dir, user)
    all_ann[doc_id] = numbered
    ordered_ids = [d for d in (doc_order or list(all_ann.keys())) if d in all_ann]
    for d in all_ann:
        if d not in ordered_ids:
            ordered_ids.append(d)
    casi = [{"case_id": d, "eventi": all_ann[d]} for d in ordered_ids]
    atomic_write_text(paths["annotations"], format_annotation_json(casi))

    if spans is not None:
        all_spans = load_user_spans(output_dir, user)
        all_spans[doc_id] = spans
        atomic_write_text(paths["spans"], json.dumps(all_spans, indent=2, ensure_ascii=False))

    if status is not None:
        all_status = load_user_status(output_dir, user)
        now = datetime.now(timezone.utc).isoformat()
        prev = all_status.get(doc_id, {})
        all_status[doc_id] = {
            "status": status.get("status", prev.get("status", "in_progress")),
            "uncertain": bool(status.get("uncertain", prev.get("uncertain", False))),
            "note": str(status.get("note", prev.get("note", ""))),
            "started_at": prev.get("started_at", now),
            "updated_at": now,
        }
        atomic_write_text(paths["status"], json.dumps(all_status, indent=2, ensure_ascii=False))

    return numbered


def build_export_payload(project: ProjectConfig, user: str) -> tuple[str | None, list[dict]]:
    """Valida tutti i documenti assegnati all'utente.
    Ritorna (json_str, []) se valido, altrimenti (None, lista_errori).
    """
    if user not in project.assignments:
        raise ValueError(f"Unknown user: {user!r}")
    out_dir = Path(project.output_dir)
    assigned_set = set(project.assignments[user])
    csv_docs = load_texts(Path(project.texts.path), project.texts.id_column, project.texts.text_column)
    ordered_ids = [d["case_id"] for d in csv_docs if d["case_id"] in assigned_set]

    all_ann = load_user_annotations(out_dir, user)
    errors: list[dict] = []
    casi: list[dict] = []

    for doc_id in ordered_ids:
        events = renumber_events(all_ann.get(doc_id, []))
        errs = validate_events(events)
        if errs:
            for row, msg in errs:
                errors.append({"case_id": doc_id, "row": row, "message": msg})
        else:
            casi.append({"case_id": doc_id, "eventi": events})

    if errors:
        return None, errors
    return format_annotation_json(casi), []


def build_draft_payload(project: ProjectConfig, user: str) -> str:
    """Costruisce il JSON di bozza (non validato) con i documenti finora annotati."""
    if user not in project.assignments:
        raise ValueError(f"Unknown user: {user!r}")
    out_dir = Path(project.output_dir)
    assigned_set = set(project.assignments[user])
    csv_docs = load_texts(Path(project.texts.path), project.texts.id_column, project.texts.text_column)
    ordered_ids = [d["case_id"] for d in csv_docs if d["case_id"] in assigned_set]
    all_ann = load_user_annotations(out_dir, user)
    casi = [
        {"case_id": doc_id, "eventi": renumber_events(all_ann[doc_id])}
        for doc_id in ordered_ids
        if all_ann.get(doc_id)
    ]
    return format_annotation_json(casi)


def export_user_annotations(project: ProjectConfig, user: str, output_path: Path) -> Path:
    """Valida tutti i documenti assegnati all'utente ed esporta il JSON finale."""
    content, errors = build_export_payload(project, user)
    if errors or content is None:
        lines = [
            f"{e['case_id']} row {e['row']}: {e['message']}" if e["row"] is not None else f"{e['case_id']}: {e['message']}"
            for e in errors
        ]
        raise ValueError("Export aborted due to validation errors:\n" + "\n".join(lines))

    atomic_write_text(output_path, content)
    return output_path


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_project(project: ProjectConfig) -> Path:
    """Copia i file annotation_<ID>.json in frozen/ e registra gli SHA-256 in manifest.json."""
    out_dir = Path(project.output_dir)
    frozen_dir = out_dir / "frozen"
    frozen_dir.mkdir(parents=True, exist_ok=True)

    hashes: dict[str, str] = {}
    for user in project.assignments:
        src = user_paths(out_dir, user)["annotations"]
        if src.exists():
            dst = frozen_dir / src.name
            shutil.copy2(src, dst)
            hashes[src.name] = sha256_file(dst)

    if not hashes:
        raise ValueError("No annotation files found to freeze")

    manifest = {
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "files": hashes,
    }
    manifest_path = frozen_dir / "manifest.json"
    atomic_write_text(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False))
    return manifest_path