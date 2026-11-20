"""Render generated output from ordered sections."""

from dataclasses import dataclass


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
    """Render sections into output text."""
    message = "rendering is not implemented"
    raise NotImplementedError(message)
