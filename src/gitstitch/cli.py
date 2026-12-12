"""Command-line interface for maintaining Git dotfiles."""

import argparse
import sys
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path

from gitstitch.generate import (
    PlannedOutput,
    SyncedSource,
    apply_generation,
    plan_generation,
    sync_sources,
)
from gitstitch.manifest import load_manifest
from gitstitch.sources import CheckoutUpdate

_CHECKOUT_MESSAGES = {
    CheckoutUpdate.AHEAD: "checkout skipped (local branch is ahead)",
    CheckoutUpdate.CLONED: "checkout cloned",
    CheckoutUpdate.CURRENT: "checkout already up to date",
    CheckoutUpdate.DETACHED: "checkout skipped (detached HEAD)",
    CheckoutUpdate.DIRTY: "checkout skipped (dirty or untracked)",
    CheckoutUpdate.DIVERGED: "checkout skipped (diverged)",
    CheckoutUpdate.FAST_FORWARDED: "checkout fast-forwarded",
    CheckoutUpdate.HIDDEN_PATHS: "checkout skipped (tracked paths hidden from status)",
    CheckoutUpdate.MERGE_FAILED: "checkout merge failed",
    CheckoutUpdate.NON_DEFAULT_BRANCH: "checkout skipped (not on origin's default branch)",
    CheckoutUpdate.OPERATION_IN_PROGRESS: "checkout skipped (Git operation in progress)",
    CheckoutUpdate.UNKNOWN_DEFAULT: "checkout skipped (unknown origin default branch)",
}


@dataclass
class CLIArguments(argparse.Namespace):
    """Parsed command-line arguments."""

    manifest: Path = Path("gitstitch.toml")
    command: str = ""
    project: str | None = None
    write: bool = False
    pull: bool = False


def _parser() -> CLIArguments:
    parser = argparse.ArgumentParser(prog="gitstitch", description=__doc__)
    _ = parser.add_argument("--manifest", type=Path, default=CLIArguments().manifest)
    commands = parser.add_subparsers(dest="command", required=True)

    generate = commands.add_parser("generate", help="preview generated dotfiles")
    _ = generate.add_argument("project", nargs="?")
    _ = generate.add_argument("--write", action="store_true", help="apply the generated changes")

    check = commands.add_parser("check", help="report missing or out-of-date dotfiles")
    _ = check.add_argument("project", nargs="?")

    sync = commands.add_parser(
        "sync", help="fetch upstream candidates and save pins for latest sources"
    )
    _ = sync.add_argument(
        "--pull", action="store_true", help="fast-forward clean default-branch checkouts"
    )
    return parser.parse_args(namespace=CLIArguments())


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
        print(line.encode("utf-8", errors="backslashreplace").decode("utf-8"), end="")
        if not line.endswith("\n"):
            print("\n\\ No newline at end of file")


def main() -> int:
    """Run Gitstitch from the installed console script.

    Returns:
        The command's exit status.
    """
    args = _parser()
    try:
        return run(args)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"gitstitch: {error}", file=sys.stderr)
        return 1


def run(args: CLIArguments) -> int:
    """Run Gitstitch with the given arguments.

    Args:
        args: The command-line arguments.

    Returns:
        The command's exit status.
    """
    manifest = load_manifest(args.manifest)
    if args.command == "sync":
        for source in sync_sources(manifest, pull=args.pull):
            _show_sync(source)
        return 0
    plan = plan_generation(manifest, args.project)
    if args.command == "generate" and args.write:
        for path in apply_generation(plan):
            print(f"Updated {path}")
        return 0
    changed = [item for item in plan if item.change.changed]
    for item in changed:
        _show_diff(item)
    return int(args.command == "check" and bool(changed))


def _show_sync(source: SyncedSource) -> None:
    candidate = source.candidate
    previous = source.previous_pin
    matches = previous is not None and previous.lower() == candidate.lower()
    if source.latest:
        if previous is None:
            message = f"pin saved at {candidate}"
        elif matches:
            message = f"pin unchanged at {candidate}"
        else:
            message = f"pin updated {previous} -> {candidate}"
    elif matches:
        message = f"fixed pin matches upstream at {candidate}"
    else:
        message = f"fixed pin {previous} differs from upstream {candidate}"
    if source.checkout_update is not None:
        message += f"; {_CHECKOUT_MESSAGES[source.checkout_update]}"
    print(f"{source.name}: {message}")
