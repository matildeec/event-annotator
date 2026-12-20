"""Adapters for loading annotation files (native JSON, dataset JSONL, LLM extraction JSONL) and notes CSV."""

import csv
import io
import json
from pathlib import Path
from typing import Any

from annotator.vendored.text_rules import (
    ACTIVITY_TO_ITALIAN,
    FIELD_MAPPING_TO_ENGLISH,
    FIELD_MAPPING_TO_ITALIAN,
    PROCEDURAL_MODE_TO_ITALIAN,
)

ITALIAN_KEY_ORDER = tuple(FIELD_MAPPING_TO_ENGLISH.keys())


def to_italian_event(ev: dict[str, Any]) -> dict[str, Any]:
    """Traduce eventuali chiavi/valori inglesi nello schema italiano preservando l'ordine delle chiavi.
    Non riempie chiavi mancanti né elimina chiavi extra, così la validazione Pydantic le rileva.
    """
    if not isinstance(ev, dict):
        return ev

    mapped: dict[str, Any] = {}
    for k, v in ev.items():
        it_key = FIELD_MAPPING_TO_ITALIAN.get(k, k)
        mapped[it_key] = v

    if isinstance(mapped.get("activity"), str):
        low = mapped["activity"].strip().lower()
        if low in ACTIVITY_TO_ITALIAN:
            mapped["activity"] = ACTIVITY_TO_ITALIAN[low]

    if isinstance(mapped.get("sede"), str):
        low = mapped["sede"].strip().lower()
        if low in PROCEDURAL_MODE_TO_ITALIAN:
            mapped["sede"] = PROCEDURAL_MODE_TO_ITALIAN[low]

    is_english = any(k in FIELD_MAPPING_TO_ITALIAN and k not in FIELD_MAPPING_TO_ENGLISH for k in ev)
    if not is_english:
        return mapped

    ordered: dict[str, Any] = {}
    for k in ITALIAN_KEY_ORDER:
        if k in mapped:
            ordered[k] = mapped[k]
    for k, v in mapped.items():
        if k not in ordered:
            ordered[k] = v
    return ordered


def load_annotations_text(
    raw_text: str,
    valid_doc_ids: set[str] | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], str]:
    """Carica un file di annotazioni (JSON nativo, preparatory_work.jsonl o extraction JSONL).

    Ritorna (dict[case_id, list[event]], format_name).
    Solleva ValueError se il formato non è riconosciuto o contiene case_id assenti dal CSV testi.
    """
    text = raw_text.strip()
    if not text:
        raise ValueError("Annotation file is empty")

    # 1. Prova formato nativo JSON: {"casi": [{"case_id": ..., "eventi": [...]}]}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = None

    result: dict[str, list[dict[str, Any]]] = {}
    fmt: str | None = None

    if parsed is not None and isinstance(parsed, dict) and "casi" in parsed:
        if not isinstance(parsed["casi"], list):
            raise ValueError("Invalid native JSON: key 'casi' must be a list")
        fmt = "native"
        for idx, item in enumerate(parsed["casi"]):
            if not isinstance(item, dict) or "case_id" not in item or "eventi" not in item:
                raise ValueError(f"Invalid entry in 'casi' at index {idx}: expected keys 'case_id' and 'eventi'")
            if not isinstance(item["eventi"], list):
                raise ValueError(f"Invalid 'eventi' for case_id {item['case_id']!r}: expected list")
            doc_id = str(item["case_id"]).strip()
            result[doc_id] = [to_italian_event(ev) for ev in item["eventi"]]
    else:
        # 2. Prova JSONL: preparatory_work.jsonl (law_id + events) o extraction JSONL (id + output.events/eventi)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        for lineno, line in enumerate(lines, start=1):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at line {lineno}: {exc.msg}") from exc
            if not isinstance(rec, dict):
                raise ValueError(f"Invalid JSONL object at line {lineno}")

            if "law_id" in rec and "events" in rec and isinstance(rec["events"], list):
                if fmt is None:
                    fmt = "preparatory_work_jsonl"
                doc_id = str(rec["law_id"]).strip()
                events = rec["events"]
            elif "id" in rec and isinstance(rec.get("output"), dict):
                if fmt is None:
                    fmt = "extraction_jsonl"
                doc_id = str(rec["id"]).strip()
                out = rec["output"]
                events = out.get("events") if "events" in out else out.get("eventi")
                if not isinstance(events, list):
                    raise ValueError(f"Missing 'output.events'/'output.eventi' list at line {lineno} ({doc_id})")
            else:
                raise ValueError(
                    f"Unrecognized annotation format at line {lineno}: expected native 'casi' JSON, 'law_id'+'events', or 'id'+'output'"
                )
            result[doc_id] = [to_italian_event(ev) for ev in events]

    if fmt is None:
        raise ValueError("Unrecognized annotation file format")

    if valid_doc_ids is not None:
        unknown = sorted(set(result.keys()) - valid_doc_ids)
        if unknown:
            preview = ", ".join(unknown[:8])
            extra = f" (+{len(unknown) - 8})" if len(unknown) > 8 else ""
            raise ValueError(f"Annotation file contains document IDs not found in texts CSV: {preview}{extra}")

    return result, fmt


def load_annotations(path: Path, valid_doc_ids: set[str] | None = None) -> dict[str, list[dict[str, Any]]]:
    data, _ = load_annotations_text(path.read_text(encoding="utf-8-sig"), valid_doc_ids=valid_doc_ids)
    return data


def detect_format(path: Path) -> str:
    _, fmt = load_annotations_text(path.read_text(encoding="utf-8-sig"))
    return fmt


def parse_ref_event_rows(ref_event: str) -> list[int]:
    """Converte ref_event ('3', '3-5', '') in indici riga 0-based."""
    raw = (ref_event or "").strip()
    if not raw:
        return []
    if "-" in raw:
        parts = raw.split("-", 1)
        try:
            a, b = int(parts[0].strip()), int(parts[1].strip())
            if 1 <= a <= b:
                return [i - 1 for i in range(a, b + 1)]
        except ValueError:
            return []
    try:
        n = int(raw)
        return [n - 1] if n >= 1 else []
    except ValueError:
        return []


def load_notes_text(csv_text: str) -> dict[str, list[dict[str, Any]]]:
    """Legge un CSV note/audit/disaccordi (colonne doc_id o law_id, ref_event, pred_event, attribute, verdict, note)."""
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise ValueError("Notes CSV is empty")
    id_col = "doc_id" if "doc_id" in reader.fieldnames else ("law_id" if "law_id" in reader.fieldnames else None)
    if not id_col:
        raise ValueError("Notes CSV must contain column 'doc_id' or 'law_id'")

    notes_by_doc: dict[str, list[dict[str, Any]]] = {}
    for row in reader:
        doc_id = (row.get(id_col) or "").strip()
        if not doc_id:
            continue
        ref_raw = (row.get("ref_event") or "").strip()
        entry = {
            "ref_event": ref_raw,
            "rows": parse_ref_event_rows(ref_raw),
            "pred_event": (row.get("pred_event") or "").strip(),
            "attribute": (row.get("attribute") or "").strip(),
            "verdict": (row.get("verdict") or "").strip(),
            "note": (row.get("note") or "").strip(),
        }
        notes_by_doc.setdefault(doc_id, []).append(entry)
    return notes_by_doc


def load_notes(path: Path) -> dict[str, list[dict[str, Any]]]:
    return load_notes_text(path.read_text(encoding="utf-8-sig"))
