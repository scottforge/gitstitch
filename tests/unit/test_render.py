"""Specify exact rendering and overrides for in-memory Git dotfile sections."""

import pytest

from gitstitch.render import Section, render_output


def test_render_output_preserves_layout_and_rule_order() -> None:
    """Render ordered blocks with LF endings and keep repeated rules."""
    result = render_output(
        project="python-template",
        output=".gitignore",
        header="\r\n# Generated\r\n\r\n",
        sections=(
            Section(
                heading="Upstream",
                text="\r\n \r\n# Bytecode\r\n*.pyc\r\n\r\n!keep.pyc\r\n*.pyc\r\ncache\\ \r\n\r\n",
                upstream_path="templates/Python.gitignore",
            ),
            Section(heading="Local", text="\n.env\n.env\n"),
        ),
        tail="\n# End\n\n",
    )

    assert result == (
        "# Generated\n\n\n"
        "### Upstream\n \n# Bytecode\n*.pyc\n\n!keep.pyc\n*.pyc\ncache\\ \n\n\n"
        "### Local\n.env\n.env\n\n\n"
        "# End\n"
    )


def test_render_output_applies_section_overrides_to_original_lines() -> None:
    """Remove a comment and replace a rule in place within one section."""
    result = render_output(
        project="python-template",
        output=".gitignore",
        sections=(
            Section(
                heading="Upstream",
                text="# Drop this comment\n*.pyc\n!keep.pyc\n*.pyc.tmp\n",
                upstream_path="templates/Python.gitignore",
                overrides=(
                    ("# Drop this comment", None),
                    ("*.pyc", "!keep.pyc"),
                    ("!keep.pyc", "!keep.pyo"),
                ),
            ),
            Section(heading="Local", text="*.pyc\n"),
        ),
    )

    assert result == "### Upstream\n!keep.pyc\n!keep.pyo\n*.pyc.tmp\n\n\n### Local\n*.pyc\n"


@pytest.mark.parametrize(
    ("text", "edits"),
    [
        pytest.param("build.log.tmp\n", (("build.log", None),), id="missing"),
        pytest.param("build.log\n!build.log\nbuild.log\n", (("build.log", None),), id="ambiguous"),
        # The first replacement leaves the line intact, so both edits could match sequentially.
        pytest.param(
            "build.log\n", (("build.log", "build.log"), ("build.log", None)), id="overlap"
        ),
    ],
)
def test_render_output_rejects_invalid_overrides_with_context(
    text: str, edits: tuple[tuple[str, str | None], ...]
) -> None:
    """Report the project, output, section, upstream path, and offending line."""
    sections = (
        Section(
            heading="Build artifacts",
            text=text,
            upstream_path="templates/Common.ignore",
            overrides=edits,
        ),
    )

    with pytest.raises(ValueError, match=r"build\.log") as error:
        render_output(project="demo-project", output=".gitignore", sections=sections)

    message = str(error.value)
    assert "demo-project" in message
    assert ".gitignore" in message
    assert "Build artifacts" in message
    assert "templates/Common.ignore" in message
