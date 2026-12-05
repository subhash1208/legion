"""`legion deploy`: records where this project is live, its budget and whether the user declined. Exit codes: 0 ok, 1 check failed, 2 bad input."""
import json, math, os, re, sys
from urllib.parse import urlsplit

from engine import deploy, state
from engine.cli_common import Quiet, utf8_console

BUDGET_MAX = deploy.BUDGET_MAX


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
        print(f'Budget: {info["budget_amount"]} {info["budget_currency"] or "USD"} a month.')
    return 0


def parse_budget(text):
    """The budget as a number, or None when it is not one. Underscores and huge values are refused."""
    if '_' in text:
        return None
    try:
        amount = float(text)
    except ValueError:
        return None
    return amount if math.isfinite(amount) and 0 <= amount <= BUDGET_MAX else None


def record(project, args) -> int:
    flags = (args.budget, args.currency, args.host, args.url, args.declined, args.ready_only, args.forget_url)
    if all(f in (None, False) for f in flags):
        return bad('record needs at least one flag, such as --url or --declined')
    if args.url is not None and args.forget_url:
        return bad('--url and --forget-url cannot be used together.')
    amount = None
    if args.budget is not None:
        amount = parse_budget(args.budget)
        if amount is None:
            return bad(f'The budget must be a number, 0 or more, up to {BUDGET_MAX:,}.')
    if args.currency is not None and not re.fullmatch(r'[A-Za-z]{3}', args.currency):
        return bad('The currency must be three letters, such as USD or EUR.')
    if args.url is not None and not (re.match(r'https?://', args.url) and urlsplit(args.url).netloc
                                     and not re.search(r'\s', args.url)):
        return bad('The URL must start with http:// or https://, name a site, and hold no spaces.')
    if args.host is not None and not re.fullmatch(r'[\w .-]{1,40}', args.host):
        return bad('The host name must be 1 to 40 letters, digits, spaces, dots or dashes.')

    data = deploy.load(project)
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
        data.update(declined_at=state.now(), declined_run=deploy.current_run_id(project))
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
    utf8_console()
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
