"""Read pinned templates and sync upstream Git repositories."""

import os
import re
import shutil
import subprocess
from pathlib import Path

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
        env.pop(key, None)
    # Block transport as a backstop for Git versions without GIT_NO_LAZY_FETCH.
    env.update(GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="")
    _require_root(checkout, context, env)

    pin_context = f"{context}: cannot resolve pinned commit"
    verified = _git(checkout, pin_context, env, "rev-parse", "--verify", f"{commit}^{{commit}}")
    if verified.strip() != commit.lower().encode("ascii"):
        message = f"{context}: pin does not name that exact commit object"
        raise ValueError(message)

    entry = _git(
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
    result = _git(checkout, context, env, "cat-file", "--batch", data=oid + b"\n")
    header, _, content = result.partition(b"\n")
    if not header.startswith(oid + b" blob "):
        message = f"{context}: regular blob {oid.decode('ascii')} unavailable or invalid"
        raise ValueError(message)
    return content.removesuffix(b"\n")


def sync_source(name: str, checkout: Path, *, retain: bool = False) -> str:
    """Fetch the upstream's default tip, cloning the source if absent.

    With retain enabled, keep the commit under refs/gitstitch/pins/<full-sha>.
    Leave older refs in place for earlier locks and other manifests.

    Returns:
        The full object ID of the upstream's default-branch candidate.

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
        _git(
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
        # An empty refmap prevents user-configured fetch destinations from being updated.
        _git(
            checkout,
            context,
            env,
            "fetch",
            "--refmap=",
            "--no-tags",
            "--no-prune",
            "--no-recurse-submodules",
            "--no-auto-maintenance",
            "--write-fetch-head",
            upstream,
            "HEAD",
        )
        ref = "FETCH_HEAD"

    resolved = _git(
        checkout, context, env, "--no-replace-objects", "rev-parse", "--verify", f"{ref}^{{commit}}"
    )
    candidate = resolved.strip().decode("ascii")
    if retain:
        _git(
            checkout,
            context,
            env,
            "update-ref",
            "--no-deref",
            f"refs/gitstitch/pins/{candidate}",
            candidate,
        )
    return candidate


def _git_environment() -> dict[str, str]:
    env = os.environ.copy()
    for key in _REPOSITORY_OVERRIDES:
        env.pop(key, None)
    return env


def _require_root(checkout: Path, context: str, env: dict[str, str]) -> None:
    root_context = f"{context}: expected a Git checkout root"
    root = _git(checkout, root_context, env, "rev-parse", "--show-toplevel")
    try:
        resolved = checkout.resolve()
    except OSError as error:
        message = f"{root_context}: {error}"
        raise OSError(message) from error
    if Path(os.fsdecode(root.removesuffix(b"\n"))) != resolved:
        raise ValueError(root_context)


def _git(
    cwd: Path | None, context: str, env: dict[str, str], *args: str, data: bytes | None = None
) -> bytes:
    git = shutil.which("git")
    if git is None:
        message = f"{context}: Git executable not found"
        raise FileNotFoundError(message)
    try:
        result = subprocess.run(
            [str(Path(git).absolute()), *args],
            cwd=cwd,
            env=env,
            input=data,
            capture_output=True,
            check=True,
        )
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode("utf-8", errors="replace").strip()
        message = f"{context}: git {' '.join(args)} failed ({error.returncode}): {detail}"
        raise RuntimeError(message) from error
    except (OSError, ValueError) as error:
        message = f"{context}: cannot run Git: {error}"
        raise RuntimeError(message) from error
    return result.stdout
