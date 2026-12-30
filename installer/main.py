"""Entry point: parse flags, run each step, print plain words, return the exit code."""
from __future__ import annotations
import argparse, json, os, sys
from pathlib import Path

from .runner import DryRunner, Runner
from .steps import Context, Options, Outcome, Status, Step
from .ui import Ui

from . import busy, command, floor, mcp, move_home, plugins, prereqs, profile, receipt, security
from .paths import solis_home

STEPS: list[Step] = [prereqs.STEP, plugins.STEP, mcp.STEP, floor.STEP, security.STEP, command.STEP]
CLOSING = 'Next: open a new terminal window, type claude and press Enter. Sign in if it asks, then say hi.'
STILL_OLD = 'Your old Legion install is still in place and still works. Run the installer again when this is fixed.'


def default_source() -> str | None:
    try:
        data = json.loads((Path(__file__).parent / 'data' / 'plugins.json').read_text(encoding='utf-8'))
        return data.get('legion_marketplace_source')
    except (OSError, ValueError, AttributeError):
        return None  # plugins.json is added with the plugins step; the real source is a single constant there


def parse(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog='solis-installer', description='Set up Solis for Claude Code.')
    p.add_argument('--yes', action='store_true', help='answer yes to the setup questions; extras and automatic updates stay off unless asked for')
    p.add_argument('--dry-run', action='store_true', help='show what would happen, change nothing')
    p.add_argument('--with', dest='with_optional', default='', help='extra plugins, e.g. superpowers,pstack')
    p.add_argument('--marketplace-source', default=None, help="override Solis's marketplace source")
    p.add_argument('--security', choices=['automatic', 'manual', 'sandboxed'], default=None)
    p.add_argument('--cloud', action='store_true', help='Claude Code on the web: no questions, no installs, manual security unless --security is given')
    p.add_argument('--auto-update', action='store_true', help="turn on Claude Code's automatic updates for Solis")
    p.add_argument('--profile', action='append', default=[], metavar='NAME=VALUE',
                   help='save a setup answer, e.g. --profile address=NAME (repeat for more)')
    # Sent by install.ps1 and install.sh: what they installed, so uninstall can remove exactly that.
    p.add_argument('--installed', action='append', default=[], help=argparse.SUPPRESS)
    p.add_argument('--path-added', action='append', default=[], help=argparse.SUPPRESS)
    p.add_argument('--profile-added', default=None, help=argparse.SUPPRESS)
    return p.parse_args(argv)


def tools_record(opts: Options) -> dict:
    """The tools part of installed.json, built from the setup scripts' flags."""
    tools: dict = {}
    for item in opts.installed:
        name, _, how = item.partition('=')
        tools[name] = True if name == 'mise_tools' else how
    if opts.path_added: tools['user_path'] = list(opts.path_added)
    if opts.profile_added: tools['profile'] = opts.profile_added
    return tools


def line(o: Outcome, check_only: bool = False) -> str:
    already = 'Checked.' if check_only else 'Already done, nothing changed.'
    head = {Status.DONE: 'Done.', Status.ALREADY: already,
            Status.SKIPPED: 'Skipped:', Status.FAILED: 'Problem:'}[o.status]
    return f'{head} {o.message}'.rstrip()


def main(argv: list[str] | None = None, *, runner: Runner | None = None, ui: Ui | None = None, env=None) -> int:
    args = parse(argv)
    env = os.environ if env is None else env
    if args.cloud:  # the cloud computer has everything but Solis: never ask, and take the safest security mode
        args.yes, args.security = True, args.security or 'manual'
    opts = Options(args.yes, args.dry_run, tuple(x for x in args.with_optional.split(',') if x),
                   args.marketplace_source or default_source(), args.security, args.cloud, args.auto_update,
                   tuple(args.installed), tuple(args.path_added), args.profile_added)
    # Claude cannot answer, and on Windows the null device still reports a terminal
    ui = ui or Ui(args.yes, sys.stdin.isatty() and not args.cloud and not security.from_claude_env(env))
    runner = runner or Runner(busy=busy.busy_factory(sys.stdout, sys.stdout.isatty() and sys.stdin.isatty() and not args.cloud))
    try:  # checked before any step, so the plan answer can decide the agents' models
        answers = profile.parse_pairs(args.profile)
    except ValueError as exc:
        ui.say(f'Problem: {exc}')
        return 1
    home, path = solis_home(env), profile.path(solis_home(env))
    if answers and profile.read(home) is None and path.exists():  # merging would overwrite it
        ui.say(f'Problem: your Solis profile could not be read, so I did not change it. Fix or delete {path}, then run the installer again.')
        return 1
    if opts.dry_run:
        runner = DryRunner()
        ui.say('Nothing will be changed. This shows what would happen.')
    else:
        try:
            if answers:
                profile.write(home, {**(profile.read(home) or {}), **answers})
                ui.say(f'Saved your setup answers: {", ".join(answers)}.')
        except OSError as exc:
            ui.say(f'Problem: could not save your setup answers ({exc}).')
            return 1
        receipt.note(solis_home(env), tools=tools_record(opts))
    ctx = Context(ui, runner, env, opts)
    failed = False
    for n, step in enumerate(STEPS, 1):
        ui.step(n, len(STEPS), step.title, step.why)
        try:
            outcome = step.run(ctx)
        except Exception as e:  # a step must never end the install with a traceback
            outcome = Outcome(Status.FAILED, f'something unexpected went wrong ({e}). Run the installer again.')
        ui.say(line(outcome, step.key == 'prereqs'))
        if outcome.status is Status.FAILED:
            failed = failed or step.mandatory
            if step.key == 'prereqs': break  # nothing later can work without them
            if step.key == 'plugins' and move_home.pending(env):  # the new folder must not be in use before its plugin is
                ui.say(STILL_OLD)
                return 1
        if step.key == 'plugins':  # the old folder moves only once the new plugin is in
            moved = move_home.move(env, args.dry_run)
            if moved: ui.say(moved)
    if failed: return 1
    if not (args.dry_run or args.cloud): ui.say(f'\n{CLOSING}')
    return 0
