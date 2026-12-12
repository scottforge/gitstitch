"""Inspect and atomically replace generated Git dotfiles."""

import os
import stat
import sys
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

type _Fingerprint = tuple[int, int, int, int, int, int]


@dataclass(frozen=True)
class _File:
    data: bytes
    fingerprint: _Fingerprint


@dataclass(frozen=True)
class Snapshot:
    """Capture both files, including their absence and metadata."""

    output_state: _File | None
    backup_state: _File | None

    @property
    def output(self) -> bytes | None:
        """Original output bytes, or None when the output is missing."""
        return None if self.output_state is None else self.output_state.data


@dataclass(frozen=True)
class Change:
    """Describe a planned output and its original state."""

    path: Path
    before: Snapshot
    after: bytes

    @property
    def changed(self) -> bool:
        """Whether the destination needs to be written."""
        return self.before.output != self.after


def _fingerprint(info: os.stat_result) -> _Fingerprint:
    """Return metadata that can be compared across path and descriptor stats."""
    # Reads can change atime; that should not invalidate a plan.
    # Windows lstat reports creation time as ctime, while fstat reports change time.
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_mtime_ns,
        info.st_birthtime_ns if sys.platform == "win32" else info.st_ctime_ns,
    )


def _open_regular(path: str, flags: int) -> int:
    # Nonblocking open avoids hanging if a regular file is swapped for a FIFO.
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))


def _stale(path: Path) -> ValueError:
    return ValueError(f"{path}: file changed; make a new generation plan")


def _read(path: Path) -> _File | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        message = f"{path}: expected a regular file, not a symlink or other file type"
        raise ValueError(message)

    fingerprint = _fingerprint(info)
    try:
        with open(path, "rb", opener=_open_regular) as file:
            if _fingerprint(os.fstat(file.fileno())) != fingerprint:
                raise _stale(path)
            data = file.read()
        current = path.lstat()
    except FileNotFoundError as error:
        raise _stale(path) from error
    except OSError as error:
        message = f"{path}: could not read file: {error}"
        raise OSError(message) from error
    if _fingerprint(current) != fingerprint:
        raise _stale(path)
    return _File(data, fingerprint)


def _backup_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.bak")


def inspect_output(path: Path, after: bytes) -> Change:
    """Validate and snapshot an output and its backup without writing either.

    Returns:
        The proposed change and the state it was based on.
    """
    return Change(path, Snapshot(_read(path), _read(_backup_path(path))), after)


def _stage(path: Path, data: bytes, pending: set[Path]) -> Path:
    with NamedTemporaryFile(dir=path.parent, prefix=f"{path.name}.", delete=False) as file:
        temporary = Path(file.name)
        pending.add(temporary)
        _ = file.write(data)
    return temporary


def _install(temporary: Path, destination: Path, pending: set[Path]) -> None:
    _ = temporary.replace(destination)
    pending.remove(temporary)


def _recheck(path: Path, expected: _File | None) -> None:
    if _read(path) != expected:
        raise _stale(path)


def _restore(backup: Path, previous: Path | None) -> None:
    if previous is None:
        backup.unlink(missing_ok=True)
        return
    _ = previous.replace(backup)


def _replace_pair(
    path: Path, replacement: Path, saved: Path, previous: Path | None, pending: set[Path]
) -> None:
    backup = _backup_path(path)
    try:
        _install(saved, backup, pending)
    except OSError:
        if previous is not None:
            pending.add(previous)
        raise
    try:
        _install(replacement, path, pending)
    except OSError as error:
        try:
            _restore(backup, previous)
        except OSError as recovery_error:
            retained = "" if previous is None else f"; previous backup retained at {previous}"
            message = f"{error}; could not restore {backup}: {recovery_error}{retained}"
            raise OSError(message) from recovery_error
        raise


def _apply(change: Change, pending: set[Path]) -> None:
    path = change.path
    backup = _backup_path(path)
    before = change.before
    original = before.output
    previous = (
        None
        if original is None or before.backup_state is None
        else _stage(backup, before.backup_state.data, pending)
    )
    replacement = _stage(path, change.after, pending)
    saved = None if original is None else _stage(backup, original, pending)

    # shortcut: rechecks and replacements aren't one operation; concurrent writers need a lock.
    _recheck(backup, before.backup_state)
    _recheck(path, before.output_state)
    if saved is None:
        _install(replacement, path, pending)
        return

    try:
        if previous is not None:
            pending.remove(previous)
        _replace_pair(path, replacement, saved, previous, pending)
    except KeyboardInterrupt as error:
        if previous is not None:
            pending.discard(previous)
        retained = "" if previous is None else f"; check for the previous backup at {previous}"
        message = f"{path}: update interrupted{retained}"
        raise OSError(message) from error
    else:
        if previous is not None:
            pending.add(previous)


def apply_output(change: Change) -> None:
    """Apply one changed output, restoring the previous backup on failure.

    Refuse stale plans before replacing either file.

    Raises:
        OSError: Writing or restoring either file failed.
    """
    if not change.changed:
        return
    pending: set[Path] = set()
    try:
        _apply(change, pending)
    except OSError as error:
        message = f"{change.path}: could not apply output: {error}"
        raise OSError(message) from error
    finally:
        for temporary in pending:
            # Cleanup must not mask a write or recovery error.
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
