"""Command line entry point.

schema-guard compare OLD NEW [--mode FULL]
    Compare two schema files.

schema-guard check --base-ref origin/main [--config .schema-guard.yml]
    Compare every configured schema with its version on the base branch,
    add dbt impact, and write a Markdown report. Used by the GitHub Action.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import yaml

from .compat import MODES, compare, likely_renames, rename_hints
from .impact import find_impacts, scan_dbt_project
from .report import SchemaResult, rename_key, to_markdown
from .schema_model import load_schema_file, load_schema_text
from .summary import llm_summary


def _git_show(ref: str, path: str) -> str | None:
    proc = subprocess.run(["git", "show", f"{ref}:{path}"], capture_output=True, text=True, check=False)
    return proc.stdout if proc.returncode == 0 else None


def _allowed(items: list[str] | None) -> set[str]:
    """Normalise 'old -> new' sign-offs from config or the command line."""
    out = set()
    for item in items or []:
        old, sep, new = str(item).partition("->")
        if not sep or not old.strip() or not new.strip():
            raise ValueError(f"allowed rename must look like 'old -> new': {item!r}")
        out.add(rename_key(old.strip(), new.strip()))
    return out


def run_check(config_path: Path, base_ref: str, fail_on_rename: bool = False) -> list[SchemaResult]:
    cfg = yaml.safe_load(config_path.read_text()) or {}
    default_mode = str(cfg.get("mode", "FULL")).upper()
    default_fail_on_rename = bool(cfg.get("fail_on_rename", False)) or fail_on_rename
    models = scan_dbt_project(cfg["dbt_project"]) if cfg.get("dbt_project") else {}
    results = []
    for item in cfg.get("schemas", []):
        path, fmt = item["path"], item.get("format", "json")
        mode = str(item.get("mode", default_mode)).upper()
        if mode not in MODES:
            results.append(SchemaResult(path, mode, [], error=f"unknown mode {mode}"))
            continue
        old_text = _git_show(base_ref, path)
        if old_text is None:
            results.append(SchemaResult(path, mode, [], hints=["New schema file: nothing to compare with."]))
            continue
        if not Path(path).exists():
            results.append(SchemaResult(path, mode, [], error="schema file was deleted"))
            continue
        try:
            old = load_schema_text(old_text, fmt, Path(path).stem)
            new = load_schema_file(path, fmt)
        except (ValueError, KeyError) as err:
            results.append(SchemaResult(path, mode, [], error=str(err)))
            continue
        try:
            allowed = _allowed(item.get("allowed_renames"))
        except ValueError as err:
            results.append(SchemaResult(path, mode, [], error=str(err)))
            continue
        changes = compare(old, new)
        impacted_paths = [c.path for c in changes if c.kind != "field_added"]
        impacts = find_impacts(models, item["dbt_source"], impacted_paths) if models and item.get("dbt_source") else []
        results.append(
            SchemaResult(
                path,
                mode,
                changes,
                impacts,
                rename_hints(changes, old, new),
                renames=likely_renames(changes, old, new),
                fail_on_rename=fail_on_rename or bool(item.get("fail_on_rename", default_fail_on_rename)),
                allowed_renames=allowed,
            )
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="schema-guard")
    sub = parser.add_subparsers(dest="command", required=True)

    cmp_ = sub.add_parser("compare", help="compare two schema files")
    cmp_.add_argument("old")
    cmp_.add_argument("new")
    cmp_.add_argument("--mode", default="FULL", choices=sorted(MODES))
    cmp_.add_argument("--fail-on-rename", action="store_true", help="fail when a field looks renamed")
    cmp_.add_argument("--allow-rename", action="append", metavar="'OLD -> NEW'", help="sign off a rename")

    chk = sub.add_parser("check", help="compare configured schemas with the base branch")
    chk.add_argument("--config", default=".schema-guard.yml")
    chk.add_argument("--base-ref", default="origin/main")
    chk.add_argument("--output", help="write the Markdown report here as well as to stdout")
    chk.add_argument("--summary", action="store_true", help="add a plain-English summary from Claude (needs a key)")
    chk.add_argument("--fail-on-rename", action="store_true", help="fail when a field looks renamed")

    args = parser.parse_args(argv)

    if args.command == "compare":
        old, new = load_schema_file(args.old), load_schema_file(args.new)
        try:
            allowed = _allowed(args.allow_rename)
        except ValueError as err:
            parser.error(str(err))
        changes = compare(old, new)
        results = [
            SchemaResult(
                args.new,
                args.mode,
                changes,
                hints=rename_hints(changes, old, new),
                renames=likely_renames(changes, old, new),
                fail_on_rename=args.fail_on_rename,
                allowed_renames=allowed,
            )
        ]
    else:
        results = run_check(Path(args.config), args.base_ref, args.fail_on_rename)

    summary = llm_summary(results) if getattr(args, "summary", False) else None
    report = to_markdown(results, summary)
    print(report)
    if getattr(args, "output", None):
        Path(args.output).write_text(report)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write(f"breaking={'true' if any(r.breaking for r in results) else 'false'}\n")
            fh.write(f"rename={'true' if any(r.blocked_renames for r in results) else 'false'}\n")
            fh.write(f"error={'true' if any(r.error for r in results) else 'false'}\n")
    return 1 if any(r.breaking or r.error or r.blocked_renames for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
