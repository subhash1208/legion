"""`legion deploy`: records where this project is live, its budget and whether the user declined. Exit codes: 0 ok, 1 check failed, 2 bad input."""
import argparse, json, math, os, re, sys

from engine import deploy, state


class Quiet(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f'{self.prog}: {message}', file=sys.stderr)
        raise SystemExit(2)


def parser():
    p = Quiet(prog='legion deploy', description='Record where this project is live.')
    sub = p.add_subparsers(dest='cmd', required=True, parser_class=Quiet)
    st = sub.add_parser('status', help='show whether this project is live')
    st.add_argument('--json', action='store_true')
    rec = sub.add_parser('record', help='record a deploy, budget, host or decline')
    rec.add_argument('--budget')
    rec.add_argument('--currency')
    rec.add_argument('--host')
    rec.add_argument('--url')
    rec.add_argument('--declined', action='store_true')
    rec.add_argument('--ready-only', action='store_true')
    rec.add_argument('--forget-url', action='store_true')
    chk = sub.add_parser('check', help='smoke-check a live URL (GET, redirects followed)')
    chk.add_argument('url')
    return p


def bad(message) -> int:
    print(f'legion deploy: {message}', file=sys.stderr)
    return 2


def status(project, as_json) -> int:
    info = deploy.status(project)
    if as_json:
        print(json.dumps(info))
        return 0
    if info['live']:
        print(f'Live at {info["url"]} on {info["host"]}.' if info['host'] else f'Live at {info["url"]}.')
    else:
        print('Not deployed yet.')
    if info['budget_amount'] is not None:
        print(f'Budget: {info["budget_amount"]} {info["budget_currency"]} a month.')
    return 0


def record(project, args) -> int:
    flags = (args.budget, args.currency, args.host, args.url, args.declined, args.ready_only, args.forget_url)
    if all(f in (None, False) for f in flags):
        return bad('record needs at least one flag, such as --url or --declined')
    data = deploy.load(project)
    if args.budget is not None:
        try:
            amount = float(args.budget)
        except ValueError:
            return bad('The budget must be a number, 0 or more.')
        if not math.isfinite(amount) or amount < 0:
            return bad('The budget must be a number, 0 or more.')
    if args.currency is not None and not re.fullmatch(r'[A-Za-z]{3}', args.currency):
        return bad('The currency must be three letters, such as USD or EUR.')
    if args.url is not None and not re.match(r'https?://', args.url):
        return bad('The URL must start with http:// or https://.')

    if args.budget is not None or args.host is not None or args.url is not None:
        data.pop('declined_at', None)
        data.pop('declined_run', None)
    if args.budget is not None:
        data['budget_amount'] = deploy.parse_amount(amount)
        data['budget_currency'] = args.currency.upper() if args.currency else data.get('budget_currency', 'USD')
    elif args.currency is not None:
        data['budget_currency'] = args.currency.upper()
    if args.host is not None:
        data.update(host=args.host, ready_only=False)
    if args.forget_url:
        data.pop('url', None)
        data.pop('deployed_at', None)
    if args.url is not None:
        data.update(url=args.url, deployed_at=state.now(), ready_only=False)
    if args.declined:
        run = state.load(project)
        data.update(declined_at=state.now(), declined_run=run['run_id'] if run else '')
    if args.ready_only:
        data['ready_only'] = True
    deploy.save(project, data)
    print('Recorded.')
    return 0


def check(url) -> int:
    code, reason = deploy.check_url(url)
    if code is not None and 200 <= code < 400:
        print(f'Smoke check: {code}')
        return 0
    print(f'Smoke check: failed ({code if code is not None else reason})')
    return 1


def main(argv, env=None) -> int:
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
    if args.cmd == 'check':
        return check(args.url)
    return record(project, args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
