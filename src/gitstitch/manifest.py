"""Load and validate Gitstitch's TOML manifest."""

import re
import stat
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Collection


@dataclass(frozen=True, slots=True)
class Source:
    """An upstream repository checkout and its commit setting."""

    checkout: Path
    commit: str


@dataclass(frozen=True, slots=True)
class SectionConfig:
    """A configured upstream or inline section."""

    heading: str
    path: str | None
    text: str | None
    overrides: tuple[tuple[str, str | None], ...]
    blank_lines_before: int = 2
    insertions: tuple[tuple[int | None, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Output:
    """Configuration for one generated dotfile."""

    header: str
    tail: str
    sections: tuple[SectionConfig, ...]
    header_style: str = "open"


@dataclass(frozen=True, slots=True)
class Project:
    """A project directory and its configured outputs."""

    path: Path
    outputs: dict[str, Output]


@dataclass(frozen=True, slots=True)
class Manifest:
    """Validated manifest configuration."""

    sources: dict[str, Source]
    projects: dict[str, Project]
    lock_path: Path

    def load_pins(self) -> dict[str, str]:
        """Read and validate the sidecar, treating an absent file as empty.

        Returns:
            The saved commit IDs by source name.

        Raises:
            ManifestError: If the lock is not a regular file or its contents are invalid.
        """
        path = self.lock_path
        if not _regular_lock_exists(path):
            return {}
        location = str(path)
        try:
            with path.open("rb") as file:
                data = tomllib.load(file)
        except (tomllib.TOMLDecodeError, UnicodeDecodeError, ValueError, RecursionError) as error:
            raise ManifestError(location, str(error)) from error

        _keys(data, {"sources"}, location)
        sources_location = f"{location}: sources"
        sources = _table(data.get("sources", {}), sources_location)
        _keys(sources, _OUTPUTS, sources_location)
        pins: dict[str, str] = {}
        for name, value in sources.items():
            where = f"{sources_location}.{name}"
            entry = _table(value, where)
            _keys(entry, {"pin"}, where)
            pin_key = f"{where}.pin"
            pin = _string(entry.get("pin"), pin_key)
            if not _HEX_COMMIT.fullmatch(pin):
                raise ManifestError(pin_key, "expected a full hex commit ID")
            pins[name] = pin
        return pins

    def save_pins(self, pins: dict[str, str]) -> None:
        """Atomically replace the lock with the pins from a successful sync."""
        path = self.lock_path
        data = "\n".join(f'[sources.{name}]\npin = "{pin}"\n' for name, pin in pins.items())
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, prefix=f"{path.name}.", delete=False) as file:
                temporary = Path(file.name)
                file.write(data.encode("utf-8"))
            _regular_lock_exists(path)
            temporary.replace(path)
            temporary = None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


_OUTPUTS = {"gitignore", "gitattributes"}
_MAX_BLANK_LINES = 1000
_HEX_COMMIT = re.compile(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})\Z")
type _Table = dict[str, object]
type _OutputTables = dict[str, _Table]
type _Bundles = dict[str, list[object]]


class ManifestError(ValueError):
    """A manifest is unreadable or violates the configuration schema."""

    def __init__(self, location: str, detail: str) -> None:
        """Identify the invalid manifest field or file."""
        super().__init__(f"{location}: {detail}")


def load_manifest(path: Path) -> Manifest:
    """Load a manifest, resolving configured directories from its location.

    Returns:
        The validated manifest.

    Raises:
        ManifestError: If the file or manifest schema is invalid.
    """
    manifest_path = Path(path).resolve()
    try:
        with manifest_path.open("rb") as stream:
            data = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ManifestError(str(manifest_path), str(error)) from error
    root = _table(data, "manifest")
    _keys(root, {"sources", "profiles", "gitignore_bundles"}, "manifest")

    sources: dict[str, Source] = {}
    raw_sources = _table(root.get("sources", {}), "sources")
    _keys(raw_sources, _OUTPUTS, "sources")
    for name, raw in raw_sources.items():
        entry = _table(raw, f"sources.{name}")
        _keys(entry, {"checkout", "commit"}, f"sources.{name}")
        checkout = _string(entry.get("checkout", f"../{name}"), f"sources.{name}.checkout")
        commit_key = f"sources.{name}.commit"
        commit = _string(entry.get("commit"), commit_key)
        if commit != "latest" and not _HEX_COMMIT.fullmatch(commit):
            raise ManifestError(commit_key, "expected a full hex commit ID or 'latest'")
        sources[name] = Source(
            _resolve(manifest_path.parent, checkout, f"sources.{name}.checkout"), commit
        )

    bundles = _parse_bundles(root.get("gitignore_bundles", {}))
    projects = _parse_projects(root.get("profiles", {}), manifest_path.parent, bundles)
    return Manifest(sources, projects, manifest_path.with_name(f"{manifest_path.name}.lock"))


def _parse_bundles(raw: object) -> _Bundles:
    bundles: _Bundles = {}
    for name, value in _named_tables(raw, "gitignore_bundles").items():
        where = f"gitignore_bundles.{name}"
        sections = _section_list(value, where)
        for index, item in enumerate(sections):
            _parse_section(item, f"{where}[{index}]", 2)
        # Retain raw spacing so omitted values can inherit from the consuming output.
        bundles[name] = sections
    return bundles


def _parse_projects(raw: object, base: Path, bundles: _Bundles) -> dict[str, Project]:
    raw_profiles = _named_tables(raw, "profiles")
    profiles = _resolve_profiles(raw_profiles, bundles)
    projects: dict[str, Project] = {}
    for name, value in raw_profiles.items():
        where = f"profiles.{name}"
        entry = _table(value, where)
        if "path" in entry:
            path_key = f"{where}.path"
            destination = _resolve(base, _string(entry["path"], path_key), path_key)
            outputs = {
                f".{key}": _parse_output(
                    table, f"{where}.{key}", bundles if key == "gitignore" else None
                )
                for key, table in profiles[name].items()
            }
            projects[name] = Project(destination, outputs)
    return projects


def _regular_lock_exists(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode):
        raise ManifestError(str(path), "expected a regular lock file")
    return True


def _resolve_profiles(raw: _Table, bundles: _Bundles) -> dict[str, _OutputTables]:
    resolved: dict[str, _OutputTables] = {}
    for name in raw:
        chain: dict[str, _Table] = {}
        current: str | None = name
        while current is not None and current not in resolved:
            where = f"profiles.{current}"
            entry = _table(raw[current], where)
            _keys(entry, {"path", "extends", *_OUTPUTS}, where)
            chain[current] = entry
            current = _profile_parent(entry, where, raw)
            if current is not None and current in chain:
                location = f"{where}.extends"
                detail = f"inheritance cycle through {current!r}"
                raise ManifestError(location, detail)

        inherited = resolved[current] if current is not None else {}
        for child in reversed(chain):
            inherited = _merge_outputs(chain[child], f"profiles.{child}", inherited, bundles)
            resolved[child] = inherited
    return resolved


def _profile_parent(entry: _Table, where: str, names: Collection[str]) -> str | None:
    if "extends" not in entry:
        return None
    location = f"{where}.extends"
    parent = _string(entry["extends"], location)
    if parent not in names:
        raise ManifestError(location, f"unknown profile {parent!r}")
    return parent


def _merge_outputs(
    entry: _Table, where: str, inherited: _OutputTables, bundles: _Bundles
) -> _OutputTables:
    outputs = inherited.copy()
    for key in entry:
        if key in _OUTPUTS:
            location = f"{where}.{key}"
            table = _table(entry[key], location)
            # Validate declarations at their origin, even if no project uses them.
            _parse_output(table, location, bundles if key == "gitignore" else None)
            merged = outputs.get(key, {}) | table
            if "append_sections" in table:
                sections = _section_list(merged.get("sections", []), f"{location}.sections")
                appended = _section_list(
                    merged.pop("append_sections"), f"{location}.append_sections"
                )
                merged["sections"] = sections + appended
            outputs[key] = merged
    return outputs


def _parse_output(raw: object, where: str, bundles: _Bundles | None) -> Output:
    table = _table(raw, where)
    _keys(
        table,
        {"header", "header_style", "tail", "blank_lines_before", "sections", "append_sections"},
        where,
    )
    header = _string(table.get("header", ""), f"{where}.header")
    header_style_key = f"{where}.header_style"
    header_style = _string(table.get("header_style", "open"), header_style_key)
    if header_style not in {"open", "closed"}:
        raise ManifestError(header_style_key, "expected 'open' or 'closed'")
    tail = _string(table.get("tail", ""), f"{where}.tail")
    spacing_key = f"{where}.blank_lines_before"
    spacing = _blank_lines_before(table.get("blank_lines_before", 2), spacing_key)
    sections = tuple(
        section
        for key in ("sections", "append_sections")
        for index, item in enumerate(_section_list(table.get(key, []), f"{where}.{key}"))
        for section in _expand_section(item, f"{where}.{key}[{index}]", spacing, bundles)
    )
    return Output(header, tail, sections, header_style)


def _expand_section(
    raw: object, where: str, spacing: int, bundles: _Bundles | None
) -> tuple[SectionConfig, ...]:
    if bundles is None or not isinstance(raw, dict) or "use" not in raw:
        return (_parse_section(raw, where, spacing),)

    table = _table(raw, where)
    _keys(table, {"use"}, where)
    use_key = f"{where}.use"
    name = _string(table["use"], use_key)
    if name not in bundles:
        detail = f"unknown gitignore bundle {name!r}"
        raise ManifestError(use_key, detail)
    return tuple(
        _parse_section(item, f"gitignore_bundles.{name}[{index}]", spacing)
        for index, item in enumerate(bundles[name])
    )


def _section_list(raw: object | list[object], where: str) -> list[object]:
    if not isinstance(raw, list):
        raise ManifestError(where, "expected an array of tables")
    result: list[object] = []
    result.extend(raw)
    return result


def _parse_section(raw: object, where: str, default_spacing: int) -> SectionConfig:
    table = _table(raw, where)
    _keys(
        table,
        {"header", "heading", "blank_lines_before", "path", "text", "remove", "replace", "insert"},
        where,
    )
    if "header" in table and "heading" in table:
        raise ManifestError(where, "cannot combine header and heading")
    has_path, has_text = "path" in table, "text" in table
    if has_path == has_text:
        raise ManifestError(where, "define exactly one of path or text")
    section_path = (
        _safe_repo_path(_string(table["path"], f"{where}.path"), f"{where}.path")
        if has_path
        else None
    )
    header_key = "heading" if "heading" in table else "header"
    default_header = PurePosixPath(section_path).stem if section_path is not None else ""
    heading = _single_line(table.get(header_key, default_header), f"{where}.{header_key}")
    spacing_key = f"{where}.blank_lines_before"
    spacing = _blank_lines_before(table.get("blank_lines_before", default_spacing), spacing_key)
    text = _string(table["text"], f"{where}.text") if has_text else None
    insert_key = f"{where}.insert"
    if has_text and "insert" in table:
        raise ManifestError(insert_key, "inline text cannot have insertions")
    if has_text and ("remove" in table or "replace" in table):
        raise ManifestError(where, "inline text cannot have overrides")
    overrides = _parse_overrides(table, where)
    insertions = _parse_insertions(table.get("insert", []), insert_key)
    return SectionConfig(heading, section_path, text, overrides, spacing, insertions)


def _parse_overrides(table: _Table, where: str) -> tuple[tuple[str, str | None], ...]:
    overrides: list[tuple[str, str | None]] = []
    remove = table.get("remove", [])
    if not isinstance(remove, list):
        location = f"{where}.remove"
        raise ManifestError(location, "expected an array of strings")
    for index, target in enumerate(remove):
        overrides.append((_single_line(target, f"{where}.remove[{index}]"), None))
    replace = table.get("replace", {})
    for target, value in _table(replace, f"{where}.replace").items():
        overrides.append((
            _single_line(target, f"{where}.replace key"),
            _single_line(value, f"{where}.replace.{target}"),
        ))
    return tuple(overrides)


def _parse_insertions(raw: object, where: str) -> tuple[tuple[int | None, str], ...]:
    if not isinstance(raw, list):
        raise ManifestError(where, "expected an array of tables")
    insertions: list[tuple[int | None, str]] = []
    for index, item in enumerate(raw):
        location = f"{where}[{index}]"
        entry = _table(item, location)
        _keys(entry, {"after", "text"}, location)
        raw_after = entry.get("after")
        after = (
            None
            if raw_after is None or (isinstance(raw_after, str) and not raw_after)
            else _integer(raw_after, f"{location}.after", 1)
        )
        text = _string(entry.get("text"), f"{location}.text")
        insertions.append((after, text))
    return tuple(insertions)


def _safe_repo_path(value: str, where: str) -> str:
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or "\\" in value
        or "\x00" in value
        or any(part in {"", ".", ".."} for part in value.split("/"))
    ):
        raise ManifestError(where, "expected a safe repository-relative path")
    return value


def _resolve(base: Path, value: str, where: str) -> Path:
    if not value or "\x00" in value:
        raise ManifestError(where, "expected a nonempty path without NUL")
    return (base / value).resolve()


def _table(value: object, where: str) -> _Table:
    if not isinstance(value, dict):
        raise ManifestError(where, "expected a table")
    table: _Table = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise ManifestError(where, "table keys must be strings")
        table[key] = item
    return table


def _named_tables(value: object, where: str) -> dict[str, object]:
    table = _table(value, where)
    if any(not name or not isinstance(name, str) for name in table):
        raise ManifestError(where, "names must be nonempty strings")
    return table


def _keys(table: _Table, allowed: set[str], where: str) -> None:
    unknown = table.keys() - allowed
    if unknown:
        raise ManifestError(where, f"unknown key(s): {', '.join(sorted(unknown))}")


def _string(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise ManifestError(where, "expected a string")
    return value


def _single_line(value: object, where: str) -> str:
    text = _string(value, where)
    if "\n" in text or "\r" in text:
        raise ManifestError(where, "expected a single line")
    return text


def _integer(value: object, where: str, minimum: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ManifestError(where, f"expected an integer greater than or equal to {minimum}")
    return value


def _blank_lines_before(value: object, where: str) -> int:
    spacing = _integer(value, where, 0)
    if spacing > _MAX_BLANK_LINES:
        raise ManifestError(where, f"expected at most {_MAX_BLANK_LINES} blank lines")
    return spacing
