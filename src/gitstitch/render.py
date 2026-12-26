"""Render generated output from ordered sections."""

from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Section:
    """A labeled block of text and optional upstream line overrides."""

    heading: str
    text: str
    upstream_path: str | None = None
    overrides: tuple[tuple[str, str | None], ...] = ()
    blank_lines_before: int = 2
    insertions: tuple[tuple[int | None, str], ...] = ()
    header_style: str = "open"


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
    blocks: list[str] = []
    _append_block(blocks, _normalize(header).strip("\n"), 2)
    for section in sections:
        label = section.heading or "<no heading>"
        context = f"{project}: {output}: {label}: {section.upstream_path or '<inline>'}"
        content = _render_section(section, context)
        if section.heading:
            suffix = " ###" if section.header_style == "closed" else ""
            content = f"### {section.heading}{suffix}\n{content}".rstrip("\n")
        _append_block(blocks, content, section.blank_lines_before)
    _append_block(blocks, _normalize(tail).strip("\n"), 2)
    return "".join(blocks) + "\n"


def _append_block(blocks: list[str], content: str, blank_lines: int) -> None:
    if content:
        if blocks:
            blocks.append("\n" * (blank_lines + 1))
        blocks.append(content)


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
    insertions: defaultdict[int, list[str]] = defaultdict(list)
    appended: list[str] = []
    for after, inserted in section.insertions:
        if after is None:
            if inserted:
                appended.append(_normalize(inserted).removesuffix("\n"))
            continue
        if not 1 <= after <= len(original):
            message = f"{context}: insertion anchor {after} is outside the original template"
            raise ValueError(message)
        if inserted:
            insertions[after - 1].append(_normalize(inserted).removesuffix("\n"))
    lines: list[str] = []
    for index, line in enumerate(original):
        edited = edits.get(index, line)
        if edited is not None:
            lines.append(_normalize(edited))
        lines.extend(insertions.get(index, ()))
    lines.extend(appended)
    return "\n".join(lines).strip("\n")
