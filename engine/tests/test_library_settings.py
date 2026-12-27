"""Tracing stays off and market data is parsed by the standard json module."""

import ast
import os
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
REPO = ENGINE.parent

_PROBE = """
import json, sys
{setup}
import tradingagents
from engine import full_debate
from curl_cffi.requests import models
from langsmith import utils
print(models.loads is json.loads, bool(utils.tracing_is_enabled()))
"""


def _probe(tmp_path, setup, planted):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LANGSMITH", "LANGCHAIN"))}
    env.pop("PYTHON_DOTENV_DISABLED", None)
    env.update(PYTHONPATH=str(REPO), HOME=str(tmp_path), **planted)
    out = subprocess.run(
        [sys.executable, "-c", _PROBE.format(setup=setup)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    assert out.returncode == 0, out.stderr[-800:]
    return out.stdout.strip().splitlines()[-1]


_APPLY = "from engine.library_settings import apply; apply()"
_NAMES = ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2")


def test_planted_variables_cannot_turn_tracing_on(tmp_path):
    planted = {n: "true" for n in _NAMES}
    assert _probe(tmp_path, "", planted).endswith("True")  # control: they would
    assert _probe(tmp_path, _APPLY, planted) == "True False"


def test_a_planted_env_file_cannot_turn_tracing_on(tmp_path):
    (tmp_path / ".env").write_text("".join(f"{n}=true\n" for n in _NAMES))
    assert _probe(tmp_path, "", {}).endswith("True")  # control: it would
    assert _probe(tmp_path, _APPLY, {}) == "True False"


def test_the_response_parser_is_still_a_module_level_name():
    """A new curl_cffi that parses another way must not undo the setting."""
    import inspect

    from curl_cffi.requests import models

    assert callable(models.loads)
    assert "loads(self.content" in inspect.getsource(models.Response.json)


def test_the_response_parser_is_used(monkeypatch):
    from curl_cffi.requests import models

    seen = []
    monkeypatch.setattr(models, "loads", lambda raw, **kw: seen.append(raw) or {})
    r = models.Response()
    r.content = b"{}"
    r.json()
    assert seen == [b"{}"]


def test_the_settings_are_applied_first():
    import inspect

    from engine import __main__ as entry

    src = inspect.getsource(entry.main)
    assert src.index("apply_library_settings()") < src.index("_selftest_full_debate()")


def test_our_code_does_not_use_orjson():
    found = []
    for folder in (ENGINE, REPO / "tradingagents", REPO / "cli"):
        for path in folder.rglob("*.py"):
            parts = path.relative_to(REPO).parts
            if any(p.startswith(".venv") for p in parts) or "tests" in parts:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or "", *(a.name for a in node.names)]
                if any(n.split(".")[0] == "orjson" or n == "ORJSONResponse" for n in names):
                    found.append(str(path.relative_to(REPO)))
    assert found == []
