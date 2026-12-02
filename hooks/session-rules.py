#!/usr/bin/env python3
"""SessionStart hook: injects the Legion core rules, since a plugin cannot ship CLAUDE.md. Always exits 0."""
import sys
from pathlib import Path

from _hooklib import add_context

try:
    add_context("SessionStart", (Path(__file__).resolve().parents[1] / "rules" / "core.md").read_text(encoding="utf-8"))
except Exception as exc:  # a broken install must not stop the session from starting
    sys.stderr.write(f"[session-rules] could not load core rules: {exc}\n")
sys.exit(0)
