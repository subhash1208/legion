"""`legion setup`: shows and records how this project was set up for Legion. Exit codes: 0 ok, 2 bad input."""
import json, os, re, sys

from engine import setup, skill_install, state
from engine.cli_common import Quiet, utf8_console


def parser():
    p = Quiet(prog='legion setup', description='Set up this project for Legion.')
    sub = p.add_subparsers(dest='cmd', required=True, parser_class=Quiet)
    st = sub.add_parser('status', help='show whether this project is set up')
    st.add_argument('--json', action='store_true')
    sub.add_parser('decline', help='record that the user does not want the setup offered again')
    ins = sub.add_parser('install-skills', help='install the skills Legion drafted for this project')
    ins.add_argument('--answer', required=True, choices=['yes', 'no'])
    ins.add_argument('--said', default='', help="the user's own words, kept in the setup record")
    sub.add_parser('clear-drafts', help='remove the skill drafts left by an earlier run')
    return p


def status(project, as_json) -> int:
    data = setup.load(project)
    info = {'set_up': bool(data.get('set_up_at')), 'kind': data.get('kind'), 'answer': data.get('answer'),
            'offered': data.get('offered'), 'has_code': setup.has_code(project)}
    if as_json:
        print(json.dumps(info))
    elif info['set_up']:
        print(f'This project is set up for Legion ({info["kind"] or "kind unknown"}).')
    else:
        print('This project is not set up for Legion yet.')
    return 0


def decline(project) -> int:
    setup.save(project, {**setup.load(project), 'offered': 'declined'})
    print('Noted. Legion will not offer the setup again for this project.')
    return 0


def install_skills(project, answer, said='') -> int:
    try:
        results = skill_install.install(project, answer)
    except skill_install.InstallError as exc:
        print(exc, file=sys.stderr)
        return 1
    for r in results:
        path, outcome = r['path'], r['outcome']
        if outcome == 'written':
            print(f'Wrote {path}.')
        elif outcome == 'updated':
            print(f'Updated {path}.')
        elif outcome == 'kept':
            print(f'Your team changed {path}, so I left it and wrote SKILL.proposed.md beside it. What changed:')
            for change in r['changes']:
                print(f'  {change}')
        elif outcome == 'not recreated':
            print(f'{path} was deleted, so I did not write it again.')
        else:
            print(f'{path} is no longer generated. Delete it if you do not use it.')
    if any(r['outcome'] in ('written', 'updated', 'kept') for r in results):
        print('Review these files and commit them when you are ready.')
    said = re.sub('["`$]', '', said).strip()[:300]  # cleaned like `legion run approve --said`
    record = {k: v for k, v in setup.load(project).items() if k != 'install_said'}  # an old yes is not this answer's
    if said and answer == 'yes':
        record['install_said'] = said
        print(f'You said: {said}')
    setup.save(project, record)
    return 0


def clear_drafts(project) -> int:
    try:
        removed = skill_install.clear_drafts(project)
    except skill_install.InstallError as exc:
        print(exc, file=sys.stderr)
        return 1
    print('Cleared the old skill drafts.' if removed else 'There were no old skill drafts.')
    return 0


def main(argv, *, env=None) -> int:
    utf8_console()
    env = os.environ if env is None else env
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    project = state.find_project(env)
    if args.cmd == 'status':
        return status(project, args.json)
    if args.cmd == 'install-skills':
        return install_skills(project, args.answer, args.said)
    if args.cmd == 'clear-drafts':
        return clear_drafts(project)
    return decline(project)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
