from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from annotator.adapters import load_annotations
from annotator.checks import check_warnings
from annotator.models import validate_events
from annotator.project import load_texts


def atomic_write_text(path: Path, content: str) -> None:
    """Scrive in modo atomico (file temporaneo + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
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


def validate_annotation_file(
    texts_path: Path,
    annotation_path: Path,
    id_column: str = "case_id",
    text_column: str = "lavori_preparatori",
) -> tuple[list[dict], list[dict]]:
    """Controlla un file consegnato da un annotatore contro il suo CSV.
    Ritorna (errori, avvisi) come liste di {case_id, row, message}; ogni legge del CSV deve avere eventi validi.
    """
    doc_ids = [d["case_id"] for d in load_texts(texts_path, id_column, text_column)]
    annotations = load_annotations(annotation_path, valid_doc_ids=set(doc_ids))
    errors: list[dict] = []
    warnings: list[dict] = []
    for doc_id in doc_ids:
        events = annotations.get(doc_id, [])
        errors += [{"case_id": doc_id, "row": r, "message": m} for r, m in validate_events(events)]
        warnings += [{"case_id": doc_id, "row": r, "message": m} for r, m in check_warnings(events, case_id=doc_id)]
    return errors, warnings


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_files(files: list[Path], out_dir: Path) -> Path:
    """Copia i file di annotazione consegnati in out_dir e registra gli SHA-256 in manifest.json."""
    if not files:
        raise ValueError("No annotation files to freeze")
    out_dir.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, str] = {}
    for src in files:
        if src.name in hashes:
            raise ValueError(f"Duplicate file name: {src.name}")
        dst = out_dir / src.name
        shutil.copy2(src, dst)
        hashes[src.name] = sha256_file(dst)
    manifest = {"frozen_at": datetime.now(timezone.utc).isoformat(), "files": hashes}
    manifest_path = out_dir / "manifest.json"
    atomic_write_text(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False))
    return manifest_path
