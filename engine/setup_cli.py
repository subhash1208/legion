"""`legion setup`: shows and records how this project was set up for Legion. Exit codes: 0 ok, 2 bad input."""
import argparse, json, os, sys

from engine import setup, state


class Quiet(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f'{self.prog}: {message}', file=sys.stderr)
        raise SystemExit(2)


def parser():
    p = Quiet(prog='legion setup', description='Set up this project for Legion.')
    sub = p.add_subparsers(dest='cmd', required=True, parser_class=Quiet)
    st = sub.add_parser('status', help='show whether this project is set up')
    st.add_argument('--json', action='store_true')
    sub.add_parser('decline', help='record that the user does not want the setup offered again')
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


def main(argv, *, env=None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a project name with an emoji must not crash a cp1252 console
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    env = os.environ if env is None else env
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    project = state.find_project(env)
    if args.cmd == 'status':
        return status(project, args.json)
    return decline(project)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
