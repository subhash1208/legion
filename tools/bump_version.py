"""Raise the plugin version and add its CHANGELOG section, to be filled in by hand.

  python tools/bump_version.py patch     fixes only: X.Y.Z -> X.Y.(Z+1)
  python tools/bump_version.py feature   anything new a user can use: X.(Y+1).0
"""
from __future__ import annotations
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.versions import SEMVER, has_section, plugin_version  # noqa: E402

USAGE = 'usage: python tools/bump_version.py patch|feature'


def bumped(version: str, kind: str) -> str:
    major, minor, patch = (int(part) for part in version.split('.'))
    return f'{major}.{minor}.{patch + 1}' if kind == 'patch' else f'{major}.{minor + 1}.0'


def main(argv: list[str], root: Path = ROOT) -> int:
    if len(argv) != 1 or argv[0] not in ('patch', 'feature'):
        print(USAGE)
        return 2
    plugin, changelog = root / '.claude-plugin' / 'plugin.json', root / 'CHANGELOG.md'
    old = plugin_version(plugin)
    if not SEMVER.fullmatch(old):
        print(f'The plugin version {old} is not X.Y.Z.')
        return 1
    new = bumped(old, argv[0])
    if has_section(changelog, new):
        print(f'CHANGELOG.md already has a section for {new}.')
        return 1
    # Edit the text, not the parsed JSON, so the file's formatting and line endings stay as they are.
    raw = plugin.read_bytes().decode('utf-8')
    raw = re.sub(r'("version"\s*:\s*")' + re.escape(old) + '"', rf'\g<1>{new}"', raw, count=1)
    plugin.write_bytes(raw.encode('utf-8'))
    text = changelog.read_bytes().decode('utf-8')
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines(keepends=True)
    at = next((i for i, line in enumerate(lines) if line.startswith('## ')), len(lines))
    gap = [nl] if at and lines[at - 1].strip() else []
    lines[at:at] = gap + [f'## {new}{nl}', nl, f'- {nl}', nl]
    changelog.write_bytes(''.join(lines).encode('utf-8'))
    print(f'Version {old} -> {new}. Fill in the CHANGELOG section.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
