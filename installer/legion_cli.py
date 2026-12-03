"""The legion command: shows and changes Legion's settings. Inside Claude it can tighten but never loosen security."""
import argparse, os, sys

from . import profile
from .paths import legion_home

NO_PROFILE = 'No Legion profile yet. Open Claude Code and run /legion:start to set one up.'
BAD_PROFILE = ('Your Legion profile could not be read. Run `legion profile set agent_name=... address=... plan=...` '
               'to rewrite it, or /legion:start in Claude Code.')
LABELS = {'agent_name': "Agent's name", 'address': 'I call you', 'plan': 'Claude plan', 'approvals': 'Approval stops',
          'lite': 'Lite mode', 'project': 'Project', 'onboarded': 'Set up on'}


def from_claude(env, stdin) -> bool:
    """True when Claude (not the person) runs this: Claude sets these variables, and its commands have no terminal."""
    if env.get('CLAUDE_CODE_CHILD_SESSION') or env.get('CLAUDECODE'):
        return True
    try:
        return not (stdin and stdin.isatty())
    except (AttributeError, ValueError, OSError):
        return True


def parse(argv):
    p = argparse.ArgumentParser(prog='legion', description="Show or change Legion's settings.")
    sub = p.add_subparsers(dest='cmd', required=True)
    prof = sub.add_parser('profile', help='show your answers, or change one with: profile set name=value')
    prof.add_argument('action', nargs='?', choices=['set'])
    prof.add_argument('pairs', nargs='*', metavar='name=value')
    return p.parse_args(argv)


def show(home) -> int:
    data = profile.read(home)
    if data is None:
        print(BAD_PROFILE if profile.path(home).exists() else NO_PROFILE)
        return 1
    for key, label in LABELS.items():
        if key in data:
            value = data[key]
            print(f'{label}: {"yes" if value is True else "no" if value is False else value}')
    return 0


def set_fields(home, pairs) -> int:
    if not pairs:
        print('Nothing to change. Example: legion profile set address=boss')
        return 2
    changes = {}
    for pair in pairs:
        name, sep, value = pair.partition('=')
        if not sep or name not in profile.FIELDS:
            print(f'I do not know "{pair}". You can set: {", ".join(profile.FIELDS)} (as name=value).')
            return 2
        try:
            changes[name] = profile.FIELDS[name](value)
        except ValueError as exc:
            print(f'{name} {exc}.')
            return 2
    profile.write(home, {**(profile.read(home) or {}), **changes})
    print('Saved.')
    return 0


def main(argv=None, *, env=None, stdin=None) -> int:
    env = os.environ if env is None else env
    stdin = sys.stdin if stdin is None else stdin
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    home = legion_home(env)
    if args.cmd == 'profile':
        return set_fields(home, args.pairs) if args.action == 'set' else show(home)
    return 2


if __name__ == '__main__':
    sys.exit(main())
