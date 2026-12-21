"""Fail a PR into main unless its plugin version is higher than main's and CHANGELOG.md has its section.

Usage: python tools/check_version.py <base-plugin.json>   (main's .claude-plugin/plugin.json, from CI)
"""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.versions import SEMVER, as_tuple, has_section, plugin_version  # noqa: E402


def main(argv: list[str], root: Path = ROOT) -> int:
    if len(argv) != 1:
        print('usage: python tools/check_version.py <base-plugin.json>')
        return 2
    new = plugin_version(root / '.claude-plugin' / 'plugin.json')
    old = plugin_version(Path(argv[0]))
    problems = []
    if not (SEMVER.fullmatch(new) and SEMVER.fullmatch(old)):
        problems.append((f'the plugin version is {new} here and {old} on main; both must be X.Y.Z.',
                         'the version tells users and the installer what is new.',
                         'set "version" in .claude-plugin/plugin.json to X.Y.Z.'))
    elif as_tuple(new) <= as_tuple(old):
        problems.append((f'the plugin version is {new}, which is not higher than {old} on main.',
                         'users keep the old copy of the plugin until the version goes up.',
                         'run python tools/bump_version.py patch for fixes only, or feature for anything new.'))
    if not has_section(root / 'CHANGELOG.md', new):
        problems.append((f'CHANGELOG.md has no "## {new}" section.',
                         'each release says what changed.',
                         f'add a "## {new}" section above the newest one, with a line for each change.'))
    for what, why, fix in problems:
        print(f'WHAT: {what}\nWHY:  {why}\nFIX:  {fix}\n')
    if problems:
        return 1
    print(f'Version {new} is higher than {old} and has a CHANGELOG section.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
