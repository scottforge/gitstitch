"""Read pinned templates and sync upstream Git repositories."""

import logging
import os
import re
import shutil
import subprocess
from enum import Enum, auto
from pathlib import Path
from uuid import uuid4

_LOGGER = logging.getLogger(__name__)
_UPSTREAMS = {
    "gitignore": "https://github.com/github/gitignore.git",
    "gitattributes": "https://github.com/gitattributes/gitattributes.git",
}
_REPOSITORY_OVERRIDES = (
    "GIT_DIR",
    "GIT_COMMON_DIR",
    "GIT_WORK_TREE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)


def read_source(name: str, checkout: Path, commit: str, path: str) -> bytes:
    """Read a regular blob at a literal path in the exact pinned commit.

    Returns:
        The unmodified blob bytes.

    Raises:
        ValueError: The pin or path is invalid, or the entry is not a regular blob.
    """
    context = f"{name} source at {checkout}, commit {commit}, path {path!r}"
    if re.fullmatch(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?", commit) is None:
        message = f"{context}: expected a full Git commit ID"
        raise ValueError(message)
    if "\0" in path or any(part in {"", ".", ".."} for part in path.split("/")):
        message = f"{context}: expected a repository-relative Git path"
        raise ValueError(message)

    env = _git_environment()
    for key in ("GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS"):
        _ = env.pop(key, None)
    # Block transport as a backstop for Git versions without GIT_NO_LAZY_FETCH.
    env.update(GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="")
    _require_root(checkout, context, env)

    pin_context = f"{context}: cannot resolve pinned commit"
    verified = git(checkout, pin_context, env, "rev-parse", "--verify", f"{commit}^{{commit}}")
    if verified.strip() != commit.lower().encode("ascii"):
        message = f"{context}: pin does not name that exact commit object"
        raise ValueError(message)

    entry = git(
        checkout,
        context,
        env,
        "--literal-pathspecs",
        "ls-tree",
        "-z",
        "--full-tree",
        commit,
        "--",
        path,
    )
    metadata, _, entry_path = entry.partition(b"\t")
    if entry_path != os.fsencode(path) + b"\0":
        message = f"{context}: path not found in the pinned tree"
        raise ValueError(message)
    mode, kind, oid = metadata.split()
    if mode not in {b"100644", b"100755"} or kind != b"blob":
        message = f"{context}: expected a regular file in the pinned tree"
        raise ValueError(message)

    # Batch output identifies the actual object type without peeling or filtering it.
    result = git(checkout, context, env, "cat-file", "--batch", data=oid + b"\n")
    header, _, content = result.partition(b"\n")
    if not header.startswith(oid + b" blob "):
        message = f"{context}: regular blob {oid.decode('ascii')} unavailable or invalid"
        raise ValueError(message)
    return content.removesuffix(b"\n")


def sync_source(name: str, checkout: Path, *, retain: bool = False) -> tuple[str, bool]:
    """Fetch the upstream's default tip, cloning the source if absent.

    With retain enabled, keep the commit under refs/gitstitch/pins/<full-sha>.
    Leave older refs in place for earlier locks and other manifests.

    Returns:
        The full object ID of the upstream's default-branch candidate and whether it was cloned.

    Raises:
        ValueError: The source name is unknown.
        OSError: The checkout cannot be inspected.
    """
    context = f"{name} source at {checkout}"
    upstream = _UPSTREAMS.get(name)
    if upstream is None:
        message = f"{context}: unknown upstream"
        raise ValueError(message)

    env = _git_environment()
    try:
        checkout.stat()
    except FileNotFoundError:
        _ = git(
            None,
            context,
            env,
            "clone",
            "--origin",
            "origin",
            "--",
            upstream,
            str(checkout),
        )
        ref = "HEAD"
    except OSError as error:
        message = f"{context}: cannot inspect checkout: {error}"
        raise OSError(message) from error
    else:
        _require_root(checkout, context, env)
        # FETCH_HEAD is shared with other fetches in this checkout.
        ref = f"refs/gitstitch/fetch/{uuid4().hex}"

    try:
        if ref != "HEAD":
            # An empty refmap prevents user-configured fetch destinations from being updated.
            _ = git(
                checkout,
                context,
                env,
                "fetch",
                "--refmap=",
                "--no-tags",
                "--no-prune",
                "--no-recurse-submodules",
                "--no-auto-maintenance",
                "--no-write-fetch-head",
                upstream,
                f"HEAD:{ref}",
            )
        resolved = git(
            checkout,
            context,
            env,
            "--no-replace-objects",
            "rev-parse",
            "--verify",
            f"{ref}^{{commit}}",
        )
        candidate = resolved.strip().decode("ascii")
        if retain:
            _ = git(
                checkout,
                context,
                env,
                "update-ref",
                "--no-deref",
                f"refs/gitstitch/pins/{candidate}",
                candidate,
            )
        return candidate, ref == "HEAD"
    finally:
        if ref != "HEAD":
            _ = git(checkout, context, env, "update-ref", "--no-deref", "-d", ref)


class CheckoutUpdate(Enum):
    """Outcome of an optional source checkout update."""

    AHEAD = auto()
    CLONED = auto()
    CURRENT = auto()
    DETACHED = auto()
    DIRTY = auto()
    DIVERGED = auto()
    FAST_FORWARDED = auto()
    HIDDEN_PATHS = auto()
    MERGE_FAILED = auto()
    NON_DEFAULT_BRANCH = auto()
    OPERATION_IN_PROGRESS = auto()
    UNKNOWN_DEFAULT = auto()


def update_checkout(name: str, checkout: Path, candidate: str) -> CheckoutUpdate:
    """Fast-forward a source checkout to the verified candidate from sync.

    Do not switch branches or otherwise modify the checkout concurrently. The final
    HEAD check and Git's merge are separate operations.

    Returns:
        The checkout update outcome.
    """
    context = f"{name} source at {checkout}"
    env = _git_environment()
    env.update(GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="")
    try:
        return _update_checkout(checkout, context, env, candidate)
    except (OSError, RuntimeError) as error:
        _LOGGER.warning("%s", error)
        return CheckoutUpdate.MERGE_FAILED


def _update_checkout(
    checkout: Path, context: str, env: dict[str, str], candidate: str
) -> CheckoutUpdate:
    branch = git(checkout, context, env, "symbolic-ref", "-q", "HEAD", allowed_failure=1).strip()
    blocked = _checkout_blocker(checkout, context, env, branch)
    if blocked is not None:
        return blocked
    head = git(checkout, context, env, "rev-parse", "--verify", "HEAD").strip()
    tip = candidate.encode("ascii")
    if head == tip:
        return CheckoutUpdate.CURRENT
    base = git(
        checkout, context, env, "merge-base", head.decode("ascii"), candidate, allowed_failure=1
    ).strip()
    if base == tip:
        return CheckoutUpdate.AHEAD
    if base != head:
        return CheckoutUpdate.DIVERGED
    # shortcut: recheck HEAD before merge, but require exclusive access for atomicity.
    current_head = git(checkout, context, env, "rev-parse", "--verify", "HEAD").strip()
    current_branch = git(
        checkout, context, env, "symbolic-ref", "-q", "HEAD", allowed_failure=1
    ).strip()
    if current_head != head or current_branch != branch:
        message = f"{context}: checkout HEAD changed before merge; skipped"
        raise RuntimeError(message)
    _ = git(
        checkout,
        context,
        env,
        "-c",
        f"branch.{os.fsdecode(branch.removeprefix(b'refs/heads/'))}.mergeOptions=",
        "-c",
        "submodule.recurse=false",
        "merge",
        "--ff-only",
        "--no-autostash",
        "--no-overwrite-ignore",
        candidate,
    )
    return CheckoutUpdate.FAST_FORWARDED


def _checkout_blocker(
    checkout: Path, context: str, env: dict[str, str], branch: bytes
) -> CheckoutUpdate | None:
    if not branch:
        return CheckoutUpdate.DETACHED
    origin_head = git(
        checkout,
        context,
        env,
        "for-each-ref",
        "--count=1",
        "--format=%(refname) %(symref)",
        "refs/remotes/origin/HEAD",
    )
    ref, _, default = origin_head.rstrip(b"\n").partition(b" ")
    remote_prefix = b"refs/remotes/origin/"
    if ref != b"refs/remotes/origin/HEAD" or not default.startswith(remote_prefix):
        return CheckoutUpdate.UNKNOWN_DEFAULT
    if branch != b"refs/heads/" + default.removeprefix(remote_prefix):
        return CheckoutUpdate.NON_DEFAULT_BRANCH
    return _worktree_blocker(checkout, context, env)


def _worktree_blocker(checkout: Path, context: str, env: dict[str, str]) -> CheckoutUpdate | None:
    git_dir = git(checkout, context, env, "rev-parse", "--absolute-git-dir").removesuffix(b"\n")
    metadata = Path(os.fsdecode(git_dir))
    if any(
        (metadata / marker).exists()
        for marker in (
            "MERGE_HEAD",
            "CHERRY_PICK_HEAD",
            "REVERT_HEAD",
            "rebase-apply",
            "rebase-merge",
            "sequencer",
        )
    ):
        return CheckoutUpdate.OPERATION_IN_PROGRESS
    if git(
        checkout,
        context,
        env,
        "status",
        "--porcelain",
        "--untracked-files=all",
        "--ignore-submodules=none",
    ):
        return CheckoutUpdate.DIRTY
    # A clean status is inconclusive for assume-unchanged or skip-worktree paths.
    indexed = git(checkout, context, env, "ls-files", "-v", "-z")
    if any(entry[:1].islower() or entry.startswith(b"S ") for entry in indexed.split(b"\0")):
        return CheckoutUpdate.HIDDEN_PATHS
    return None


def _git_environment() -> dict[str, str]:
    env = os.environ.copy()
    for key in _REPOSITORY_OVERRIDES:
        env.pop(key, None)
    return env


def _require_root(checkout: Path, context: str, env: dict[str, str]) -> None:
    root_context = f"{context}: expected a Git checkout root"
    root = git(checkout, root_context, env, "rev-parse", "--show-toplevel")
    try:
        resolved = checkout.resolve()
    except OSError as error:
        message = f"{root_context}: {error}"
        raise OSError(message) from error
    if Path(os.fsdecode(root.removesuffix(b"\n"))) != resolved:
        raise ValueError(root_context)


def git(
    cwd: Path | None,
    context: str,
    env: dict[str, str],
    *args: str,
    data: bytes | None = None,
    allowed_failure: int | None = None,
) -> bytes:
    """Run Git with an explicit environment and contextual errors.

    Args:
        cwd: Working directory, or None to inherit the current directory.
        context: Prefix for error messages.
        env: Environment to pass to Git.
        *args: Git arguments, excluding the executable.
        data: Optional bytes to send to standard input.
        allowed_failure: Exit status to treat as an empty result, if specified.

    Returns:
        The command's stdout as bytes, or empty bytes for an allowed failure.

    Raises:
        FileNotFoundError: Git is not on PATH.
        RuntimeError: The command could not run or returned an unexpected status.
    """
    executable = shutil.which("git")
    if executable is None:
        message = f"{context}: Git executable not found"
        raise FileNotFoundError(message)
    try:
        result = subprocess.run(
            [str(Path(executable).absolute()), *args],
            cwd=cwd,
            env=env,
            input=data,
            capture_output=True,
            check=True,
        )
    except subprocess.CalledProcessError as error:
        if error.returncode == allowed_failure:
            return b""
        detail = error.stderr.decode("utf-8", errors="replace").strip()
        message = f"{context}: git {' '.join(args)} failed ({error.returncode}): {detail}"
        raise RuntimeError(message) from error
    except (OSError, ValueError) as error:
        message = f"{context}: cannot run Git: {error}"
        raise RuntimeError(message) from error
    return result.stdout
