"""Render generated output from ordered sections."""

from dataclasses import dataclass
from itertools import starmap


@dataclass(frozen=True, slots=True)
class Section:
    """A labeled block of text and optional upstream line overrides."""

    heading: str
    text: str
    upstream_path: str | None = None
    overrides: tuple[tuple[str, str | None], ...] = ()


def render_output(
    *,
    project: str,
    output: str,
    sections: tuple[Section, ...],
    header: str = "",
    tail: str = "",
) -> str:
    """Render sections, rejecting overrides without a unique original match.

    Returns:
        The generated text with LF endings and one final newline.
    """
    blocks = [_normalize(header).strip("\n")]
    for section in sections:
        context = f"{project}: {output}: {section.heading}: {section.upstream_path or '<inline>'}"
        content = _render_section(section, context)
        blocks.append(f"### {section.heading}\n{content}".rstrip("\n"))
    blocks.append(_normalize(tail).strip("\n"))
    return "\n\n\n".join(part for part in blocks if part) + "\n"


def _normalize(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _render_section(section: Section, context: str) -> str:
    text = _normalize(section.text)
    original = text.removesuffix("\n").split("\n") if text else []
    edits: dict[int, str | None] = {}
    for target, replacement in section.overrides:
        matches = [index for index, line in enumerate(original) if line == target]
        if len(matches) != 1 or matches[0] in edits:
            message = f"{context}: override must target one unedited original line: {target!r}"
            raise ValueError(message)
        edits[matches[0]] = replacement
    lines = starmap(edits.get, enumerate(original))
    return _normalize("\n".join(line for line in lines if line is not None)).strip("\n")
