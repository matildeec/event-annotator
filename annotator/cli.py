import argparse
from pathlib import Path
import sys

from annotator.adapters import load_annotations_text
from annotator.storage import atomic_write_text, format_annotation_json, validate_annotation_file

WEB_APP_HINT = "Annotation happens in the web app (docs/index.html, published on GitHub Pages)."


def _fmt(item: dict) -> str:
    where = f" row {item['row'] + 1}" if item["row"] is not None else ""
    return f"  {item['case_id']}{where}: {item['message']}"


def cmd_validate(args: argparse.Namespace) -> None:
    try:
        errors, warnings = validate_annotation_file(Path(args.texts), Path(args.annotation))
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="annotator", description=f"Coordinator tools for the event annotator. {WEB_APP_HINT}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Check an annotation file returned by an annotator")
    p_val.add_argument("--texts", required=True, help="The texts CSV given to the annotator")
    p_val.add_argument("--annotation", required=True, help="annotation_<ID>.json (or a draft file)")
    p_val.set_defaults(func=cmd_validate)

    p_conv = sub.add_parser("convert", help="Convert dataset/LLM JSONL into the native JSON the web app reads")
    p_conv.add_argument("--input", required=True)
    p_conv.add_argument("--output", required=True)
    p_conv.set_defaults(func=cmd_convert)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)
