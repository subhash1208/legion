"""`solis browser`: checks a local page in a browser on this computer, or opens it in your own browser. Exit codes: 0 ok, 1 a check failed or the page did not open, 2 bad input, 3 no browser."""
from __future__ import annotations
import argparse, os, sys, tempfile, webbrowser
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import url2pathname

from engine import browser_check, browser_steps, state
from engine.browser_events import LOCAL_HOSTS
from engine.browser_paths import inside, is_network, real_local
from engine.cli_common import Quiet, utf8_console
from installer import profile
from installer.paths import solis_home

STEPS_HELP = '''steps (--steps FILE: a JSON list, one object per step, exactly one action in each):
  {"fill": "#name", "value": "Ana"}      type into a text, number or date field (dates as 2026-12-31)
  {"choose": "#payer", "value": "Ana"}   pick a drop-down option by its text or value
  {"click": "text=Save"}                 click a button, link or box; text= matches its visible text
  {"see": "Total: 12.00"}                the text is on the page; case and parts of the text match
  {"not_see": "Error"}                   the text is not on the page
  {"value": "#qty", "is": "3"}           a field holds this value (checkboxes: checked or unchecked)
  {"press": "Enter"}                     a key: Tab, Enter, Escape, Space or an arrow key
  {"size": [360, 740]}                   the window size in pixels
  {"reload": true}                       reload the page
  {"new_tab": true}, {"tab": 2}          open the page in a new tab; switch to a tab by number
  {"dialog": "dismiss"}                  answer the next alert or confirm (accept or dismiss)
  {"storage": "key", "value": "text"}    set a localStorage key
  {"shot": "after-save"}                 a screenshot into --shots
Write the full text of a see step, such as "Total: 12.00"; a step that does not fit one of these forms is refused.'''


def parser():
    p = Quiet(prog='solis browser', description='Check a local page in a browser on this computer, or open it.')
    sub = p.add_subparsers(dest='cmd', required=True, parser_class=Quiet)
    chk = sub.add_parser('check', formatter_class=argparse.RawDescriptionHelpFormatter, epilog=STEPS_HELP,
                         help='check a local page: content, errors, cut-off buttons, or a steps file. A request to '
                              'another site is listed as blocked; the check fails only when it causes an error on the page. '
                              'The page may call services on localhost.')
    chk.add_argument('page', help='a .html file in the project, or http://localhost/... (no other sites)')
    chk.add_argument('--steps', metavar='FILE', help='a JSON list of steps, inside the project')
    chk.add_argument('--shots', metavar='DIR', help='save screenshots from shot steps here (inside the project or temp folder)')
    mode = chk.add_mutually_exclusive_group()
    mode.add_argument('--watch', action='store_true', help='show a browser window you can watch')
    mode.add_argument('--hidden', action='store_true', help='run with no window (the default)')
    opn = sub.add_parser('open', help='open a local page in your own browser')
    opn.add_argument('page')
    return p


HTML = ('.html', '.htm')
SHOTS_MSG = '--shots must be a folder inside the project or the temp folder'


def local_url(text: str) -> str | None:
    """The address rebuilt from its checked parts, or None: http to this computer only, no user part, spaces, backslashes or controls."""
    if any(c <= ' ' or c == '\x7f' or c == '\\' for c in text):  # browsers read a backslash as a slash: the host would differ
        return None
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:  # a broken address, such as an unclosed bracket or a bad port
        return None
    host = parts.hostname or ''
    if parts.scheme != 'http' or host not in LOCAL_HOSTS or '@' in parts.netloc or port == 0:
        return None
    netloc = (f'[{host}]' if ':' in host else host) + (f':{port}' if port else '')
    return urlunsplit(('http', netloc, parts.path or '/', parts.query, parts.fragment))


def page_target(text: str, root: Path) -> tuple[str | None, str]:
    """The URL to check, or (None, why) when the page is not a local one."""
    if '://' in text or text.startswith('//'):
        url = local_url(text)
        if url is not None:
            return url, ''
        if any(c in text for c in ' \\'):
            return None, 'a page address cannot have spaces or backslashes'
        return None, 'only http://localhost, http://127.0.0.1 or http://[::1] pages can be checked'
    if is_network(text):  # refused before any path call: resolving it would open a network share
        return None, 'a network path cannot be checked; only .html files inside the project folder can be checked'
    real = real_local(text if os.path.isabs(text) else os.path.join(root, text))
    if real is None or not real.is_file():
        return None, f'there is no file {text} in the project folder, or a link in it leads to a network path'
    if os.path.splitext(text)[1].lower() not in HTML or real.suffix.lower() not in HTML or not inside(real, root):
        return None, 'only .html or .htm files inside the project folder can be checked'
    return real.as_uri(), ''


def shot_dir(text: str, root: Path) -> Path:
    """The --shots folder, created; ValueError unless it is inside the project or the temp folder."""
    if is_network(text):  # checked as written: joining a \\server path to the project would hide it from the check
        raise ValueError(SHOTS_MSG)
    temp = tempfile.gettempdir()
    real = real_local(text if os.path.isabs(text) else os.path.join(root, text))
    if real is None or not any(inside(real, base) for base in (root, Path(temp), Path(os.path.realpath(temp)))):
        raise ValueError(SHOTS_MSG)  # TEMP may be a short 8.3 name: both spellings of the folder count
    try:
        real.mkdir(parents=True, exist_ok=True)
    except OSError:  # a file of that name is in the way
        raise ValueError(SHOTS_MSG) from None
    return real


def no_screen(env) -> bool:
    """True where no window can be shown: a cloud session, or Linux with no display."""
    if env.get('CLAUDE_CODE_REMOTE') == 'true':
        return True
    return sys.platform.startswith('linux') and not (env.get('DISPLAY') or env.get('WAYLAND_DISPLAY'))


def resolve_watch(args, env) -> tuple[bool, str]:
    """Whether to show a window (the flag, else the saved watch setting), and a note when there is no screen for one."""
    saved = (profile.read(solis_home(env)) or {}).get('watch') is True
    want = args.watch or (not args.hidden and saved)
    if want and no_screen(env):
        return False, 'there is no screen here, so this check runs hidden.'
    return want, ''


def check(args, root: Path, env) -> int:
    url, why = page_target(args.page, root)
    if url is None:
        print(why)
        return 2
    try:
        steps = browser_steps.load(args.steps, root) if args.steps else None
        shots = shot_dir(args.shots, root) if args.shots else None
    except ValueError as exc:
        print(exc)
        return 2
    watch, note = resolve_watch(args, env)
    return browser_check.run(url, steps, shots, watch, note, root, env)


def open_page(text: str, root: Path, env) -> int:
    url, why = page_target(text, root)
    if url is None:
        print(why)
        return 2
    if no_screen(env):
        print(f'There is no screen here, so I cannot open it. The page is at: {url}')
        return 1
    if url.startswith('file:') and os.name == 'nt':
        try:
            os.startfile(url2pathname(urlsplit(url).path))  # type: ignore[attr-defined]  # the resolved file that was checked
        except OSError as exc:
            print(f'Could not open the page ({exc.strerror or "the system refused"}). It is at: {url}')
            return 1
    elif not webbrowser.open(url):
        print(f'Could not open a browser. The page is at: {url}')
        return 1
    print(f'Opened {text} in your browser.')
    return 0


def main(argv, env=None) -> int:
    utf8_console()
    env = os.environ if env is None else env
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    root = state.find_project(env).resolve()
    if args.cmd == 'open':
        return open_page(args.page, root, env)
    return check(args, root, env)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
