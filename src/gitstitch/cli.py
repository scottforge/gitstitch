"""Command-line interface for maintaining Git dotfiles."""

import argparse
import sys
from difflib import unified_diff
from pathlib import Path

from gitstitch.generate import PlannedOutput, apply_generation, plan_generation, sync_sources
from gitstitch.manifest import load_manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gitstitch", description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("gitstitch.toml"))
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="preview generated dotfiles")
    generate.add_argument("project", nargs="?")
    generate.add_argument("--write", action="store_true", help="apply the generated changes")
    check = commands.add_parser("check", help="report missing or out-of-date dotfiles")
    check.add_argument("project", nargs="?")
    commands.add_parser("sync", help="fetch upstream candidates and save pins for latest sources")
    return parser


def _show_diff(item: PlannedOutput) -> None:
    change = item.change
    label = f"{item.project}/{change.path.name}"
    before = change.before.output
    diff = unified_diff(
        []
        if before is None
        else before.decode("utf-8", errors="surrogateescape").splitlines(keepends=True),
        change.after.decode("utf-8").splitlines(keepends=True),
        fromfile="/dev/null" if before is None else f"a/{label}",
        tofile=f"b/{label}",
    )
    for line in diff:
        sys.stdout.write(line.encode("utf-8", errors="backslashreplace").decode("utf-8"))
        if not line.endswith("\n"):
            sys.stdout.write("\n\\ No newline at end of file\n")


def main() -> int:
    """Run Gitstitch from the installed console script.

    Returns:
        The command's exit status.
    """
    args = _parser().parse_args()
    try:
        return _run(args)
    except (OSError, RuntimeError, ValueError) as error:
        sys.stderr.write(f"gitstitch: {error}\n")
        return 1


def _run(args: argparse.Namespace) -> int:
    manifest = load_manifest(args.manifest)
    if args.command == "sync":
        for name, candidate in sync_sources(manifest).items():
            sys.stdout.write(f"{name}: {candidate}\n")
        return 0
    plan = plan_generation(manifest, args.project)
    if args.command == "generate" and args.write:
        for path in apply_generation(plan):
            sys.stdout.write(f"Updated {path}\n")
        return 0
    changed = [item for item in plan if item.change.changed]
    for item in changed:
        _show_diff(item)
    return int(args.command == "check" and bool(changed))
