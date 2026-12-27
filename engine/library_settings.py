"""Process-wide settings for bundled libraries, applied once at engine start."""

from __future__ import annotations

import json
import os

# langsmith reads both prefixes and both names; the analysis never uploads traces.
TRACING_VARIABLES = (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
)


def turn_tracing_off() -> None:
    """Set, not removed: a .env file never replaces a variable that is set."""
    for name in TRACING_VARIABLES:
        os.environ[name] = "false"


def use_standard_json() -> None:
    """Market-data responses are parsed by the standard json module."""
    from curl_cffi.requests import models

    models.loads = json.loads


def apply() -> None:
    turn_tracing_off()
    use_standard_json()
