import argparse
from pathlib import Path
import sys

from annotator.adapters import load_annotations_text
from annotator.project import split_texts
from annotator.storage import atomic_write_text, format_annotation_json, freeze_files, validate_annotation_file

WEB_APP_HINT = "Annotation happens in the web app (docs/index.html, published on GitHub Pages)."


def cmd_split(args: argparse.Namespace) -> None:
    assignments = split_texts(
        Path(args.texts), args.users, Path(args.out),
        per_doc=args.per_doc, seed=args.seed, id_column=args.id_col, text_column=args.text_col,
    )
    for user, docs in assignments.items():
        print(f"  {Path(args.out) / f'texts_{user}.csv'}: {len(docs)} documents")
    print(f"Assignments recorded in {Path(args.out) / 'assignments.json'}. {WEB_APP_HINT}")


def _fmt(item: dict) -> str:
    where = f" row {item['row'] + 1}" if item["row"] is not None else ""
    return f"  {item['case_id']}{where}: {item['message']}"


def cmd_validate(args: argparse.Namespace) -> None:
    try:
        errors, warnings = validate_annotation_file(Path(args.texts), Path(args.annotation), args.id_col, args.text_col)
    except ValueError as exc:
        sys.exit(f"Error: {exc}")
    if warnings:
        print(f"{len(warnings)} warnings (not blocking):")
        print("\n".join(_fmt(w) for w in warnings))
    if errors:
        print(f"{len(errors)} errors:")
        print("\n".join(_fmt(e) for e in errors))
        sys.exit(1)
    print(f"OK: {args.annotation} is valid and covers every document in {args.texts}")


def cmd_convert(args: argparse.Namespace) -> None:
    try:
        data, fmt = load_annotations_text(Path(args.input).read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        sys.exit(f"Error: {exc}")
    atomic_write_text(Path(args.output), format_annotation_json([{"case_id": k, "eventi": v} for k, v in data.items()]))
    print(f"Converted {len(data)} documents ({fmt}) to {args.output}")


def cmd_freeze(args: argparse.Namespace) -> None:
    try:
        manifest = freeze_files([Path(f) for f in args.files], Path(args.out))
    except ValueError as exc:
        sys.exit(f"Error: {exc}")
    print(f"Frozen annotations manifest: {manifest}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="annotator", description=f"Coordinator tools for the event annotator. {WEB_APP_HINT}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_split = sub.add_parser("split", help="Write one texts CSV per annotator (blind assignment)")
    p_split.add_argument("--texts", required=True, help="Path to the full texts CSV")
    p_split.add_argument("--users", nargs="+", required=True, help="Annotator IDs (e.g. A B C D)")
    p_split.add_argument("--out", required=True, help="Output folder for texts_<ID>.csv and assignments.json")
    p_split.add_argument("--per-doc", type=int, default=None, help="Annotators per document (default: all)")
    p_split.add_argument("--seed", type=int, default=None, help="Random seed for assignments")
    p_split.set_defaults(func=cmd_split)

    p_val = sub.add_parser("validate", help="Check an annotation file returned by an annotator")
    p_val.add_argument("--texts", required=True, help="The texts CSV given to that annotator")
    p_val.add_argument("--annotation", required=True, help="annotation_<ID>.json (or a draft file)")
    p_val.set_defaults(func=cmd_validate)

    p_conv = sub.add_parser("convert", help="Convert dataset/LLM JSONL into the native JSON the web app reads")
    p_conv.add_argument("--input", required=True)
    p_conv.add_argument("--output", required=True)
    p_conv.set_defaults(func=cmd_convert)

    p_frz = sub.add_parser("freeze", help="Copy annotation files to a folder with a SHA-256 manifest")
    p_frz.add_argument("--files", nargs="+", required=True)
    p_frz.add_argument("--out", required=True)
    p_frz.set_defaults(func=cmd_freeze)

    for p in (p_split, p_val):
        p.add_argument("--id-col", default="case_id")
        p.add_argument("--text-col", default="lavori_preparatori")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)
