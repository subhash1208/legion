from __future__ import annotations

from pathlib import Path
from typing import Mapping

OWN_FILES = ('app/VERSION', 'profile.json', 'security.json', 'installed.json', 'applied.json')


def claude_home(env: Mapping[str, str]) -> Path:
    return Path(env['CLAUDE_CONFIG_DIR']) if env.get('CLAUDE_CONFIG_DIR') else Path.home() / '.claude'


def is_own(folder: Path) -> bool:
    """True when the folder holds one of Solis's own files."""
    return any((folder / name).exists() for name in OWN_FILES)


def default_homes() -> tuple[Path, Path]:
    """The new folder (~/.solis) and the old one (~/.legion)."""
    return Path.home() / '.solis', Path.home() / '.legion'


def custom_home(env: Mapping[str, str]) -> str | None:
    return env.get('SOLIS_HOME') or env.get('LEGION_HOME') or None


def solis_home(env: Mapping[str, str]) -> Path:
    custom = custom_home(env)
    if custom:
        return Path(custom)
    new, old = default_homes()
    if is_own(new) or not is_own(old):
        return new
    return old


def env_value(env: Mapping[str, str], name: str) -> str | None:
    """SOLIS_<name>, else the old LEGION_<name>; an empty value counts as unset."""
    return env.get('SOLIS_' + name) or env.get('LEGION_' + name) or None
