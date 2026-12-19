from pathlib import Path
import re
import threading
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from annotator.checks import check_warnings, find_date_entries, find_date_spans
from annotator.models import ACTIVITIES, CHAMBERS, SEDI, validate_events
from annotator.project import ProjectConfig, create_project, load_project, load_texts
from annotator.segment import segment_text
from annotator.storage import (
    build_draft_payload,
    build_export_payload,
    load_user_annotations,
    load_user_spans,
    load_user_status,
    save_user_doc,
    user_paths,
)

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
GUIDELINES_PATH = PACKAGE_DIR / "guidelines.md"
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class DocSavePayload(BaseModel):
    events: list[dict[str, Any]]
    spans: list[dict[str, Any]] | None = None
    status: dict[str, Any] | None = None


class ValidatePayload(BaseModel):
    doc_id: str | None = None
    events: list[dict[str, Any]]
    spans: list[dict[str, Any]] | None = None


class UploadProjectPayload(BaseModel):
    name: str
    user: str = "ME"
    filename: str = "texts.csv"
    csv_text: str
    id_column: str = "case_id"
    text_column: str = "lavori_preparatori"


class OpenProjectPayload(BaseModel):
    name: str
    user: str


def _format_issues(issues: list[tuple[int | None, str]]) -> list[dict[str, Any]]:
    return [{"row": row, "message": msg} for row, msg in issues]


def _sanitize_slug(raw: str, label: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", raw.strip()).strip("_")
    if not cleaned or not SAFE_NAME_RE.match(cleaned):
        raise HTTPException(status_code=400, detail=f"Invalid {label}: use letters, digits, '-' or '_'")
    return cleaned


class _SessionState:
    def __init__(self, locked: bool, workspace_dir: Path | None = None) -> None:
        self.locked = locked
        self.workspace_dir = workspace_dir
        self.project: ProjectConfig | None = None
        self.user: str | None = None
        self.out_dir: Path | None = None
        self.docs_by_id: dict[str, dict] = {}
        self.doc_order: list[str] = []

    def activate(self, project_path: Path, user: str) -> None:
        cfg = load_project(project_path)
        if user not in cfg.assignments:
            raise ValueError(f"User {user!r} not in project assignments")
        assigned_set = set(cfg.assignments[user])
        all_docs = load_texts(
            Path(cfg.texts.path),
            id_column=cfg.texts.id_column,
            text_column=cfg.texts.text_column,
        )
        self.project = cfg
        self.user = user
        self.out_dir = Path(cfg.output_dir)
        self.docs_by_id = {d["case_id"]: d for d in all_docs if d["case_id"] in assigned_set}
        self.doc_order = [d["case_id"] for d in all_docs if d["case_id"] in assigned_set]

    def clear(self) -> None:
        self.project = None
        self.user = None
        self.out_dir = None
        self.docs_by_id = {}
        self.doc_order = []


def create_app(
    project_path: Path | None = None,
    user: str | None = None,
    workspace_dir: Path | None = None,
) -> FastAPI:
    locked = project_path is not None
    state = _SessionState(locked=locked, workspace_dir=workspace_dir)
    if project_path is not None:
        if not user:
            raise ValueError("user is required when project_path is provided")
        state.activate(project_path, user)
    elif workspace_dir is not None:
        workspace_dir.mkdir(parents=True, exist_ok=True)

    save_lock = threading.Lock()
    app = FastAPI(title="Event Annotator")

    def _require_active() -> tuple[ProjectConfig, str, Path]:
        if not state.project or not state.user or not state.out_dir:
            raise HTTPException(status_code=400, detail="No active project loaded")
        return state.project, state.user, state.out_dir

    def _require_doc(doc_id: str) -> dict:
        _, active_user, _ = _require_active()
        if doc_id not in state.docs_by_id:
            raise HTTPException(status_code=403, detail=f"Document {doc_id!r} is not assigned to user {active_user!r}")
        return state.docs_by_id[doc_id]

    def _require_unlocked() -> Path:
        if state.locked or state.workspace_dir is None:
            raise HTTPException(status_code=403, detail="Project switching is disabled in locked mode")
        return state.workspace_dir

    @app.get("/api/projects")
    def list_projects() -> dict[str, Any]:
        if state.locked or state.workspace_dir is None:
            return {"locked": True, "active": state.project is not None, "projects": []}
        items = []
        if state.workspace_dir.exists():
            for pfile in sorted(state.workspace_dir.glob("*/project.json")):
                try:
                    cfg = load_project(pfile)
                    items.append(
                        {
                            "name": pfile.parent.name,
                            "label": cfg.name,
                            "mode": cfg.mode,
                            "users": list(cfg.assignments.keys()),
                            "num_docs": len(next(iter(cfg.assignments.values()), [])),
                        }
                    )
                except Exception:
                    continue
        return {
            "locked": False,
            "active": state.project is not None,
            "workspace": str(state.workspace_dir),
            "projects": items,
        }

    @app.post("/api/projects/upload")
    def upload_project(payload: UploadProjectPayload) -> dict[str, Any]:
        ws = _require_unlocked()
        proj_slug = _sanitize_slug(payload.name, "project name")
        user_slug = _sanitize_slug(payload.user, "user id")
        proj_dir = (ws / proj_slug).resolve()
        if proj_dir.parent != ws.resolve():
            raise HTTPException(status_code=400, detail="Invalid project directory")
        if (proj_dir / "project.json").exists():
            raise HTTPException(status_code=409, detail=f"Project {proj_slug!r} already exists; open it or pick a new name")

        proj_dir.mkdir(parents=True, exist_ok=True)
        csv_name = _sanitize_slug(Path(payload.filename).stem or "texts", "filename") + ".csv"
        csv_path = proj_dir / csv_name
        csv_path.write_text(payload.csv_text, encoding="utf-8")

        try:
            pfile = create_project(
                texts_path=csv_path,
                users=[user_slug],
                output_dir=proj_dir,
                id_column=payload.id_column,
                text_column=payload.text_column,
                name=proj_slug,
            )
            state.activate(pfile, user_slug)
        except ValueError as exc:
            csv_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(exc))

        return {"ok": True, "name": proj_slug, "user": user_slug}

    @app.post("/api/projects/open")
    def open_project(payload: OpenProjectPayload) -> dict[str, Any]:
        ws = _require_unlocked()
        proj_slug = _sanitize_slug(payload.name, "project name")
        pfile = (ws / proj_slug / "project.json").resolve()
        if pfile.parent.parent != ws.resolve() or not pfile.exists():
            raise HTTPException(status_code=404, detail=f"Project {proj_slug!r} not found")
        try:
            state.activate(pfile, payload.user)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "name": proj_slug, "user": payload.user}

    @app.post("/api/projects/close")
    def close_project() -> dict[str, Any]:
        _require_unlocked()
        state.clear()
        return {"ok": True}

    @app.get("/api/project")
    def get_project() -> dict[str, Any]:
        project, active_user, out_dir = _require_active()
        statuses = load_user_status(out_dir, active_user)
        docs_summary = [
            {
                "case_id": doc_id,
                "metadata": state.docs_by_id[doc_id]["metadata"],
                "status": statuses.get(doc_id, {}).get("status", "todo"),
                "uncertain": statuses.get(doc_id, {}).get("uncertain", False),
            }
            for doc_id in state.doc_order
        ]
        guidelines = GUIDELINES_PATH.read_text(encoding="utf-8") if GUIDELINES_PATH.exists() else ""
        return {
            "name": project.name,
            "user": active_user,
            "mode": project.mode,
            "blind": project.blind,
            "locked": state.locked,
            "output_file": str(user_paths(out_dir, active_user)["annotations"]),
            "enums": {
                "activities": list(ACTIVITIES),
                "sedi": list(SEDI),
                "chambers": list(CHAMBERS),
            },
            "documents": docs_summary,
            "guidelines": guidelines,
        }

    @app.get("/api/doc/{doc_id}")
    def get_doc(doc_id: str) -> dict[str, Any]:
        _, active_user, out_dir = _require_active()
        doc = _require_doc(doc_id)
        events = load_user_annotations(out_dir, active_user).get(doc_id, [])
        spans = load_user_spans(out_dir, active_user).get(doc_id, [])
        status = load_user_status(out_dir, active_user).get(
            doc_id, {"status": "todo", "uncertain": False, "note": ""}
        )
        errors = validate_events(events) if events else []
        warnings = check_warnings(events, text=doc["text"], spans=spans, case_id=doc_id)
        return {
            "case_id": doc_id,
            "text": doc["text"],
            "metadata": doc["metadata"],
            "sections": segment_text(doc["text"]),
            "date_spans": find_date_spans(doc["text"]),
            "date_entries": find_date_entries(doc["text"]),
            "events": events,
            "spans": spans,
            "status": status,
            "validation": {
                "errors": _format_issues(errors),
                "warnings": _format_issues(warnings),
            },
        }

    @app.put("/api/doc/{doc_id}")
    def put_doc(doc_id: str, payload: DocSavePayload) -> dict[str, Any]:
        _, active_user, out_dir = _require_active()
        doc = _require_doc(doc_id)
        errors = validate_events(payload.events)
        warnings = check_warnings(payload.events, text=doc["text"], spans=payload.spans, case_id=doc_id)

        status_to_save = dict(payload.status) if payload.status is not None else None
        done_blocked = False
        if status_to_save and status_to_save.get("status") == "done" and errors:
            status_to_save["status"] = "in_progress"
            done_blocked = True

        with save_lock:
            numbered = save_user_doc(
                out_dir,
                active_user,
                doc_id,
                payload.events,
                spans=payload.spans,
                status=status_to_save,
                doc_order=state.doc_order,
            )
            saved_status = load_user_status(out_dir, active_user).get(doc_id, {})

        return {
            "saved": True,
            "done_blocked": done_blocked,
            "events": numbered,
            "status": saved_status,
            "validation": {
                "errors": _format_issues(errors),
                "warnings": _format_issues(warnings),
            },
        }

    @app.post("/api/validate")
    def post_validate(payload: ValidatePayload) -> dict[str, Any]:
        text = ""
        if payload.doc_id is not None:
            text = _require_doc(payload.doc_id)["text"]
        errors = validate_events(payload.events)
        warnings = check_warnings(payload.events, text=text, spans=payload.spans, case_id=payload.doc_id or "")
        return {
            "errors": _format_issues(errors),
            "warnings": _format_issues(warnings),
        }

    @app.get("/api/export")
    def export_json(draft: bool = False):
        project, active_user, _ = _require_active()
        if draft:
            content = build_draft_payload(project, active_user)
            return Response(
                content=content,
                media_type="application/json; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="draft_annotation_{active_user}.json"'},
            )
        content, errors = build_export_payload(project, active_user)
        if errors or content is None:
            return JSONResponse(status_code=400, content={"valid": False, "errors": errors})
        return Response(
            content=content,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="annotation_{active_user}.json"'},
        )

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index():
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            return {"status": "ok", "message": "Frontend not built yet. Visit /docs to test the API."}
        return FileResponse(index_file)

    return app
