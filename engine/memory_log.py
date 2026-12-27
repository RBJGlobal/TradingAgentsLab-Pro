"""Where the full graph keeps its cross-run memory log, in the packaged app.

The upstream library appends every decision to a plain Markdown file
(``tradingagents/agents/utils/memory.py``) and by default puts it in
``~/.tradingagents/memory/trading_memory.md``. The packaged app instead sets
``TAL_MEMORY_LOG`` to a path inside its own user-data folder, and this
module prepares that file before a run:

- the folder is created owner-only (0700) and the file owner-only (0600);
- the first time, an existing log at the old location is COPIED in, so past
  runs keep informing new ones. The old file is never moved, changed or
  deleted. A marker file records that this was done, so clearing the new
  log later does not bring the old entries back.

Development runs (no ``TAL_MEMORY_LOG``) keep the library default.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Optional

from .private_files import tighten

LEGACY_PATH = Path.home() / ".tradingagents" / "memory" / "trading_memory.md"
_MARKER = ".legacy-memory-copied"


def configured_path() -> Optional[Path]:
    raw = (os.environ.get("TAL_MEMORY_LOG") or "").strip()
    return Path(raw) if raw else None


def _refuse_symlink(p: Path) -> None:
    if p.is_symlink():
        raise OSError(f"{p.name} is a symbolic link")


def secure(path: Path) -> None:
    """Owner-only again after the library rewrote the file (it replaces it
    through a temp file, which takes the process umask)."""
    _refuse_symlink(path.parent)
    _refuse_symlink(path)
    if path.exists():
        os.chmod(path, 0o600, follow_symlinks=False)


def prepare(path: Path, legacy: Path = LEGACY_PATH) -> Path:
    """Create the log owner-only, copying the legacy log in once.

    Symbolic links are refused for the folder, the log and the legacy file,
    so the copy and the permission changes never land on another file.
    """
    folder = path.parent
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    _refuse_symlink(folder)
    os.chmod(folder, 0o700)
    tighten(legacy)
    _refuse_symlink(path)
    marker = folder / _MARKER
    if not marker.exists():
        if (
            not path.exists()
            and legacy.is_file()
            and not legacy.is_symlink()
            and legacy.resolve() != path.resolve()
        ):
            tmp = path.with_suffix(".copying")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            src_fd = os.open(legacy, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "wb") as out, os.fdopen(src_fd, "rb") as src:
                shutil.copyfileobj(src, out)
            os.replace(tmp, path)
            sys.stderr.write("[memory] copied the existing memory log into the app's folder\n")
        os.close(os.open(marker, os.O_WRONLY | os.O_CREAT, 0o600))
    if not path.exists():
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600))
    os.chmod(path, 0o600, follow_symlinks=False)
    return path


def apply_to(config: dict) -> dict:
    """Point a library config at the app's memory log when one is set.

    If the log cannot be prepared, memory is turned off for the run rather
    than falling back to the old shared location.
    """
    target = configured_path()
    if target is None:
        return config
    try:
        config["memory_log_path"] = str(prepare(target))
    except OSError as exc:
        sys.stderr.write(f"[memory] memory log unavailable ({type(exc).__name__}); running without it\n")
        config["memory_log_path"] = None
    return config
