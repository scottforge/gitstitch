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
        [profiles.app]
        path = "app"
        extends = "language"

        [profiles.app.gitignore]
        header = ""
        header_style = "open"

        [profiles.language]
        extends = "base"

        [profiles.language.gitignore]
        tail = "language tail"

        [profiles.base]
        path = "base"

        [profiles.base.gitignore]
        header = "base header"
        header_style = "closed"
        tail = "base tail"
        sections = [{ text = "base section" }]

        [profiles.base.gitattributes]
        header = "attributes"
        """,
    )

    assert list(manifest.projects) == ["app", "base"]
    assert manifest.projects["base"].path == tmp_path / "base"
    project = manifest.projects["app"]
    assert project.path == tmp_path / "app"
    assert set(project.outputs) == {".gitignore", ".gitattributes"}
    assert project.outputs[".gitattributes"].header == "attributes"
    output = project.outputs[".gitignore"]
    assert (output.header, output.header_style, output.tail) == ("", "open", "language tail")
    assert [section.text for section in output.sections] == ["base section"]


def test_gitignore_bundles_expand_in_place_with_the_consuming_output_spacing(
    tmp_path: Path,
) -> None:
    manifest = _load(
        tmp_path,
        """
        [profiles.base]
        path = "base"

        [profiles.base.gitignore]
        blank_lines_before = 4
        sections = [{ text = "before" }, { use = "editor" }, { text = "after" }]

        [profiles.app]
        extends = "base"
        path = "app"

        [profiles.app.gitignore]
        blank_lines_before = 1
        append_sections = [{ use = "editor" }, { text = "last" }]

        [profiles.replaced]
        extends = "base"
        path = "replaced"

        [profiles.replaced.gitignore]
        sections = [{ use = "editor" }]

        [gitignore_bundles]
        editor = [
            { path = "Global/Editor.gitignore", heading = "Editor", remove = ["# Editor"] },
            { text = "!settings.json", blank_lines_before = 0 },
        ]
        """,
    )

    base = manifest.projects["base"].outputs[".gitignore"].sections
    assert [section.blank_lines_before for section in base] == [4, 4, 0, 4]
    app = manifest.projects["app"].outputs[".gitignore"].sections
    assert [(section.path, section.text, section.blank_lines_before) for section in app] == [
        (None, "before", 1),
        ("Global/Editor.gitignore", None, 1),
        (None, "!settings.json", 0),
        (None, "after", 1),
        ("Global/Editor.gitignore", None, 1),
        (None, "!settings.json", 0),
        (None, "last", 1),
    ]
    assert app[1].heading == "Editor"
    assert app[1].overrides == (("# Editor", None),)
    assert manifest.projects["replaced"].outputs[".gitignore"].sections == base[1:3]


@pytest.mark.parametrize(
    ("toml", "message"),
    [
        ("gitignore_bundles = []", r"gitignore_bundles: expected a table"),
        ("[gitignore_bundles]\nunused = {}", r"gitignore_bundles\.unused: expected an array"),
        ("[gitignore_bundles]\nunused = [42]", r"gitignore_bundles\.unused\[0\]: expected a table"),
        (
            '[gitignore_bundles]\nunused = [{ path = "../bad" }]',
            r"gitignore_bundles\.unused\[0\]\.path: expected a safe",
        ),
        (
            '[gitignore_bundles]\nother = []\nunused = [{ use = "other" }]',
            r"gitignore_bundles\.unused\[0\]: unknown key\(s\): use",
        ),
    ],
)
def test_invalid_unused_gitignore_bundles_report_the_definition(
    tmp_path: Path, toml: str, message: str
) -> None:
    with pytest.raises(ManifestError, match=message):
        _load(tmp_path, toml)


@pytest.mark.parametrize(
    ("output", "declaration", "message"),
    [
        (
            "gitignore",
            'sections = [{ text = "first" }, { use = "missing" }]',
            r"gitignore\.sections\[1\]\.use: unknown gitignore bundle 'missing'",
        ),
        (
            "gitignore",
            "append_sections = [{ use = 42 }]",
            r"gitignore\.append_sections\[0\]\.use: expected a string",
        ),
        (
            "gitignore",
            'sections = [{ use = "editor", text = "extra" }]',
            r"gitignore\.sections\[0\]: unknown key\(s\): text",
        ),
        (
            "gitattributes",
            'append_sections = [{ use = "editor" }]',
            r"gitattributes\.append_sections\[0\]: unknown key\(s\): use",
        ),
    ],
)
def test_invalid_bundle_references_report_the_declaring_profile(
    tmp_path: Path, output: str, declaration: str, message: str
) -> None:
    with pytest.raises(ManifestError, match=rf"profiles\.base\.{message}"):
        _load(
            tmp_path, f"[gitignore_bundles]\neditor = []\n[profiles.base.{output}]\n{declaration}"
        )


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

        [profiles.app]
        path = "app"
        extends = "child"

        [profiles.app.gitignore]
        blank_lines_before = 1
        append_sections = [{ text = "app" }]

        [profiles.app.gitattributes]
        append_sections = [{ text = "new output" }]

        [profiles.replaced]
        path = "replaced"
        extends = "child"

        [profiles.replaced.gitignore]
        sections = [{ text = "replacement" }]
        append_sections = [{ text = "after replacement" }]

        [profiles.empty]
        path = "empty"
        extends = "child"

        [profiles.empty.gitignore]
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
            '[profiles.a]\npath = "a"\nextends = "b"\n[profiles.b]\nextends = "a"',
            r"profiles\.[ab]\.extends: .*cycle",
        ),
        ('[profiles.a]\nextends = ["base"]', r"profiles\.a\.extends: expected a string"),
        ("[profiles.app]\npath = 42", r"profiles\.app\.path: expected a string"),
        ('[profiles.app]\npath = ""', r"profiles\.app\.path: expected a nonempty path"),
        ('[projects.app]\npath = "app"', r"manifest: unknown key\(s\): projects"),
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
            [profiles.app]
            path = "app"
            extends = "a"
            [profiles.app.gitignore]
            append_sections = [{ text = "app", blank_lines_before = -1 }]
            """,
            r"profiles\.app\.gitignore\.append_sections\[0\]\.blank_lines_before: expected",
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
        '[profiles.app]\npath = "app"\nextends = "p0"',
    )

    assert manifest.projects["app"].outputs[".gitignore"].header == "base"
