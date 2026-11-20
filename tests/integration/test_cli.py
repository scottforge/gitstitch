"""Exercise the command-line interface against temporary Git repositories."""

import os
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from .conftest import Workspace


GENERATED = b"### Upstream\n*.pyc\n"


def assert_candidate_not_fetched(workspace: Workspace, candidate: str) -> None:
    result = workspace.git(workspace.source, "cat-file", "-e", candidate, check=False)
    assert result.returncode != 0, f"Unexpectedly fetched {candidate}"


def advance_ignore_remote(workspace: Workspace) -> str:
    origin = workspace.source.parent / "ignore origin"
    (origin / "Python.gitignore").write_bytes(b"updated-rule\n")
    workspace.git(origin, "commit", "-am", "Advance remote main")
    candidate = workspace.git(origin, "rev-parse", "HEAD").stdout.strip()
    assert_candidate_not_fetched(workspace, candidate)
    return candidate


@pytest.mark.parametrize("explicit_manifest", [True, False], ids=["explicit", "default"])
def test_generate_previews_diff_without_writing(
    workspace: Workspace, explicit_manifest: bool
) -> None:
    output = workspace.target / ".gitignore"
    original = b"legacy-rule\n"
    output.write_bytes(original)

    if explicit_manifest:
        result = workspace.run("generate", "demo")
    else:
        result = workspace.invoke(workspace.manifest.parent, "generate")

    assert result.returncode == 0, result
    assert ".gitignore" in result.stdout, result
    assert {"-legacy-rule", "+### Upstream", "+*.pyc"} <= set(result.stdout.splitlines()), result
    assert output.read_bytes() == original
    assert not (workspace.target / ".gitignore.bck").exists()


def test_check_passes_on_match_and_fails_on_drift_without_writing(workspace: Workspace) -> None:
    candidate = advance_ignore_remote(workspace)
    output = workspace.target / ".gitignore"
    for current, matches in ((GENERATED, True), (b"legacy-rule\n", False)):
        output.write_bytes(current)
        os.utime(output, ns=(0, 0))
        original_mtime = output.stat().st_mtime_ns

        result = workspace.run("check", "demo")

        assert_candidate_not_fetched(workspace, candidate)
        assert (result.returncode == 0) == matches, result
        assert output.read_bytes() == current
        assert output.stat().st_mtime_ns == original_mtime
        assert not (workspace.target / ".gitignore.bck").exists()


def test_check_fails_on_missing_output_without_writing(workspace: Workspace) -> None:
    result = workspace.run("check", "demo")

    assert result.returncode != 0, result
    assert not (workspace.target / ".gitignore").exists()
    assert not (workspace.target / ".gitignore.bck").exists()


def test_generate_reads_the_pin_not_head_or_working_tree(workspace: Workspace) -> None:
    candidate = advance_ignore_remote(workspace)
    template = workspace.source / "Python.gitignore"
    template.write_bytes(b"head-rule\n")
    workspace.git(workspace.source, "commit", "-am", "Advance local HEAD")
    template.write_bytes(b"dirty-rule\n")

    result = workspace.run("generate", "demo")

    assert_candidate_not_fetched(workspace, candidate)
    assert result.returncode == 0, result
    assert "+*.pyc" in result.stdout.splitlines(), result
    assert "head-rule" not in result.stdout, result
    assert "dirty-rule" not in result.stdout, result
    assert not (workspace.target / ".gitignore").exists()
    assert template.read_bytes() == b"dirty-rule\n"


def test_missing_pin_names_the_source_and_commit(workspace: Workspace) -> None:
    unavailable = "a" * 40
    manifest = workspace.manifest.read_text(encoding="utf-8")
    workspace.manifest.write_text(manifest.replace(workspace.pin, unavailable), encoding="utf-8")

    result = workspace.run("check", "demo")

    assert result.returncode != 0, result
    diagnostic = f"{result.stdout}\n{result.stderr}"
    assert "gitignore" in diagnostic.lower(), result
    assert unavailable in diagnostic, result


def test_generate_rejects_a_source_directory_below_the_checkout_root(workspace: Workspace) -> None:
    nested = workspace.source / "nested"
    nested.mkdir()
    (nested / "Python.gitignore").write_bytes(b"nested-rule\n")
    workspace.git(workspace.source, "add", "nested/Python.gitignore")
    workspace.git(workspace.source, "commit", "-m", "Add nested template")
    pin = workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip()
    manifest = workspace.manifest.read_text(encoding="utf-8")
    workspace.manifest.write_text(
        manifest.replace(
            f"../{workspace.source.name}'", f"../{workspace.source.name}/nested'"
        ).replace(workspace.pin, pin),
        encoding="utf-8",
    )

    result = workspace.run("generate", "demo")

    assert result.returncode != 0, result
    assert "root" in f"{result.stdout}\n{result.stderr}".lower(), result


def test_generate_rejects_a_symlink_at_the_pin_even_if_checkout_has_a_file(
    workspace: Workspace,
) -> None:
    template = workspace.source / "Python.gitignore"
    template.rename(workspace.source / "regular.gitignore")
    template.symlink_to("regular.gitignore")
    workspace.git(workspace.source, "add", "--", "Python.gitignore", "regular.gitignore")
    workspace.git(workspace.source, "commit", "-m", "Pin a symlink entry")
    pin = workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip()
    manifest = workspace.manifest.read_text(encoding="utf-8")
    workspace.manifest.write_text(manifest.replace(workspace.pin, pin), encoding="utf-8")
    template.unlink()
    template.write_bytes(b"*.pyc\n")

    result = workspace.run("generate", "demo")

    assert result.returncode != 0, result
    diagnostic = f"{result.stdout}\n{result.stderr}"
    assert "Python.gitignore" in diagnostic, result
    assert "symlink" in diagnostic.lower() or "regular" in diagnostic.lower(), result


def test_sync_fetches_and_reports_candidate_without_updating_pin_or_checkout(
    workspace: Workspace,
) -> None:
    candidate = advance_ignore_remote(workspace)
    template = workspace.source / "Python.gitignore"
    template.write_bytes(b"local-edit\n")
    status = workspace.git(workspace.source, "status", "--porcelain").stdout
    head_ref = workspace.git(workspace.source, "symbolic-ref", "HEAD").stdout
    manifest = workspace.manifest.read_bytes()

    result = workspace.run("sync")

    assert result.returncode == 0, result
    assert candidate in result.stdout, result
    workspace.git(workspace.source, "cat-file", "-e", f"{candidate}^{{commit}}")
    assert workspace.manifest.read_bytes() == manifest
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin
    assert workspace.git(workspace.source, "symbolic-ref", "HEAD").stdout == head_ref
    assert workspace.git(workspace.source, "status", "--porcelain").stdout == status
    assert template.read_bytes() == b"local-edit\n"
    assert not (workspace.target / ".gitignore").exists()
