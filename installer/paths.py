from pathlib import Path
from typing import Mapping


def claude_home(env: Mapping[str, str]) -> Path:
    return Path(env['CLAUDE_CONFIG_DIR']) if env.get('CLAUDE_CONFIG_DIR') else Path.home() / '.claude'


def legion_home(env: Mapping[str, str]) -> Path:
    return Path(env['LEGION_HOME']) if env.get('LEGION_HOME') else Path.home() / '.legion'
