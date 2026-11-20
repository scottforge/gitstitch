"""Tests for loading Gitstitch manifests."""

from typing import TYPE_CHECKING

import pytest

from gitstitch.manifest import ManifestError, load_manifest

if TYPE_CHECKING:
    from pathlib import Path

    from gitstitch.manifest import Manifest


def _load(tmp_path: Path, toml: str) -> Manifest:
    path = tmp_path / "gitstitch.toml"
    path.write_text(toml, encoding="utf-8")
    return load_manifest(path)


def test_project_inherits_outputs_through_forward_references(tmp_path: Path) -> None:
    manifest = _load(
        tmp_path,
        """
        [projects.app]
        path = "app"
        extends = "language"

        [projects.app.gitignore]
        header = ""
        header_style = "open"

        [profiles.language]
        extends = "base"

        [profiles.language.gitignore]
        tail = "language tail"

        [profiles.base.gitignore]
        header = "base header"
        header_style = "closed"
        tail = "base tail"
        sections = [{ text = "base section" }]

        [profiles.base.gitattributes]
        header = "attributes"
        """,
    )

    assert set(manifest.projects) == {"app"}
    project = manifest.projects["app"]
    assert project.path == tmp_path / "app"
    assert set(project.outputs) == {".gitignore", ".gitattributes"}
    assert project.outputs[".gitattributes"].header == "attributes"
    output = project.outputs[".gitignore"]
    assert (output.header, output.header_style, output.tail) == ("", "open", "language tail")
    assert [section.text for section in output.sections] == ["base section"]


def test_sections_replace_and_append_in_ancestor_order(tmp_path: Path) -> None:
    manifest = _load(
        tmp_path,
        """
        [profiles.base.gitignore]
        blank_lines_before = 4
        sections = [{ text = "base" }, { text = "explicit zero", blank_lines_before = 0 }]
        append_sections = [{ text = "duplicate" }]

        [profiles.child]
        extends = "base"

        [profiles.child.gitignore]
        append_sections = [{ text = "duplicate" }]

        [projects.app]
        path = "app"
        extends = "child"

        [projects.app.gitignore]
        blank_lines_before = 1
        append_sections = [{ text = "app" }]

        [projects.app.gitattributes]
        append_sections = [{ text = "new output" }]

        [projects.replaced]
        path = "replaced"
        extends = "child"

        [projects.replaced.gitignore]
        sections = [{ text = "replacement" }]
        append_sections = [{ text = "after replacement" }]

        [projects.empty]
        path = "empty"
        extends = "child"

        [projects.empty.gitignore]
        sections = []
        """,
    )

    app = manifest.projects["app"].outputs
    assert [
        (section.text, section.blank_lines_before) for section in app[".gitignore"].sections
    ] == [("base", 1), ("explicit zero", 0), ("duplicate", 1), ("duplicate", 1), ("app", 1)]
    assert [section.text for section in app[".gitattributes"].sections] == ["new output"]
    replaced = manifest.projects["replaced"].outputs[".gitignore"]
    assert [(section.text, section.blank_lines_before) for section in replaced.sections] == [
        ("replacement", 4),
        ("after replacement", 4),
    ]
    assert manifest.projects["empty"].outputs[".gitignore"].sections == ()


@pytest.mark.parametrize(
    ("toml", "message"),
    [
        ('[profiles.a]\nextends = "missing"', r"profiles\.a\.extends: unknown profile"),
        ('[profiles.a]\nextends = "a"', r"profiles\.a\.extends: .*cycle"),
        (
            '[profiles.a]\nextends = "b"\n[profiles.b]\nextends = "a"',
            r"profiles\.[ab]\.extends: .*cycle",
        ),
        ('[profiles.a]\nextends = ["base"]', r"profiles\.a\.extends: expected a string"),
        ('[profiles.a]\npath = "app"', r"profiles\.a: unknown key\(s\): path"),
        ('[profiles.a]\n[projects.app]\nextends = "a"', r"projects\.app\.path: expected a string"),
        (
            '[projects.a]\npath = "a"\n[projects.b]\npath = "b"\nextends = "a"',
            r"projects\.b\.extends: unknown profile",
        ),
        (
            '[projects.app]\npath = "app"\nextends = ["base"]',
            r"projects\.app\.extends: expected a string",
        ),
        (
            '[profiles.a.gitignore]\nappend_sections = "bad"',
            r"profiles\.a\.gitignore\.append_sections: expected an array of tables",
        ),
        (
            '[profiles.a.gitignore]\nappend_sections = [{ text = "ok" }, "bad"]',
            r"profiles\.a\.gitignore\.append_sections\[1\]: expected a table",
        ),
        (
            '[profiles.a.gitignore]\nappend_sections = [{ path = "../bad" }]',
            r"profiles\.a\.gitignore\.append_sections\[0\]\.path: expected a safe",
        ),
        (
            '[profiles.a.gitignore]\nsections = [{ text = "", typo = true }]',
            r"profiles\.a\.gitignore\.sections\[0\]: unknown key\(s\): typo",
        ),
        (
            "[profiles.a.gitignore]\nappend_section = []",
            r"profiles\.a\.gitignore: unknown key\(s\): append_section",
        ),
        (
            """
            [profiles.a.gitignore]
            sections = [{ text = "base" }]
            [projects.app]
            path = "app"
            extends = "a"
            [projects.app.gitignore]
            append_sections = [{ text = "app", blank_lines_before = -1 }]
            """,
            r"projects\.app\.gitignore\.append_sections\[0\]\.blank_lines_before: expected",
        ),
    ],
)
def test_invalid_inheritance_reports_the_declaring_field(
    tmp_path: Path, toml: str, message: str
) -> None:
    with pytest.raises(ManifestError, match=message):
        _load(tmp_path, toml)


def test_long_forward_chain_resolves_without_recursion(tmp_path: Path) -> None:
    chain = "\n".join(f'[profiles.p{i}]\nextends = "p{i + 1}"' for i in range(1500))
    manifest = _load(
        tmp_path,
        f'{chain}\n[profiles.p1500.gitignore]\nheader = "base"\n'
        '[projects.app]\npath = "app"\nextends = "p0"',
    )

    assert manifest.projects["app"].outputs[".gitignore"].header == "base"
