"""The solis command: shows and changes Solis's settings. Inside Claude it can tighten but never loosen security."""
from __future__ import annotations
import argparse, json, os, subprocess, sys
from pathlib import Path

from . import cloud, machine, plugins, profile, projects, routing_apply, update_check
from .busy import busy_factory
from .claude_cli import ClaudeCli
from .paths import claude_home
from .runner import Runner
from . import security
from .paths import solis_home

class Parser(argparse.ArgumentParser):
    def error(self, message):  # a usage error gets a pointer to help, and still exits 2
        self.print_usage(sys.stderr)
        print(f'{self.prog}: {message}\nTry: {self.prog} --help', file=sys.stderr)
        raise SystemExit(2)


NO_PROFILE = 'No Solis profile yet. Open Claude Code and run /solis:start to set one up.'
BAD_PROFILE = ('Your Solis profile could not be read. Run `solis profile set agent_name=... address=... plan=...` '
               'to rewrite it, or /solis:start in Claude Code.')
LABELS = {'agent_name': "Agent's name", 'user_name': 'Your name', 'address': 'I call you', 'plan': 'Claude plan',
          'approvals': 'Approval stops', 'lite': 'Lite mode', 'watch': 'Watch browser checks', 'project': 'Project',
          'onboarded': 'Set up on'}


def from_claude(env, stdin) -> bool:
    """True when Claude (not the person) runs this: Claude sets these variables, and its commands have no terminal."""
    if security.from_claude_env(env): return True
    try:
        return not (stdin and stdin.isatty())
    except (AttributeError, ValueError, OSError):
        return True


def ask(question: str) -> str:
    """Ask on the terminal device itself, not stdin, so piped input cannot answer. No terminal gives ''."""
    # Two handles: one terminal device cannot be opened 'r+' on Linux and macOS (Python raises "not seekable").
    out_name, in_name = ('CONOUT$', 'CONIN$') if os.name == 'nt' else ('/dev/tty', '/dev/tty')
    try:
        with open(out_name, 'w', encoding='utf-8') as out, open(in_name, encoding='utf-8') as inp:
            out.write(question); out.flush()
            return inp.readline().strip()
    except OSError:
        return ''


def confirm(question: str) -> bool:
    """True only when the person types yes on the terminal."""
    return ask(question).lower() == 'yes'


def parse(argv):
    p = Parser(prog='solis', description="Show or change Solis's settings.")
    p.add_argument('--version', action='version', version=f'Solis {plugin_version(PLUGIN_ROOT) or "(unknown version)"}')
    sub = p.add_subparsers(dest='cmd', required=True, parser_class=Parser)
    prof = sub.add_parser('profile', help='show your answers, or change one with: profile set name=value')
    prof.add_argument('action', nargs='?', choices=['set'])
    prof.add_argument('pairs', nargs='*', metavar='name=value')
    mach = sub.add_parser('machine', help='check memory and disk, and suggest lite mode')
    mach.add_argument('--save', action='store_true', help='save the result and the lite-mode suggestion')
    sub.add_parser('projects', help='list the folders where Solis has been used and what it left there')
    sec = sub.add_parser('security', help='show the security mode, or change it (loosening only in your terminal)')
    sec.add_argument('mode', nargs='?', choices=list(security.RANK) + ['forget', 'rules'])
    sec.add_argument('--project', type=Path, default=None, help='only for this project folder (stricter only)')
    sec.add_argument('--all', action='store_true', help='with forget: clear the saved approvals of every project')
    sec.add_argument('rule', nargs='?', metavar='rule', help='with forget: clear only this rule (its number from solis security rules, or its text)')
    sub.add_parser('run', help='drive a lifecycle run: solis run --help')
    sub.add_parser('setup', help='set up this project for Solis: solis setup --help')
    sub.add_parser('deploy', help='record where this project is live: solis deploy --help')
    sub.add_parser('browser', help='check a local page in a browser here, or open it: solis browser --help')
    sub.add_parser('apply', help="set Solis's agents and main model for your plan")
    cld = sub.add_parser('cloud', help='print the setup script for Claude Code cloud environments')
    cld.add_argument('--security', choices=['automatic', 'manual', 'sandboxed'], default='automatic',
                     help='safety mode the script sets (default: automatic)')
    upd = sub.add_parser('update', help='update Solis: the plugin, then the installer (ask Claude, or run it in your own terminal)')
    upd.add_argument('--force', action='store_true', help='run the installer even when Solis is already up to date')
    uni = sub.add_parser('uninstall', help='remove what Solis installed (run it in your own terminal)')
    uni.add_argument('--all', action='store_true', help='remove every part without asking about each one')
    uni.add_argument('--dry-run', action='store_true', help='show what would be removed, change nothing')
    return p.parse_args(argv)


def show(home) -> int:
    data = profile.read(home)
    if data is None:
        if not profile.path(home).exists():
            print(NO_PROFILE)
            return 0  # not set up yet is a normal state, not an error
        print(BAD_PROFILE)
        return 1
    for key, label in LABELS.items():
        if key in data:
            value = data[key]
            print(f'{label}: {"yes" if value is True else "no" if value is False else value}')
    n = projects.count(home)
    if n > 0:
        print(f'Projects: {n} (solis projects lists them)')
    return 0


def set_fields(home, pairs) -> int:
    if not pairs:
        print('Nothing to change. Example: solis profile set address=boss')
        return 2
    try:
        changes = profile.parse_pairs(pairs)
    except ValueError as exc:
        print(exc)
        return 2
    profile.write(home, {**(profile.read(home) or {}), **changes})
    print('Saved.')
    return 0


def machine_check(home, env, save: bool) -> int:
    m = machine.check(Runner(), [Path.home(), Path.cwd()], security.detect_kind(env))
    lite, why = machine.suggest_lite(m)
    disk = {'hdd': 'a spinning hard disk', 'ssd': 'a solid-state disk', 'unknown': 'a disk I could not identify'}[m['disk']]
    memory = f"{m['ram_gb']:g} GB of memory" if m['ram_gb'] else 'memory I could not measure'
    print(f"This computer has {memory}, {m['cpus']} processor cores and {disk}.")
    print(why)
    if lite:
        print('Lite mode means at most 2 agents at a time, and an offer to run heavy work in Claude cloud sessions.')
    if save:
        profile.write(home, {**(profile.read(home) or {}), 'machine': m, 'lite': lite})
        print('Saved. Change it any time: solis profile set lite=yes (or no).')
    return 0


PLUGIN_ROOT = Path(__file__).resolve().parents[1]


def apply(home, env) -> int:
    plan = (profile.read(home) or {}).get('plan') or None  # before onboarding: None, Pro agents and the main model untouched
    if plan and plan not in ('pro', 'max'):
        print(f'The plan in your Solis profile ("{plan}") is not pro or max. Fix it with `solis profile set plan=pro`.')
        return 1
    lines = routing_apply.apply(PLUGIN_ROOT, claude_home(env), home, plan)
    print(chr(10).join(lines) if lines else 'Already in place, nothing changed.')
    return 0


def cloud_cmd(home, security: str) -> int:
    data = profile.read(home)
    if data is None:
        if profile.path(home).exists():
            print(BAD_PROFILE)
            return 1
        data = {}  # no profile yet: the script still works, and cloud sessions ask the questions
    print('\n'.join(cloud.lines(data, security)))
    return 0


def plugin_version(root) -> str | None:
    """The version in the plugin's plugin.json, or None when it cannot be read."""
    try:
        return json.loads((Path(root) / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def installed_version(home: Path) -> str | None:
    """The version of the copy the installer put in <home>/app, or None when there is none."""
    try:
        return (home / 'app' / 'VERSION').read_text(encoding='utf-8').strip()
    except (OSError, ValueError):
        return None


def claude_update_blocker(home: Path, runner: Runner) -> str | None:
    """Why Claude may not run the update, or None; anything that cannot be read blocks."""
    if installed_version(home) is None:
        return 'the full Solis setup was not found on this computer'
    if security.read_record(home) is None:
        return 'no security mode is recorded on this computer'
    want = plugins.DATA['legion_marketplace_source']
    have = ClaudeCli(runner).marketplace_sources().get('legion', '')
    if not plugins.same_source(have, want) or update_check.split_ref(have)[1] != update_check.split_ref(want)[1]:
        return "Claude Code's legion marketplace could not be confirmed as Solis's released version"
    return None


def update(env, stdin, runner: Runner | None = None, call=subprocess.call, force: bool = False) -> int:
    """Update the plugin, then run the installer from the updated copy; inside Claude it runs without questions."""
    inside = security.from_claude_env(env)  # the guard has asked the owner before Claude gets here
    if not inside and from_claude(env, stdin):
        print('Run solis update in your own terminal, not inside Claude: the installer asks you questions.')
        return 1
    runner = runner or Runner(busy=busy_factory(sys.stdout, not inside))
    if inside:
        why = claude_update_blocker(solis_home(env), runner)
        if why:
            print(f'Solis was not updated because {why}, so run solis update in your own terminal.')
            return 1
    print('Updating the Solis plugin...')
    cli = ClaudeCli(runner)
    markets = cli.marketplace_folders_or_none()  # None: the list call failed, so do not guess
    if markets is not None and 'legion' not in markets:
        installer = 'powershell -ExecutionPolicy Bypass -File install.ps1' if os.name == 'nt' else 'sh install.sh'
        print("Claude Code does not use Solis's marketplace: it is gone, or its saved address does not match. So there is nothing to update from.")
        print('To repair that, install Solis again from a fresh copy (your settings in ~/.solis are kept):')
        print('  git clone --depth 1 --branch main https://github.com/subhash1208/legion-solis')
        print('  cd legion-solis')
        print(f'  {installer}')
        return 1
    r = runner.run(['claude', 'plugin', 'marketplace', 'update', 'legion'], changes=True)
    if r.code != 0:
        return _cli_failed(r)
    return _update_from(env, runner, 'solis@legion', call, inside, force)


def _cli_failed(r) -> int:
    print(f'Could not update the Solis plugin: {(r.err or r.out).strip()}')
    return 1


def _update_from(env, runner: Runner, plugin_id: str, call, inside: bool, force: bool) -> int:
    """Update the plugin, then run the installer it ships."""
    cli = ClaudeCli(runner)
    r = runner.run(['claude', 'plugin', 'update', plugin_id], changes=True)
    if r.code != 0:
        return _cli_failed(r)
    root = cli.install_path(plugin_id)
    script = 'install.ps1' if os.name == 'nt' else 'install.sh'
    if root is None or not (Path(root) / script).exists():
        print('Could not find the updated Solis plugin. Run the installer from a fresh download instead (docs/install.md).')
        return 1
    new = plugin_version(root)
    if (not force and new and new == installed_version(solis_home(env))  # an older marketplace address is moved by the installer
            and not plugins.outdated(plugins.with_branch(env, cli.marketplace_sources().get('legion', '')), plugins.DATA['legion_marketplace_source'])):
        print(f'Solis is already up to date ({new}). To run the installer anyway: solis update --force')
        return 0
    cmd = ['powershell', '-ExecutionPolicy', 'Bypass', '-File'] if os.name == 'nt' else ['sh']
    print('Running the Solis installer from the updated plugin...', flush=True)
    # no stdin inside Claude: nothing asks, but the setup script may still install a newer Python or Node
    code = call([*cmd, str(Path(root) / script)], **({'stdin': subprocess.DEVNULL} if inside else {}))
    if code == 0:
        print('Chats that are already open keep the old version. Type /reload-plugins in them, or start a new chat (on your phone, start a new chat).')
    return code


def main(argv=None, *, env=None, stdin=None) -> int:
    env = os.environ if env is None else env
    stdin = sys.stdin if stdin is None else stdin
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ['run']:  # the run commands take their own arguments
        from engine import run_cli
        return run_cli.main(argv[1:], env=env)
    if argv[:1] == ['setup']:  # likewise: setup takes its own subcommands
        from engine import setup_cli
        return setup_cli.main(argv[1:], env=env)
    if argv[:1] == ['deploy']:  # likewise: deploy takes its own subcommands
        from engine import deploy_cli
        return deploy_cli.main(argv[1:], env=env)
    if argv[:1] == ['browser']:  # likewise: browser takes its own subcommands
        from engine import browser_cli
        return browser_cli.main(argv[1:], env=env)
    if argv == []:
        code = show(solis_home(env))
        print('Commands: solis profile, solis projects, solis security, solis machine, solis cloud, solis update, solis uninstall. All of them: solis --help')
        return code
    try:
        args = parse(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    home = solis_home(env)
    if args.cmd == 'profile':
        return set_fields(home, args.pairs) if args.action == 'set' else show(home)
    if args.cmd == 'security':
        if args.rule is not None and args.mode != 'forget':
            print('A rule goes only with forget: solis security forget <rule>')
            return 2
        if args.rule is not None and args.all:
            print('Use either a rule or --all, not both.')
            return 2
        if args.mode == 'forget':  # only tightens (drops remembered approvals), so Claude may run it too
            from engine import asks
            project = args.project or Path(env.get('CLAUDE_PROJECT_DIR') or os.getcwd())
            if args.rule is not None:
                lines = asks.forget_one(home, asks.project_key(project), args.rule)
                if not lines:
                    print(f'No saved rule matches {args.rule}. See them with: solis security rules')
                    return 1
                print('\n'.join(lines))
                return 0
            count = asks.forget(home, asks.project_key(project), all_=args.all)
            print(f'Forgot {count} remembered approvals for all projects.' if args.all
                  else f'Forgot {count} remembered approvals for this project.')
            return 0
        if args.mode == 'rules':  # only reads the saved rules, so Claude may run it too
            from engine import asks
            project = args.project or Path(env.get('CLAUDE_PROJECT_DIR') or os.getcwd())
            print(asks.describe_rules(home, str(project), asks.project_key(project)))
            return 0
        if not args.mode:
            print(security.describe(home))
            return 0
        code, message = security.change(home, claude_home(env), args.mode, from_claude=from_claude(env, stdin),
                                        kind=security.detect_kind(env), project=args.project and args.project.resolve(),
                                        confirm=lambda q: confirm(q))
        print(message)
        return code
    if args.cmd == 'apply':
        return apply(home, env)
    if args.cmd == 'cloud':  # prints only, so it works inside Claude and in a terminal alike
        return cloud_cmd(home, args.security)
    if args.cmd == 'machine':
        return machine_check(home, env, args.save)
    if args.cmd == 'projects':  # read-only, so Claude may run it too
        print('\n'.join(projects.report(home)))
        return 0
    if args.cmd == 'update':
        return update(env, stdin, force=args.force)
    if args.cmd == 'uninstall':
        from . import uninstall  # imports from this module, so it loads after this module is ready
        return uninstall.uninstall(env, stdin, all_=args.all, dry_run=args.dry_run, run=Runner(), ask=ask,
                                   confirm=confirm, call=subprocess.call)
    return 2


if __name__ == '__main__':
    sys.exit(main())
