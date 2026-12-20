import csv
from pathlib import Path


def load_texts(
    csv_path: Path,
    id_column: str = "case_id",
    text_column: str = "lavori_preparatori",
) -> list[dict]:
    """Legge il CSV dei testi. Ritorna lista di {case_id, text, metadata}."""
    docs: list[dict] = []
    seen: set[str] = set()
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or id_column not in reader.fieldnames or text_column not in reader.fieldnames:
            raise ValueError(f"CSV must contain columns {id_column!r} and {text_column!r}")
        for row in reader:
            doc_id = (row[id_column] or "").strip()
            if not doc_id:
                continue
            if doc_id in seen:
                raise ValueError(f"Duplicate document id in CSV: {doc_id!r}")
            seen.add(doc_id)
            meta = {k: v for k, v in row.items() if k not in (id_column, text_column)}
            docs.append({"case_id": doc_id, "text": row[text_column] or "", "metadata": meta})
    return docs
