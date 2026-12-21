"""Version helpers shared by bump_version.py and check_version.py."""
from __future__ import annotations
import json, re
from pathlib import Path

SEMVER = re.compile(r'\d+\.\d+\.\d+')


def plugin_version(path: Path) -> str:
    return json.loads(path.read_text(encoding='utf-8')).get('version', '')


def as_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split('.'))


def has_section(changelog: Path, version: str) -> bool:
    return any(line.rstrip() == f'## {version}' for line in changelog.read_text(encoding='utf-8').splitlines())
