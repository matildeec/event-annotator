import argparse
from pathlib import Path
import sys

from annotator.project import create_project, load_project
from annotator.storage import export_user_annotations, freeze_project


def cmd_init(args: argparse.Namespace) -> None:
    project_file = create_project(
        texts_path=Path(args.texts),
        users=args.users,
        output_dir=Path(args.out),
        annotation_path=Path(args.annotation) if args.annotation else None,
        notes_path=Path(args.notes) if args.notes else None,
        id_column=args.id_col,
        text_column=args.text_col,
        per_doc=args.per_doc,
        seed=args.seed,
        name=args.name,
    )
    cfg = load_project(project_file)
    print(f"Created project: {project_file}")
    print(f"Mode: {cfg.mode} (blind={cfg.blind}, seed={cfg.seed})")
    for u, docs in cfg.assignments.items():
        print(f"  user {u}: {len(docs)} documents")


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn
    from annotator.server import create_app

    if bool(args.project) != bool(args.user):
        sys.exit("Error: pass both --project and --user, or omit both to open the web launcher.")

    if args.project:
        project_path = Path(args.project)
        cfg = load_project(project_path)
        if args.user not in cfg.assignments:
            sys.exit(f"Error: user {args.user!r} not in project assignments ({list(cfg.assignments)})")
        app = create_app(project_path, user=args.user)
        print(f"Serving http://127.0.0.1:{args.port} (project={cfg.name}, user={args.user}, mode={cfg.mode})")
    else:
        workspace = Path(args.workspace).resolve()
        app = create_app(project_path=None, user=None, workspace_dir=workspace)
        print(f"Serving http://127.0.0.1:{args.port} (workspace={workspace})")

    uvicorn.run(app, host="127.0.0.1", port=args.port)


def cmd_export(args: argparse.Namespace) -> None:
    cfg = load_project(Path(args.project))
    try:
        out = export_user_annotations(cfg, args.user, Path(args.output))
    except ValueError as exc:
        sys.exit(f"Error: {exc}")
    print(f"Exported valid annotations to: {out}")


def cmd_freeze(args: argparse.Namespace) -> None:
    cfg = load_project(Path(args.project))
    try:
        manifest = freeze_project(cfg)
    except ValueError as exc:
        sys.exit(f"Error: {exc}")
    print(f"Frozen annotations manifest: {manifest}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="annotator", description="Italian lawmaking event annotator")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize a new annotation or review project")
    p_init.add_argument("--texts", required=True, help="Path to texts CSV")
    p_init.add_argument("--users", nargs="+", required=True, help="User IDs (e.g. A B C D)")
    p_init.add_argument("--out", required=True, help="Project output directory")
    p_init.add_argument("--annotation", default=None, help="Existing annotation file (enables review mode)")
    p_init.add_argument("--notes", default=None, help="Optional notes/disagreements CSV")
    p_init.add_argument("--per-doc", type=int, default=None, help="Annotators per document")
    p_init.add_argument("--seed", type=int, default=None, help="Random seed for assignments")
    p_init.add_argument("--id-col", default="case_id")
    p_init.add_argument("--text-col", default="lavori_preparatori")
    p_init.add_argument("--name", default=None)
    p_init.set_defaults(func=cmd_init)

    p_serve = sub.add_parser("serve", help="Run the local web UI on 127.0.0.1")
    p_serve.add_argument("--project", default=None, help="Path to project.json (optional; omit to upload/pick from UI)")
    p_serve.add_argument("--user", default=None, help="User ID (required with --project)")
    p_serve.add_argument("--workspace", default="annotator_projects", help="Folder for UI-created projects")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.set_defaults(func=cmd_serve)

    p_exp = sub.add_parser("export", help="Validate and export a user's annotations")
    p_exp.add_argument("--project", required=True)
    p_exp.add_argument("--user", required=True)
    p_exp.add_argument("--output", required=True)
    p_exp.set_defaults(func=cmd_export)

    p_frz = sub.add_parser("freeze", help="Copy user annotations to frozen/ with SHA-256 manifest")
    p_frz.add_argument("--project", required=True)
    p_frz.set_defaults(func=cmd_freeze)

    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)