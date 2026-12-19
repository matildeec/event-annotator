import csv
import itertools
import json
import random
from pathlib import Path
from typing import Literal

from pydantic import BaseModel


class TextsConfig(BaseModel):
    path: str
    id_column: str = "case_id"
    text_column: str = "lavori_preparatori"


class ProjectConfig(BaseModel):
    name: str
    texts: TextsConfig
    annotation: str | None = None
    notes: str | None = None
    mode: Literal["annotate", "review"]
    blind: bool
    assignments: dict[str, list[str]]
    output_dir: str
    seed: int | None = None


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


def create_project(
    texts_path: Path,
    users: list[str],
    output_dir: Path,
    annotation_path: Path | None = None,
    notes_path: Path | None = None,
    id_column: str = "case_id",
    text_column: str = "lavori_preparatori",
    per_doc: int | None = None,
    seed: int | None = None,
    name: str | None = None,
) -> Path:
    docs = load_texts(texts_path, id_column=id_column, text_column=text_column)
    doc_ids = [d["case_id"] for d in docs]
    assignments = assign_documents(doc_ids, users, per_doc=per_doc, seed=seed)

    output_dir.mkdir(parents=True, exist_ok=True)
    mode: Literal["annotate", "review"] = "review" if annotation_path else "annotate"
    cfg = ProjectConfig(
        name=name or output_dir.name,
        texts=TextsConfig(path=str(texts_path.resolve()), id_column=id_column, text_column=text_column),
        annotation=str(annotation_path.resolve()) if annotation_path else None,
        notes=str(notes_path.resolve()) if notes_path else None,
        mode=mode,
        blind=(annotation_path is None),
        assignments=assignments,
        output_dir=str(output_dir.resolve()),
        seed=seed,
    )
    project_file = output_dir / "project.json"
    project_file.write_text(json.dumps(cfg.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
    return project_file


def load_project(project_file: Path) -> ProjectConfig:
    data = json.loads(project_file.read_text(encoding="utf-8"))
    return ProjectConfig.model_validate(data)