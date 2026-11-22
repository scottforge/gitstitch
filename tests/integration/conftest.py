"""Shared fixtures and Git helpers for integration tests."""

import os
import shutil
import subprocess
import sysconfig
from dataclasses import dataclass
from textwrap import dedent
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class Workspace:
    """Paths and commands for a prepared integration-test workspace."""

    manifest: Path
    target: Path
    source: Path
    pin: str
    cwd: Path
    cli: str
    # Use this environment for in-process Git tests as well as subprocesses.
    env: dict[str, str]

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run the Gitstitch CLI against this workspace's manifest.

        Returns:
            The completed CLI process.
        """
        return self.invoke(self.cwd, "--manifest", str(self.manifest), *args)

    def invoke(self, cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
        """Run the Gitstitch CLI from ``cwd`` with the workspace environment.

        Returns:
            The completed CLI process.
        """
        return subprocess.run(
            [self.cli, *args],
            cwd=cwd,
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )

    def git(self, repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        """Run Git in ``repo`` using this workspace's environment.

        Returns:
            The completed Git process.
        """
        return git(self.env, repo, *args, check=check)


def git(
    env: dict[str, str], cwd: Path, *args: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )
    if check:
        assert result.returncode == 0, result
    return result


def init_repo(env: dict[str, str], path: Path, filename: str, content: bytes) -> None:
    path.mkdir()
    git(env, path, "init", "--initial-branch=main", "--object-format=sha1")
    (path / filename).write_bytes(content)
    git(env, path, "add", "--", filename)
    git(env, path, "commit", "-m", "Initial fixture")


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    cli = shutil.which("gitstitch", path=sysconfig.get_path("scripts"))
    assert cli is not None, "Install the gitstitch console script with uv sync --offline --locked"

    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TEMPLATE_DIR=str(tmp_path / "empty-template"),
        GIT_CEILING_DIRECTORIES=str(tmp_path),
        GIT_ALLOW_PROTOCOL="file",
        GIT_TERMINAL_PROMPT="0",
        GIT_AUTHOR_NAME="Fixture Author",
        GIT_AUTHOR_EMAIL="fixture@example.invalid",
        GIT_AUTHOR_DATE="2000-01-01T00:00:00Z",
        GIT_COMMITTER_NAME="Fixture Author",
        GIT_COMMITTER_EMAIL="fixture@example.invalid",
        GIT_COMMITTER_DATE="2000-01-01T00:00:00Z",
        LC_ALL="C",
    )
    (tmp_path / "empty-template").mkdir()
    manifest_dir = tmp_path / "config"
    manifest_dir.mkdir()
    cwd = tmp_path / "unrelated"
    cwd.mkdir()

    source = tmp_path / "ignore checkout"
    ignore_origin = tmp_path / "ignore origin"
    init_repo(env, ignore_origin, "Python.gitignore", b"*.pyc\n")
    git(env, tmp_path, "clone", "--no-local", ignore_origin.as_uri(), str(source))
    pin = git(env, source, "rev-parse", "HEAD").stdout.strip()

    attrs = tmp_path / "attributes checkout"
    attrs_origin = tmp_path / "attributes origin"
    init_repo(env, attrs_origin, "Python.gitattributes", b"*.py text\n")
    git(env, tmp_path, "clone", "--no-local", attrs_origin.as_uri(), str(attrs))
    attrs_pin = git(env, attrs, "rev-parse", "HEAD").stdout.strip()
    env.update(
        GIT_CONFIG_COUNT="2",
        GIT_CONFIG_KEY_0=f"url.{ignore_origin.as_uri()}.insteadOf",
        GIT_CONFIG_VALUE_0="https://github.com/github/gitignore.git",
        GIT_CONFIG_KEY_1=f"url.{attrs_origin.as_uri()}.insteadOf",
        GIT_CONFIG_VALUE_1="https://github.com/gitattributes/gitattributes.git",
    )

    target = tmp_path / "demo"
    init_repo(env, target, "README.md", b"Fixture project\n")
    # Keep this provisional layout shared with the write tests.
    manifest = manifest_dir / "gitstitch.toml"
    manifest.write_text(
        dedent(f"""\
            [sources.gitignore]
            checkout = '../{source.name}'
            commit = '{pin}'

            [sources.gitattributes]
            checkout = '../{attrs.name}'
            commit = '{attrs_pin}'

            [profiles.demo]
            path = '../demo'

            [profiles.demo.gitignore]

            [[profiles.demo.gitignore.sections]]
            heading = 'Upstream'
            path = 'Python.gitignore'
            """),
        encoding="utf-8",
    )
    return Workspace(manifest, target, source, pin, cwd, cli, env)
