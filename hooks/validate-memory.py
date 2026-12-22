#!/usr/bin/env python3
"""PostToolUse hook on memory writes: repair malformed or concatenated JSONL records.

A missing trailing newline is valid server output, not damage. A clean file is never
rewritten. Repair takes the memory server's own lock file (<memory file>.lock, created
exclusively) and gives up if someone else holds it. Never blocks the agent.
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from installer.paths import legion_home  # noqa: E402

F = os.environ.get("MEMORY_FILE_PATH") or str(legion_home(os.environ) / "memory.jsonl")
LOCK = F + ".lock"


def read_and_classify():
    """(recovered records, corrupt line count, non-empty line count)."""
    with open(F, encoding="utf-8") as fh:
        lines = [s.strip() for s in fh.read().split("\n") if s.strip()]
    decoder = json.JSONDecoder()
    recovered, bad = [], 0
    for line in lines:
        try:
            recovered.append(json.loads(line))
            continue
        except ValueError:
            bad += 1
        index = line.find("{")
        while index >= 0:
            try:
                record, end = decoder.raw_decode(line, index)
            except ValueError:
                break
            recovered.append(record)
            index = line.find("{", end)
    return recovered, bad, len(lines)


def take_lock():
    for _ in range(50):  # about 5s
        if not os.path.exists(LOCK + ".break"):
            try:
                with open(LOCK, "x", encoding="utf-8") as fh:
                    json.dump({"pid": os.getpid(), "hostname": socket.gethostname()}, fh)
                return True
            except (FileExistsError, PermissionError):
                pass
        time.sleep(0.1)
    return False  # shortcut: a stale lock is left for the memory server to break


def repair():
    if not os.path.exists(F) or not read_and_classify()[1] or not take_lock():
        return
    try:
        recovered, bad, non_empty = read_and_classify()
        if not bad:
            return
        seen, cleaned = set(), []
        for record in recovered:  # races tend to duplicate relations
            if isinstance(record, dict) and record.get("type") == "relation":
                key = (record.get("from"), record.get("to"), record.get("relationType"))
                if key in seen:
                    continue
                seen.add(key)
            cleaned.append(record)
        if len(cleaned) * 2 < non_empty:
            sys.stderr.write(f"[validate-memory] refusing repair: recovered {len(cleaned)} records from "
                             f"{non_empty} non-empty lines (below 50% safety threshold)\n")
            return
        shutil.copyfile(F, f"{F}.corrupt-bak-{time.strftime('%Y%m%d-%H%M%S')}")
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(F)), prefix=".mem_heal_", suffix=".jsonl")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            for record in cleaned:
                fh.write(json.dumps(record) + "\n")
        os.replace(tmp, F)
        sys.stderr.write(f"[validate-memory] repaired {bad} corrupt line(s); {len(cleaned)} records written\n")
    finally:
        os.remove(LOCK)


try:
    repair()
except Exception as exc:
    sys.stderr.write(f"[validate-memory] non-fatal: {exc}\n")
