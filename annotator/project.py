import csv
import itertools
import json
import random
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


def assign_documents(
    doc_ids: list[str],
    users: list[str],
    per_doc: int | None = None,
    seed: int | None = None,
) -> dict[str, list[str]]:
    """Assegna i documenti agli annotatori. Con per_doc=k, ogni documento va a k annotatori."""
    if not users:
        raise ValueError("At least one user is required")
    if per_doc is None or per_doc >= len(users):
        return {u: list(doc_ids) for u in users}
    if per_doc < 1:
        raise ValueError("per_doc must be >= 1")

    rng = random.Random(seed)
    shuffled_users = list(users)
    rng.shuffle(shuffled_users)
    shuffled_docs = list(doc_ids)
    rng.shuffle(shuffled_docs)

    if len(shuffled_users) % per_doc == 0:
        groups = [shuffled_users[i : i + per_doc] for i in range(0, len(shuffled_users), per_doc)]
    else:
        groups = list(itertools.combinations(shuffled_users, per_doc))
        rng.shuffle(groups)

    assignments: dict[str, list[str]] = {u: [] for u in users}
    for idx, doc_id in enumerate(shuffled_docs):
        for user in groups[idx % len(groups)]:
            assignments[user].append(doc_id)
    return assignments


def split_texts(
    texts_path: Path,
    users: list[str],
    out_dir: Path,
    per_doc: int | None = None,
    seed: int | None = None,
    id_column: str = "case_id",
    text_column: str = "lavori_preparatori",
) -> dict[str, list[str]]:
    """Scrive texts_<ID>.csv per ciascun annotatore (solo le sue leggi, righe e colonne invariate) e assignments.json."""
    doc_ids = [d["case_id"] for d in load_texts(texts_path, id_column, text_column)]  # controlla colonne e duplicati
    with texts_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    assignments = assign_documents(doc_ids, users, per_doc=per_doc, seed=seed)

    out_dir.mkdir(parents=True, exist_ok=True)
    for user, assigned in assignments.items():
        keep = set(assigned)
        with (out_dir / f"texts_{user}.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(r for r in rows if (r[id_column] or "").strip() in keep)
    record = {"source": texts_path.name, "users": users, "per_doc": per_doc, "seed": seed, "assignments": assignments}
    (out_dir / "assignments.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return assignments
