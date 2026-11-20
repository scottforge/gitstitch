"""Specify safe replacement and recovery in temporary target repositories."""

import errno
import os
import re
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    import subprocess
    from typing import Protocol

    class Workspace(Protocol):
        """Describe the temporary workspace fixture used by these tests."""

        manifest: Path
        target: Path
        env: dict[str, str]

        def run(self, *args: str) -> subprocess.CompletedProcess[str]:
            """Run Gitstitch in the workspace."""
            ...

        def git(self, repo: Path, /, *args: str) -> subprocess.CompletedProcess[str]:
            """Run Git in the given repository."""
            ...


GENERATED = b"### Upstream\n*.pyc\n"
OLD_MTIME_NS = 946_684_800_000_000_000


@pytest.fixture
def isolated_git_env(workspace: Workspace, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in tuple(os.environ):
        if key.startswith("GIT_") and key not in workspace.env:
            monkeypatch.delenv(key)
    for key, value in workspace.env.items():
        if key.startswith("GIT_"):
            monkeypatch.setenv(key, value)


def test_write_backs_up_untracked_original_byte_for_byte(workspace: Workspace) -> None:
    output = workspace.target / ".gitignore"
    backup = workspace.target / ".gitignore.bak"
    original = b"# local notes: \xff\r\n*.tmp\r\n"
    output.write_bytes(original)
    tracked = workspace.git(workspace.target, "ls-files", "--", output.name)
    assert not tracked.stdout

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode == 0, result.stderr
    assert output.read_bytes() == GENERATED
    assert backup.read_bytes() == original


def test_identical_second_write_leaves_output_and_backup_untouched(workspace: Workspace) -> None:
    output = workspace.target / ".gitignore"
    backup = workspace.target / ".gitignore.bak"
    original = b"*.tmp\n"
    output.write_bytes(original)
    first = workspace.run("generate", "demo", "--write")
    assert first.returncode == 0, first.stderr
    assert output.read_bytes() == GENERATED
    assert backup.read_bytes() == original
    for path in (output, backup):
        os.utime(path, ns=(OLD_MTIME_NS, OLD_MTIME_NS))

    second = workspace.run("generate", "demo", "--write")

    assert second.returncode == 0, second.stderr
    assert output.read_bytes() == GENERATED
    assert backup.read_bytes() == original
    assert output.stat().st_mtime_ns == OLD_MTIME_NS
    assert backup.stat().st_mtime_ns == OLD_MTIME_NS


def test_write_leaves_omitted_output_and_its_backup_untouched(workspace: Workspace) -> None:
    output = workspace.target / ".gitattributes"
    backup = workspace.target / ".gitattributes.bak"
    local_rules = b"*.txt text eol=crlf\r\n"
    prior_rules = b"* -text\n"
    output.write_bytes(local_rules)
    backup.write_bytes(prior_rules)
    for path in (output, backup):
        os.utime(path, ns=(OLD_MTIME_NS, OLD_MTIME_NS))

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode == 0, result.stderr
    assert (workspace.target / ".gitignore").read_bytes() == GENERATED
    assert output.read_bytes() == local_rules
    assert backup.read_bytes() == prior_rules
    assert output.stat().st_mtime_ns == OLD_MTIME_NS
    assert backup.stat().st_mtime_ns == OLD_MTIME_NS


@pytest.mark.parametrize("link_name", [".gitignore", ".gitignore.bak"], ids=["output", "backup"])
@pytest.mark.parametrize("invalid_project", ["demo", "later"])
def test_write_refuses_entire_batch_when_either_pair_contains_symlink(
    workspace: Workspace, link_name: str, invalid_project: str
) -> None:
    later = workspace.manifest.parent / "later-output-target"
    later.mkdir()
    workspace.git(later, "init", "--quiet")
    invalid, valid = (
        (workspace.target, later) if invalid_project == "demo" else (later, workspace.target)
    )
    output = valid / ".gitignore"
    backup = valid / ".gitignore.bak"
    output.write_bytes(b"*.tmp\n")
    backup.write_bytes(b"*.old\n")
    referent = invalid / "local-rules"
    referent.write_bytes(b"*.local\n")
    symlink = invalid / link_name
    symlink.symlink_to(referent.name)
    with workspace.manifest.open("a", encoding="utf-8") as manifest:
        manifest.write(
            "\n[projects.later]\n"
            "path = 'later-output-target'\n"
            "[projects.later.gitignore]\n"
            "[[projects.later.gitignore.sections]]\n"
            "heading = 'Upstream'\n"
            "path = 'Python.gitignore'\n"
        )

    result = workspace.run("generate", "--write")

    assert result.returncode != 0, result.stdout
    diagnostic = f"{result.stdout}\n{result.stderr}"
    assert invalid_project in diagnostic
    assert link_name in diagnostic
    assert re.search(
        r"\b(?:symlinks?|symbolic[\s-]+links?|regular[\s-]+files?|(?:file|path|invalid) type)\b",
        diagnostic,
        re.IGNORECASE,
    ), diagnostic
    assert output.read_bytes() == b"*.tmp\n"
    assert backup.read_bytes() == b"*.old\n"
    assert symlink.is_symlink()
    assert symlink.readlink() == Path(referent.name)
    assert referent.read_bytes() == b"*.local\n"
    other_name = ".gitignore.bak" if link_name == ".gitignore" else ".gitignore"
    assert not (invalid / other_name).exists(follow_symlinks=False)


@pytest.mark.parametrize("edited_name", [".gitignore", ".gitignore.bak"], ids=["output", "backup"])
@pytest.mark.usefixtures("isolated_git_env")
def test_apply_refuses_stale_pair(workspace: Workspace, edited_name: str) -> None:
    # Resolve the proposed public seam here so its absence fails individual cases.
    generate = import_module("gitstitch.generate")
    manifest = import_module("gitstitch.manifest").load_manifest(workspace.manifest)
    output = workspace.target / ".gitignore"
    backup = workspace.target / ".gitignore.bak"
    output.write_bytes(b"*.tmp\n")
    backup.write_bytes(b"*.old\n")
    plan = generate.plan_generation(manifest)
    (workspace.target / edited_name).write_bytes(b"# intervening edit\n")
    expected = output.read_bytes(), backup.read_bytes()

    with pytest.raises(
        Exception,
        match=r"(?i)\b(?:stale|changed?|modifi(?:ed|cation)|mismatch|no longer match(?:es)?)\b",
    ) as error:
        generate.apply_generation(plan)

    assert ".gitignore" in str(error.value)
    assert (output.read_bytes(), backup.read_bytes()) == expected

    generate.apply_generation(generate.plan_generation(manifest))

    assert output.read_bytes() == GENERATED
    assert backup.read_bytes() == expected[0]


@pytest.mark.usefixtures("isolated_git_env")
def test_failed_output_replacement_restores_previous_backup(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    generate = import_module("gitstitch.generate")
    manifest = import_module("gitstitch.manifest").load_manifest(workspace.manifest)
    output = (workspace.target / ".gitignore").resolve()
    backup = workspace.target / ".gitignore.bak"
    original = b"*.tmp\r\n"
    previous_backup = b"# prior backup: \xff\r\n*.old\r\n"
    output.write_bytes(original)
    backup.write_bytes(previous_backup)
    plan = generate.plan_generation(manifest)
    replace = os.replace
    backup_at_failure: bytes | None = None

    def fail_output_replace(
        src: str | os.PathLike[str],
        dst: str | os.PathLike[str],
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
    ) -> None:
        nonlocal backup_at_failure
        if Path(dst).resolve() == output and backup_at_failure is None:
            backup_at_failure = backup.read_bytes()
            raise OSError(errno.EIO, "injected replacement failure", dst)
        replace(src, dst, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)

    # Path.replace also delegates to os.replace.
    monkeypatch.setattr(os, "replace", fail_output_replace)
    with pytest.raises(Exception, match=r"\.gitignore"):
        generate.apply_generation(plan)

    assert backup_at_failure == original
    assert output.read_bytes() == original
    assert backup.read_bytes() == previous_backup
