#!/usr/bin/env python3
"""SessionStart hook: a short memory reminder, only when the installer set up the Legion memory server."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _hooklib import add_context, read_input  # noqa: E402
from installer import receipt  # noqa: E402
from installer.paths import legion_home  # noqa: E402

TEXT = """\
Memory: search it with short single keywords through mcp__memory__search_nodes or mcp__memory__open_nodes. \
NEVER dump the whole knowledge graph, and never call read_graph.
Only the legion-memory-updater agent writes to memory, in one batched stage, and only for durable facts that change a future decision."""


def memory_set_up() -> bool:
    """True when the installer recorded the memory server in installed.json."""
    rec = receipt.read(legion_home(os.environ))
    return bool(rec) and 'memory' in (rec.get('mcp') or [])


try:
    read_input()
    if memory_set_up():
        add_context("SessionStart", TEXT)
except Exception:
    pass
