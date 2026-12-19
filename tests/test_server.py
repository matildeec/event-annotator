from pathlib import Path
from fastapi.testclient import TestClient

from annotator.project import create_project
from annotator.server import create_app


def _setup_client(tmp_path: Path):
    csv_path = tmp_path / "texts.csv"
    csv_path.write_text(
        "case_id,lavori_preparatori,legislature\n"
        'LAW1,"Camera dei deputati (atto n. 1): Presentato il 24 aprile 1998.",13\n'
        'LAW2,"Senato della Repubblica (atto n. 2): Presentato il 25 aprile 1998.",13\n',
        encoding="utf-8",
    )
    proj_file = create_project(csv_path, users=["A", "B"], per_doc=1, seed=7, output_dir=tmp_path / "out")
    app = create_app(proj_file, user="A")
    client = TestClient(app)
    return client, proj_file


def _valid_event():
    return {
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


def test_project_and_blind_assignments(tmp_path: Path):
    client, _ = _setup_client(tmp_path)
    res = client.get("/api/project")
    assert res.status_code == 200
    body = res.json()
    assert body["user"] == "A"
    assert body["mode"] == "annotate"
    assert body["blind"] is True
    assert len(body["documents"]) == 1

    assigned_id = body["documents"][0]["case_id"]
    other_id = "LAW2" if assigned_id == "LAW1" else "LAW1"

    assert client.get(f"/api/doc/{assigned_id}").status_code == 200
    assert client.get(f"/api/doc/{other_id}").status_code == 403


def test_save_blocks_done_on_errors_and_persists_valid(tmp_path: Path):
    client, _ = _setup_client(tmp_path)
    doc_id = client.get("/api/project").json()["documents"][0]["case_id"]

    # Invalid event with status="done" -> saved, but status downgraded to in_progress
    bad_ev = _valid_event()
    bad_ev["sede"] = "referente"  # presentazione requires sede=null
    res = client.put(
        f"/api/doc/{doc_id}",
        json={"events": [bad_ev], "spans": [], "status": {"status": "done", "uncertain": False, "note": ""}},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["done_blocked"] is True
    assert data["status"]["status"] == "in_progress"
    assert len(data["validation"]["errors"]) >= 1

    # Valid event with status="done" -> accepted
    res2 = client.put(
        f"/api/doc/{doc_id}",
        json={
            "events": [_valid_event()],
            "spans": [{"sequence_id": 1, "spans": [[33, 62]]}],
            "status": {"status": "done", "uncertain": False, "note": "ok"},
        },
    )
    assert res2.status_code == 200
    assert res2.json()["done_blocked"] is False
    assert res2.json()["status"]["status"] == "done"

    # Reload from disk
    reloaded = client.get(f"/api/doc/{doc_id}").json()
    assert len(reloaded["events"]) == 1
    assert reloaded["status"]["note"] == "ok"


def test_validate_endpoint_and_path_traversal(tmp_path: Path):
    client, _ = _setup_client(tmp_path)
    doc_id = client.get("/api/project").json()["documents"][0]["case_id"]

    res = client.post("/api/validate", json={"doc_id": doc_id, "events": [_valid_event()], "spans": []})
    assert res.status_code == 200
    assert res.json()["errors"] == []

    # Path traversal refused
    assert client.get("/static/../server.py").status_code in (403, 404)
    assert client.get("/api/doc/..%2Fproject.json").status_code in (403, 404)

    # Locked mode refuses project switching/uploading
    assert client.post("/api/projects/close").status_code == 403
    assert client.post(
        "/api/projects/upload",
        json={"name": "hack", "user": "X", "filename": "a.csv", "csv_text": "case_id,lavori_preparatori\n"},
    ).status_code == 403


def test_launcher_upload_resume_and_export(tmp_path: Path):
    ws = tmp_path / "workspace"
    app = create_app(project_path=None, user=None, workspace_dir=ws)
    client = TestClient(app)

    # Initially no active project
    info = client.get("/api/projects").json()
    assert info["locked"] is False
    assert info["active"] is False
    assert info["projects"] == []

    # Upload CSV from UI
    csv_text = (
        "case_id,lavori_preparatori,legislature\n"
        'LAW1,"Camera dei deputati (atto n. 1): Presentato il 24 aprile 1998.",13\n'
    )
    up = client.post(
        "/api/projects/upload",
        json={"name": "my_laws", "user": "ME", "filename": "sample.csv", "csv_text": csv_text},
    )
    assert up.status_code == 200
    assert (ws / "my_laws" / "project.json").exists()

    # Export before annotating -> 400 with structured error list
    exp_fail = client.get("/api/export")
    assert exp_fail.status_code == 400
    assert exp_fail.json()["errors"][0]["case_id"] == "LAW1"

    # Annotate LAW1 validly -> export succeeds and downloads JSON
    save = client.put(
        "/api/doc/LAW1",
        json={"events": [_valid_event()], "spans": [], "status": {"status": "done", "uncertain": False, "note": ""}},
    )
    assert save.status_code == 200

    exp_ok = client.get("/api/export")
    assert exp_ok.status_code == 200
    assert 'filename="annotation_ME.json"' in exp_ok.headers["content-disposition"]
    assert not exp_ok.text.endswith("\n")
    assert exp_ok.json()["casi"][0]["case_id"] == "LAW1"

    # Draft download also works
    draft = client.get("/api/export?draft=true")
    assert draft.status_code == 200
    assert 'filename="draft_annotation_ME.json"' in draft.headers["content-disposition"]

    # Close and reopen saved project
    assert client.post("/api/projects/close").status_code == 200
    listed = client.get("/api/projects").json()["projects"]
    assert len(listed) == 1 and listed[0]["name"] == "my_laws"
    assert client.post("/api/projects/open", json={"name": "my_laws", "user": "ME"}).status_code == 200
    assert len(client.get("/api/doc/LAW1").json()["events"]) == 1
