"""The packaged app keeps the full graph's memory log in its own folder,
owner-only, and copies an existing ~/.tradingagents log in once."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from engine import memory_log
from engine.full_debate import _build_config

BASE = {"llm_provider": "openai", "deep_think_llm": "m", "quick_think_llm": "m"}


def _mode(p: Path) -> int:
    return stat.S_IMODE(p.stat().st_mode)


def test_prepare_creates_owner_only_folder_and_file(tmp_path):
    target = tmp_path / "ud" / "memory" / "trading_memory.md"
    memory_log.prepare(target, legacy=tmp_path / "none.md")
    assert target.exists() and target.read_text() == ""
    assert _mode(target) == 0o600
    assert _mode(target.parent) == 0o700


def test_legacy_log_is_copied_once_and_only_made_private(tmp_path):
    legacy = tmp_path / "home" / ".tradingagents" / "memory" / "trading_memory.md"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("## NVDA 2026-05-01\nentry\n")
    legacy.chmod(0o644)
    before = legacy.read_bytes()
    target = tmp_path / "ud" / "memory" / "trading_memory.md"

    memory_log.prepare(target, legacy=legacy)
    assert target.read_text() == "## NVDA 2026-05-01\nentry\n"
    assert _mode(target) == 0o600
    assert legacy.read_bytes() == before  # never moved or edited
    assert _mode(legacy) == 0o600

    # Cleared later by the user: the old entries do not come back.
    target.unlink()
    memory_log.prepare(target, legacy=legacy)
    assert target.read_text() == ""
    assert legacy.exists()


def test_existing_app_log_is_not_overwritten(tmp_path):
    legacy = tmp_path / "legacy.md"
    legacy.write_text("old")
    target = tmp_path / "ud" / "memory" / "trading_memory.md"
    target.parent.mkdir(parents=True)
    target.write_text("new")
    target.chmod(0o644)
    memory_log.prepare(target, legacy=legacy)
    assert target.read_text() == "new"
    assert _mode(target) == 0o600


def test_build_config_uses_the_app_log_and_ignores_a_caller_path(tmp_path, monkeypatch):
    target = tmp_path / "ud" / "memory" / "trading_memory.md"
    monkeypatch.setenv("TAL_MEMORY_LOG", str(target))
    monkeypatch.setattr(memory_log, "LEGACY_PATH", tmp_path / "none.md")
    merged = _build_config({**BASE, "memory_log_path": "/tmp/elsewhere.md"})
    assert merged["memory_log_path"] == str(target)
    assert _mode(target) == 0o600


def test_without_the_variable_the_library_default_stays(monkeypatch):
    monkeypatch.delenv("TAL_MEMORY_LOG", raising=False)
    from tradingagents.default_config import DEFAULT_CONFIG

    assert _build_config(BASE)["memory_log_path"] == DEFAULT_CONFIG["memory_log_path"]


def test_unusable_location_turns_memory_off_instead_of_falling_back(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("TAL_MEMORY_LOG", str(blocker / "memory" / "trading_memory.md"))
    merged = _build_config(dict(BASE))
    assert merged["memory_log_path"] is None
    from tradingagents.agents.utils.memory import TradingMemoryLog

    log = TradingMemoryLog(merged)  # memory off: no file anywhere
    assert log.load_entries() == []


def test_symlinked_log_or_legacy_is_refused(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("do not touch")
    victim.chmod(0o644)
    target = tmp_path / "ud" / "memory" / "trading_memory.md"
    target.parent.mkdir(parents=True)
    target.symlink_to(victim)
    with pytest.raises(OSError):
        memory_log.prepare(target, legacy=tmp_path / "none.md")
    assert _mode(victim) == 0o644 and victim.read_text() == "do not touch"

    # A symlinked legacy log is not copied.
    target.unlink()
    legacy = tmp_path / "legacy-link.md"
    legacy.symlink_to(victim)
    memory_log.prepare(target, legacy=legacy)
    assert target.read_text() == ""


def test_secure_restores_owner_only_after_a_rewrite(tmp_path):
    target = tmp_path / "ud" / "memory" / "trading_memory.md"
    memory_log.prepare(target, legacy=tmp_path / "none.md")
    target.chmod(0o644)  # as after the library's temp-file replace
    memory_log.secure(target)
    assert _mode(target) == 0o600
