"""Plan and apply a batch of generated dotfiles."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from gitstitch.output import Change, apply_output, inspect_output
from gitstitch.render import Section, render_output
from gitstitch.sources import read_source, sync_source

if TYPE_CHECKING:
    from pathlib import Path

    from gitstitch.manifest import Manifest, Output


@dataclass(frozen=True, slots=True)
class PlannedOutput:
    """A file change and the project that owns it."""

    project: str
    change: Change


def plan_generation(manifest: Manifest, project: str | None = None) -> tuple[PlannedOutput, ...]:
    """Render and validate selected outputs before any changes are applied.

    Returns:
        The complete plan in manifest order.

    Raises:
        ValueError: A project, source, or destination is invalid.
    """
    if project is not None and project not in manifest.projects:
        message = f"unknown project {project!r}"
        raise ValueError(message)
    plan: list[PlannedOutput] = []
    claimed: set[Path] = set()
    for name, config in manifest.projects.items():
        if (project is not None and name != project) or not config.outputs:
            continue
        if not config.path.is_dir():
            message = f"{name}: project directory does not exist: {config.path}"
            raise ValueError(message)
        for filename, output in config.outputs.items():
            path = config.path / filename
            if path in claimed:
                message = f"{name}: duplicate destination: {path}"
                raise ValueError(message)
            try:
                change = inspect_output(path, _render(manifest, name, filename, output))
            except (OSError, RuntimeError, ValueError) as error:
                message = f"{name}: {path}: {error}"
                raise ValueError(message) from error
            claimed.add(path)
            plan.append(PlannedOutput(name, change))
    return tuple(plan)


def _render(manifest: Manifest, project: str, filename: str, output: Output) -> bytes:
    sections: list[Section] = []
    name = filename.removeprefix(".")
    for section in output.sections:
        text = section.text or ""
        if section.path is not None:
            source = manifest.sources.get(name)
            if source is None:
                message = f"{section.heading}: {section.path}: missing sources.{name} configuration"
                raise ValueError(message)
            data = read_source(name, source.checkout, source.commit, section.path)
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError as error:
                message = f"{section.heading}: {section.path}: upstream file is not UTF-8"
                raise ValueError(message) from error
        sections.append(
            Section(
                heading=section.heading,
                text=text,
                upstream_path=section.path,
                overrides=section.overrides,
                blank_lines_before=section.blank_lines_before,
                insertions=section.insertions,
                header_style=output.header_style,
            )
        )
    return render_output(
        project=project,
        output=filename,
        sections=tuple(sections),
        header=output.header,
        tail=output.tail,
    ).encode("utf-8")


def apply_generation(plan: tuple[PlannedOutput, ...]) -> tuple[Path, ...]:
    """Apply changed outputs and report progress if a later write fails.

    Returns:
        The paths successfully written.

    Raises:
        ValueError: A write failed or the plan became stale.
    """
    updated: list[Path] = []
    for item in plan:
        change = item.change
        if not change.changed:
            continue
        try:
            apply_output(change)
        except (OSError, ValueError) as error:
            progress = ", ".join(map(str, updated)) or "none"
            message = (
                f"{item.project}: could not update {change.path}: {error}\nUpdated: {progress}"
            )
            raise ValueError(message) from error
        updated.append(change.path)
    return tuple(updated)


def sync_sources(manifest: Manifest) -> dict[str, str]:
    """Fetch candidate commits for configured upstreams.

    Returns:
        The upstream name and candidate commit pairs.
    """
    return {name: sync_source(name, source.checkout) for name, source in manifest.sources.items()}
