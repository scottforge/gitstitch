"""Exercise the command-line interface against temporary Git repositories."""

import os
import re
import tomllib
from textwrap import dedent
from typing import TYPE_CHECKING

import pytest

from gitstitch import cli, sources

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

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


def configure_ignore(workspace: Workspace, config: str) -> None:
    manifest = workspace.manifest.read_text(encoding="utf-8")
    prefix, output_table, _ = manifest.partition("[profiles.demo.gitignore]\n")
    assert output_table
    workspace.manifest.write_text(prefix + output_table + dedent(config), encoding="utf-8")


def track_latest_ignore(workspace: Workspace) -> None:
    manifest = workspace.manifest.read_text(encoding="utf-8")
    workspace.manifest.write_text(manifest.replace(workspace.pin, "latest"), encoding="utf-8")


def run_sync_pull(
    workspace: Workspace,
    monkeypatch: pytest.MonkeyPatch,
    after_git: Callable[[tuple[str, ...]], None],
) -> int:
    real_git = sources.git
    checkout = workspace.source.resolve()

    def intercept_git(
        cwd: Path | None,
        context: str,
        env: dict[str, str],
        *args: str,
        data: bytes | None = None,
        allowed_failure: int | None = None,
    ) -> bytes:
        result = real_git(cwd, context, env, *args, data=data, allowed_failure=allowed_failure)
        if cwd == checkout:
            after_git(args)
        return result

    monkeypatch.setattr(sources, "git", intercept_git)
    for key in tuple(os.environ):
        if key.startswith("GIT_") and key not in workspace.env:
            monkeypatch.delenv(key)
    for key, value in workspace.env.items():
        if key.startswith("GIT_"):
            monkeypatch.setenv(key, value)
    return cli.run(cli.CLIArguments(manifest=workspace.manifest, command="sync", pull=True))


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
    assert not (workspace.target / ".gitignore.bak").exists()


def test_generate_uses_default_section_headers_and_spacing(workspace: Workspace) -> None:
    template = workspace.source / "Global/Backup.gitignore"
    template.parent.mkdir()
    template.write_bytes(b"*.bak\n")
    workspace.git(workspace.source, "add", "--", "Global/Backup.gitignore")
    workspace.git(workspace.source, "commit", "-m", "Add backup template")
    pin = workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip()
    manifest = workspace.manifest.read_text(encoding="utf-8")
    workspace.manifest.write_text(manifest.replace(workspace.pin, pin), encoding="utf-8")
    configure_ignore(
        workspace,
        """\
        sections = [
            { path = 'Global/Backup.gitignore' },
            { text = 'local-cache/' },
        ]
        """,
    )

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode == 0, result
    expected = b"### Backup\n*.bak\n\n\nlocal-cache/\n"
    assert (workspace.target / ".gitignore").read_bytes() == expected


def test_generate_applies_section_header_style_and_spacing(workspace: Workspace) -> None:
    configure_ignore(
        workspace,
        """\
        header_style = 'closed'
        tail = 'tail-rule'
        sections = [
            { header = 'Python rules', path = 'Python.gitignore', blank_lines_before = 3 },
            { header = '', text = 'local-cache/', blank_lines_before = 0 },
            { heading = 'Build output', text = 'dist/', blank_lines_before = 1 },
        ]
        """,
    )

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode == 0, result
    assert (workspace.target / ".gitignore").read_bytes() == (
        b"### Python rules ###\n*.pyc\nlocal-cache/\n\n### Build output ###\ndist/\n\n\ntail-rule\n"
    )


def test_generate_inherits_gitattributes_output_spacing(workspace: Workspace) -> None:
    with workspace.manifest.open("a", encoding="utf-8") as manifest:
        manifest.write(
            dedent("""
            [profiles.demo.gitattributes]
            blank_lines_before = 1
            tail = '# End'
            sections = [
                { text = '*.py text' },
                { text = '*.sh text eol=lf' },
                { text = '*.png binary', blank_lines_before = 0 },
            ]
            """)
        )

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode == 0, result
    assert (workspace.target / ".gitattributes").read_bytes() == (
        b"*.py text\n\n*.sh text eol=lf\n*.png binary\n\n\n# End\n"
    )


def test_generate_inserts_after_original_lines_in_manifest_order(workspace: Workspace) -> None:
    (workspace.source / "Python.gitignore").write_bytes(b"# comment\n\n*.pyc\nlast-rule\n")
    workspace.git(workspace.source, "commit", "-am", "Add insertion anchors")
    pin = workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip()
    manifest = workspace.manifest.read_text(encoding="utf-8")
    workspace.manifest.write_text(manifest.replace(workspace.pin, pin), encoding="utf-8")
    configure_ignore(
        workspace,
        r"""
        [[profiles.demo.gitignore.sections]]
        heading = 'Upstream'
        path = 'Python.gitignore'
        remove = ['# comment']
        replace = { '*.pyc' = '*.pyo' }
        insert = [
            { after = 3, text = 'after-replacement' },
            { after = 1, text = 'after-removal' },
            { after = 2, text = "after-blank\nextra-rule\r\n" },
            { after = 2, text = '' },
            { after = 2, text = 'same-anchor' },
            { text = 'append-at-end' },
            { after = '', text = 'also-append-at-end' },
        ]
        """,
    )

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode == 0, result
    assert (workspace.target / ".gitignore").read_bytes() == (
        b"### Upstream\nafter-removal\n\nafter-blank\nextra-rule\nsame-anchor\n"
        b"*.pyo\nafter-replacement\nlast-rule\nappend-at-end\nalso-append-at-end\n"
    )


@pytest.mark.parametrize(
    ("config", "field"),
    [
        pytest.param("header_style = 'boxed'", "header_style", id="invalid-header-style"),
        pytest.param(
            "sections = [{ heading = 'Old', header = 'New', text = 'rule' }]",
            "header",
            id="conflicting-headers",
        ),
        pytest.param(
            r'sections = [{ header = "a\nb", text = "rule" }]', "header", id="multiline-header"
        ),
        pytest.param(
            "sections = [{ heading = 'Inline', text = 'rule', blank_lines_before = -1 }]",
            "blank_lines_before",
            id="negative-spacing",
        ),
        pytest.param(
            "sections = [{ text = 'first' }, { text = 'second', "
            "blank_lines_before = 9223372036854775807 }]",
            "blank_lines_before",
            id="oversized-spacing",
        ),
        pytest.param(
            "sections = [{ heading = 'Inline', text = 'rule', blank_lines_before = true }]",
            "blank_lines_before",
            id="boolean-spacing",
        ),
        pytest.param(
            "sections = [{ heading = 'Inline', text = 'rule', "
            "insert = [{ after = 1, text = 'x' }] }]",
            "insert",
            id="inline-insert",
        ),
        pytest.param(
            "sections = [{ heading = 'Upstream', path = 'Python.gitignore', "
            "insert = [{ after = 0, text = 'x' }] }]",
            "after",
            id="zero-anchor",
        ),
    ],
)
def test_generate_rejects_invalid_section_config(
    workspace: Workspace, config: str, field: str
) -> None:
    configure_ignore(workspace, config + "\n")

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode != 0, result
    diagnostic = f"{result.stdout}\n{result.stderr}"
    assert field in diagnostic, result
    assert "unknown key" not in diagnostic.lower(), result
    assert "Traceback" not in diagnostic, result
    assert not (workspace.target / ".gitignore").exists()
    assert not (workspace.target / ".gitignore.bak").exists()


def test_generate_rejects_insert_past_last_original_line(workspace: Workspace) -> None:
    configure_ignore(
        workspace,
        """\
        [[profiles.demo.gitignore.sections]]
        heading = 'Upstream'
        path = 'Python.gitignore'
        insert = [{ after = 2, text = 'extra-rule' }]
        """,
    )
    output = workspace.target / ".gitignore"
    output.write_bytes(GENERATED)

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode != 0, result
    diagnostic = f"{result.stdout}\n{result.stderr}"
    for detail in ("demo", ".gitignore", "Upstream", "Python.gitignore"):
        assert detail in diagnostic, result
    assert re.search(r"\b2\b", diagnostic), result
    assert output.read_bytes() == GENERATED
    assert not (workspace.target / ".gitignore.bak").exists()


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
        assert not (workspace.target / ".gitignore.bak").exists()


def test_check_fails_on_missing_output_without_writing(workspace: Workspace) -> None:
    result = workspace.run("check", "demo")

    assert result.returncode != 0, result
    assert not (workspace.target / ".gitignore").exists()
    assert not (workspace.target / ".gitignore.bak").exists()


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


def test_sync_reports_fixed_pins_without_updating_pin_or_checkout(
    workspace: Workspace,
) -> None:
    candidate = advance_ignore_remote(workspace)
    attrs = workspace.source.parent / "attributes checkout"
    attrs_pin = workspace.git(attrs, "rev-parse", "HEAD").stdout.strip()
    config = workspace.manifest.read_text(encoding="utf-8")
    workspace.manifest.write_text(config.replace(attrs_pin, attrs_pin.upper()), encoding="utf-8")
    template = workspace.source / "Python.gitignore"
    template.write_bytes(b"local-edit\n")
    status = workspace.git(workspace.source, "status", "--porcelain").stdout
    head_ref = workspace.git(workspace.source, "symbolic-ref", "HEAD").stdout
    manifest = workspace.manifest.read_bytes()
    lock = workspace.manifest.with_suffix(".toml.lock")
    lock.write_bytes(b"previous lock\n")
    os.utime(lock, ns=(0, 0))

    result = workspace.run("sync")

    assert result.returncode == 0, result
    assert result.stdout == (
        f"gitignore: fixed pin {workspace.pin} differs from upstream {candidate}\n"
        f"gitattributes: fixed pin matches upstream at {attrs_pin}\n"
    )
    workspace.git(workspace.source, "cat-file", "-e", f"{candidate}^{{commit}}")
    assert workspace.manifest.read_bytes() == manifest
    assert lock.read_bytes() == b"previous lock\n"
    assert lock.stat().st_mtime_ns == 0
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin
    assert workspace.git(workspace.source, "symbolic-ref", "HEAD").stdout == head_ref
    assert workspace.git(workspace.source, "status", "--porcelain").stdout == status
    assert template.read_bytes() == b"local-edit\n"
    assert not (workspace.target / ".gitignore").exists()


@pytest.mark.parametrize("filename", ["gitstitch.toml", "custom.toml"])
def test_sync_locks_only_latest_sources(workspace: Workspace, filename: str) -> None:
    track_latest_ignore(workspace)
    manifest = workspace.manifest.rename(workspace.manifest.with_name(filename))
    original = manifest.read_bytes()
    candidate = advance_ignore_remote(workspace)
    template = workspace.source / "Python.gitignore"
    template.write_bytes(b"local-edit\n")
    lock = manifest.with_name(f"{filename}.lock")
    if filename == "gitstitch.toml":
        result = workspace.invoke(manifest.parent, "sync")
    else:
        result = workspace.invoke(workspace.cwd, "--manifest", str(manifest), "sync")

    assert result.returncode == 0, result
    attrs = workspace.source.parent / "attributes checkout"
    attrs_pin = workspace.git(attrs, "rev-parse", "HEAD").stdout.strip()
    assert result.stdout == (
        f"gitignore: pin saved at {candidate}\n"
        f"gitattributes: fixed pin matches upstream at {attrs_pin}\n"
    )
    assert tomllib.loads(lock.read_text(encoding="utf-8")) == {
        "sources": {"gitignore": {"pin": candidate}}
    }
    assert manifest.read_bytes() == original
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin
    assert template.read_bytes() == b"local-edit\n"
    assert not (workspace.target / ".gitignore").exists()


def test_sync_pull_fast_forwards_to_saved_canonical_candidate(workspace: Workspace) -> None:
    track_latest_ignore(workspace)
    candidate = advance_ignore_remote(workspace)
    workspace.git(workspace.source, "remote", "set-url", "origin", "file:///unavailable-origin")
    workspace.git(workspace.source, "config", "branch.main.mergeOptions", "--no-ff")

    result = workspace.run("sync", "--pull")

    assert result.returncode == 0, result
    assert f"gitignore: pin saved at {candidate}; checkout fast-forwarded" in result.stdout
    assert "checkout already up to date" in result.stdout
    lock = workspace.manifest.with_suffix(".toml.lock")
    assert tomllib.loads(lock.read_text(encoding="utf-8")) == {
        "sources": {"gitignore": {"pin": candidate}}
    }
    assert (
        workspace.git(workspace.source, "rev-parse", "refs/heads/main").stdout.strip() == candidate
    )
    assert (workspace.source / "Python.gitignore").read_bytes() == b"updated-rule\n"


def test_sync_pull_ignores_fetch_head_from_another_fetch(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    track_latest_ignore(workspace)
    candidate = advance_ignore_remote(workspace)
    # Fetching origin/main here fetches the candidate too; use an older branch instead.
    origin = workspace.source.parent / "ignore origin"
    workspace.git(origin, "branch", "older", workspace.pin)

    def fetch_older(args: tuple[str, ...]) -> None:
        if args[:1] == ("fetch",):
            workspace.git(workspace.source, "fetch", "--write-fetch-head", "origin", "older")

    assert run_sync_pull(workspace, monkeypatch, fetch_older) == 0
    assert (
        f"gitignore: pin saved at {candidate}; checkout fast-forwarded" in capsys.readouterr().out
    )
    assert (
        workspace.git(workspace.source, "rev-parse", "FETCH_HEAD").stdout.strip() == workspace.pin
    )
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == candidate
    assert workspace.git(
        workspace.source, "for-each-ref", "refs/gitstitch/"
    ).stdout.splitlines() == [f"{candidate} commit\trefs/gitstitch/pins/{candidate}"]
    lock = workspace.manifest.with_suffix(".toml.lock")
    assert tomllib.loads(lock.read_text(encoding="utf-8")) == {
        "sources": {"gitignore": {"pin": candidate}}
    }


def test_sync_pull_reports_preflight_git_failure_and_updates_other_source(
    workspace: Workspace,
) -> None:
    track_latest_ignore(workspace)
    candidate = advance_ignore_remote(workspace)
    (workspace.source / ".git" / "index").write_bytes(b"invalid index\n")
    attrs_origin = workspace.source.parent / "attributes origin"
    workspace.git(attrs_origin, "commit", "--allow-empty", "-m", "Advance attributes")
    attrs_tip = workspace.git(attrs_origin, "rev-parse", "HEAD").stdout.strip()

    result = workspace.run("sync", "--pull")

    assert result.returncode == 0, result
    assert f"gitignore: pin saved at {candidate}" in result.stdout
    assert "gitignore source at" in result.stderr
    assert "git status" in result.stderr
    assert "index" in result.stderr
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin
    attrs = workspace.source.parent / "attributes checkout"
    assert workspace.git(attrs, "rev-parse", "HEAD").stdout.strip() == attrs_tip


@pytest.mark.parametrize("change", ["branch", "sha"])
def test_sync_pull_rechecks_head_after_ancestry_check(
    workspace: Workspace,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    change: str,
) -> None:
    intermediate = advance_ignore_remote(workspace)
    origin = workspace.source.parent / "ignore origin"
    workspace.git(origin, "commit", "--allow-empty", "-m", "Advance remote again")
    command = ("switch", "-c", "topic") if change == "branch" else ("reset", "--hard", intermediate)

    def change_head(args: tuple[str, ...]) -> None:
        if args[:1] == ("merge-base",):
            workspace.git(workspace.source, *command)

    assert run_sync_pull(workspace, monkeypatch, change_head) == 0
    assert "checkout fast-forwarded" not in capsys.readouterr().out
    assert "checkout HEAD changed before merge" in caplog.text
    expected_branch, expected_tip = (
        ("topic", workspace.pin) if change == "branch" else ("main", intermediate)
    )
    assert workspace.git(workspace.source, "symbolic-ref", "--short", "HEAD").stdout.strip() == (
        expected_branch
    )
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == expected_tip


@pytest.mark.parametrize("local_change", ["dirty", "untracked", "assume-unchanged"])
def test_sync_pull_skips_local_changes_and_updates_other_source(
    workspace: Workspace, local_change: str
) -> None:
    track_latest_ignore(workspace)
    candidate = advance_ignore_remote(workspace)
    edited = workspace.source / ("notes.txt" if local_change == "untracked" else "Python.gitignore")
    if local_change == "assume-unchanged":
        workspace.git(workspace.source, "update-index", "--assume-unchanged", edited.name)
    edited.write_bytes(b"local-edit\n")
    workspace.git(workspace.source, "config", "status.showUntrackedFiles", "no")
    workspace.git(workspace.source, "config", "merge.autoStash", "true")
    attrs_origin = workspace.source.parent / "attributes origin"
    workspace.git(attrs_origin, "commit", "--allow-empty", "-m", "Advance attributes")
    attrs_tip = workspace.git(attrs_origin, "rev-parse", "HEAD").stdout.strip()

    result = workspace.run("sync", "--pull")

    assert result.returncode == 0, result
    reason = (
        "tracked paths hidden from status"
        if local_change == "assume-unchanged"
        else "dirty or untracked"
    )
    assert f"gitignore: pin saved at {candidate}; checkout skipped ({reason})" in result.stdout
    assert edited.read_bytes() == b"local-edit\n"
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin
    attrs = workspace.source.parent / "attributes checkout"
    assert workspace.git(attrs, "rev-parse", "HEAD").stdout.strip() == attrs_tip
    lock = workspace.manifest.with_suffix(".toml.lock")
    assert (
        tomllib.loads(lock.read_text(encoding="utf-8"))["sources"]["gitignore"]["pin"] == candidate
    )


@pytest.mark.parametrize(
    ("checkout_state", "reason"),
    [
        ("topic", "not on origin's default branch"),
        ("detached", "detached HEAD"),
        ("unknown-default", "unknown origin default branch"),
    ],
)
def test_sync_pull_skips_checkout_off_the_known_default_branch(
    workspace: Workspace, checkout_state: str, reason: str
) -> None:
    if checkout_state == "topic":
        workspace.git(workspace.source, "switch", "-c", "topic")
    elif checkout_state == "detached":
        workspace.git(workspace.source, "switch", "--detach")
    else:
        workspace.git(workspace.source, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    candidate = advance_ignore_remote(workspace)

    result = workspace.run("sync", "--pull")

    assert result.returncode == 0, result
    assert f"upstream {candidate}; checkout skipped ({reason})" in result.stdout
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin


@pytest.mark.parametrize("diverged", [True, False], ids=["diverged", "ahead"])
def test_sync_pull_keeps_local_commits(workspace: Workspace, diverged: bool) -> None:
    workspace.git(workspace.source, "commit", "--allow-empty", "-m", "Local commit")
    local_tip = workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip()
    candidate = advance_ignore_remote(workspace) if diverged else workspace.pin
    track_latest_ignore(workspace)

    result = workspace.run("sync", "--pull")

    assert result.returncode == 0, result
    reason = "diverged" if diverged else "local branch is ahead"
    assert f"pin saved at {candidate}; checkout skipped ({reason})" in result.stdout
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == local_tip
    assert not workspace.git(workspace.source, "status", "--porcelain").stdout


def test_sync_pull_skips_clean_checkout_with_git_am_in_progress(workspace: Workspace) -> None:
    origin = workspace.source.parent / "ignore origin"
    template = origin / "Python.gitignore"
    template.write_bytes(b"patch base\n")
    workspace.git(origin, "commit", "-am", "Set patch base")
    template.write_bytes(b"patch result\n")
    workspace.git(origin, "commit", "-am", "Change patch base")
    patch = workspace.cwd / "pending.patch"
    patch.write_text(
        workspace.git(origin, "format-patch", "-1", "--stdout").stdout, encoding="utf-8"
    )
    am = workspace.git(workspace.source, "am", str(patch), check=False)
    assert am.returncode != 0, am
    assert not workspace.git(workspace.source, "status", "--porcelain").stdout

    result = workspace.run("sync", "--pull")

    assert result.returncode == 0, result
    assert "checkout skipped (Git operation in progress)" in result.stdout
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin


def test_sync_pull_reports_merge_failure_without_overwriting_ignored_file(
    workspace: Workspace,
) -> None:
    track_latest_ignore(workspace)
    filename = "local.cache"
    excludes = workspace.cwd / "excludes"
    excludes.write_text(f"/{filename}\n", encoding="utf-8")
    workspace.git(workspace.source, "config", "core.excludesFile", str(excludes))
    local = workspace.source / filename
    local.write_bytes(b"keep me\n")
    origin = workspace.source.parent / "ignore origin"
    (origin / filename).write_bytes(b"upstream file\n")
    workspace.git(origin, "add", "--", filename)
    workspace.git(origin, "commit", "-m", "Track cache file")
    candidate = workspace.git(origin, "rev-parse", "HEAD").stdout.strip()
    attrs_origin = workspace.source.parent / "attributes origin"
    workspace.git(attrs_origin, "commit", "--allow-empty", "-m", "Advance attributes")
    attrs_tip = workspace.git(attrs_origin, "rev-parse", "HEAD").stdout.strip()

    result = workspace.run("sync", "--pull")

    assert result.returncode == 0, result
    assert f"pin saved at {candidate}; checkout merge failed" in result.stdout
    assert local.read_bytes() == b"keep me\n"
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin
    attrs = workspace.source.parent / "attributes checkout"
    assert workspace.git(attrs, "rev-parse", "HEAD").stdout.strip() == attrs_tip
    lock = workspace.manifest.with_suffix(".toml.lock")
    assert (
        tomllib.loads(lock.read_text(encoding="utf-8"))["sources"]["gitignore"]["pin"] == candidate
    )


def test_generate_and_check_keep_using_saved_pin_until_sync(workspace: Workspace) -> None:
    track_latest_ignore(workspace)
    assert workspace.run("sync").returncode == 0
    lock = workspace.manifest.with_suffix(".toml.lock")
    saved = lock.read_bytes()
    lock.write_bytes(saved.replace(workspace.pin.encode(), workspace.pin.upper().encode()))

    repeated = workspace.run("sync")

    assert repeated.returncode == 0, repeated
    assert f"gitignore: pin unchanged at {workspace.pin}" in repeated.stdout.splitlines()
    assert lock.read_bytes() == saved
    output = workspace.target / ".gitignore"
    candidate = advance_ignore_remote(workspace)

    generated = workspace.run("generate", "demo", "--write")

    assert generated.returncode == 0, generated
    assert output.read_bytes() == GENERATED
    assert_candidate_not_fetched(workspace, candidate)
    workspace.git(workspace.source, "fetch", "origin", "HEAD")
    checked = workspace.run("check", "demo")
    assert checked.returncode == 0, checked
    assert lock.read_bytes() == saved

    synced = workspace.run("sync")
    assert synced.returncode == 0, synced
    assert f"gitignore: pin updated {workspace.pin} -> {candidate}" in synced.stdout.splitlines()
    assert (
        tomllib.loads(lock.read_text(encoding="utf-8"))["sources"]["gitignore"]["pin"] == candidate
    )
    assert output.read_bytes() == GENERATED
    checked = workspace.run("check", "demo")
    assert checked.returncode == 1, checked
    assert "+updated-rule" in checked.stdout.splitlines(), checked


def test_latest_pin_survives_git_prune_in_existing_checkout(workspace: Workspace) -> None:
    track_latest_ignore(workspace)
    candidate = advance_ignore_remote(workspace)

    synced = workspace.run("sync")

    assert synced.returncode == 0, synced
    lock = workspace.manifest.with_suffix(".toml.lock")
    assert tomllib.loads(lock.read_text(encoding="utf-8")) == {
        "sources": {"gitignore": {"pin": candidate}}
    }
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin
    workspace.git(workspace.source, "reflog", "expire", "--expire=now", "--all")
    workspace.git(workspace.source, "gc", "--prune=now")

    generated = workspace.run("generate", "demo", "--write")
    assert generated.returncode == 0, generated
    assert (workspace.target / ".gitignore").read_bytes() == b"### Upstream\nupdated-rule\n"
    checked = workspace.run("check", "demo")
    assert checked.returncode == 0, checked


def test_missing_latest_pin_errors_only_for_backed_sections(workspace: Workspace) -> None:
    track_latest_ignore(workspace)

    result = workspace.run("generate", "demo", "--write")

    assert result.returncode == 1, result
    assert "sources.gitignore" in result.stderr, result
    assert "run gitstitch sync" in result.stderr, result
    assert not (workspace.target / ".gitignore").exists()

    configure_ignore(workspace, "sections = [{ text = 'local-rule' }]\n")
    result = workspace.run("generate", "demo", "--write")
    assert result.returncode == 0, result
    assert (workspace.target / ".gitignore").read_bytes() == b"local-rule\n"
    assert not workspace.manifest.with_suffix(".toml.lock").exists()


@pytest.mark.parametrize(
    "content",
    [
        "[broken\n",
        "[sources.gitignore]\npin = 'HEAD'\n",
        "[sources.gitignore]\npin = " + "9" * 5000 + "\n",
        "[sources.gitignore]\npin = " + "[" * 1000 + "0" + "]" * 1000 + "\n",
    ],
)
def test_generate_rejects_invalid_lock_that_sync_can_repair(
    workspace: Workspace, content: str
) -> None:
    track_latest_ignore(workspace)
    lock = workspace.manifest.with_suffix(".toml.lock")
    lock.write_text(content, encoding="utf-8")

    result = workspace.run("generate", "demo", "--write")
    assert result.returncode == 1, result
    assert lock.name in result.stderr, result
    assert lock.read_text(encoding="utf-8") == content
    assert not (workspace.target / ".gitignore").exists()

    result = workspace.run("sync")
    assert result.returncode == 0, result
    assert f"gitignore: pin saved at {workspace.pin}" in result.stdout.splitlines()
    assert tomllib.loads(lock.read_text(encoding="utf-8")) == {
        "sources": {"gitignore": {"pin": workspace.pin}}
    }


@pytest.mark.parametrize("args", [(), ("--pull",)], ids=["fetch-only", "pull"])
def test_sync_preserves_previous_lock_when_later_fetch_fails(
    workspace: Workspace, args: tuple[str, ...]
) -> None:
    track_latest_ignore(workspace)
    result = workspace.run("sync")
    assert result.returncode == 0, result
    lock = workspace.manifest.with_suffix(".toml.lock")
    previous = lock.read_bytes()
    candidate = advance_ignore_remote(workspace)
    origin = workspace.source.parent / "attributes origin"
    origin.rename(origin.with_name("unavailable attributes origin"))

    result = workspace.run("sync", *args)

    assert result.returncode == 1, result
    assert not result.stdout, result
    assert "gitattributes" in result.stderr, result
    workspace.git(workspace.source, "cat-file", "-e", f"{candidate}^{{commit}}")
    assert lock.read_bytes() == previous
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin


@pytest.mark.parametrize("args", [(), ("--pull",)], ids=["fetch-only", "pull"])
def test_sync_refuses_to_replace_a_lock_symlink(
    workspace: Workspace, args: tuple[str, ...]
) -> None:
    track_latest_ignore(workspace)
    advance_ignore_remote(workspace)
    lock = workspace.manifest.with_suffix(".toml.lock")
    original = workspace.manifest.read_bytes()
    lock.symlink_to(workspace.manifest)

    result = workspace.run("sync", *args)

    assert result.returncode == 1, result
    assert not result.stdout, result
    assert lock.name in result.stderr, result
    assert "regular" in result.stderr, result
    assert lock.is_symlink()
    assert workspace.manifest.read_bytes() == original
    assert workspace.git(workspace.source, "rev-parse", "HEAD").stdout.strip() == workspace.pin
