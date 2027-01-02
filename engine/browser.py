"""Finds Chrome, Edge or Chromium on this computer and starts it with a fresh profile; only the process it started is stopped."""
from __future__ import annotations
import contextlib, ctypes, json, os, shutil, signal, subprocess, sys, tempfile, time, urllib.request
from itertools import chain
from pathlib import Path

from engine import browser_watch, state
from engine.browser_paths import inside, named_inside, real_local

START_LIMIT = 15  # seconds for the browser to publish its DevTools port
WIN = {'chrome': r'Google\Chrome\Application\chrome.exe', 'edge': r'Microsoft\Edge\Application\msedge.exe',
       'chromium': r'Chromium\Application\chrome.exe'}
MAC = {'chrome': '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
       'edge': '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
       'chromium': '/Applications/Chromium.app/Contents/MacOS/Chromium'}
PATH_NAMES = {'chrome': ('google-chrome', 'google-chrome-stable', 'chrome'),
              'edge': ('microsoft-edge', 'microsoft-edge-stable', 'msedge'), 'chromium': ('chromium', 'chromium-browser')}
# Program names SOLIS_BROWSER may give as a full path (Windows names, and the macOS app binaries).
KNOWN = {'chrome', 'msedge', 'chromium', 'google-chrome', 'google-chrome-stable', 'chromium-browser', 'microsoft-edge',
         'microsoft-edge-stable', 'brave', 'google chrome', 'microsoft edge', 'brave browser'}
# Everything that is not local goes to a dead proxy, so WebSockets, prefetch and pages the check did not see are refused too.
# <-loopback> drops Chrome's own loopback bypass, so link-local addresses use the proxy; the three local names are listed again.
# WebRTC may send UDP only through the proxy; the --force- spelling did not stop it (checked: 65 packets out).
FLAGS = ['--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--no-first-run', '--no-default-browser-check',
         '--disable-extensions', '--disable-background-networking', '--disable-sync',
         '--proxy-server=http://127.0.0.1:9', '--proxy-bypass-list=<-loopback>;localhost;127.0.0.1;[::1]',
         '--webrtc-ip-handling-policy=disable_non_proxied_udp', '--dns-prefetch-disable',
         # a TURN or STUN name in a page would otherwise reach the system resolver, outside the proxy
         '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE ::1']
NO_ROOT = ('The browser stopped as it started. Chrome and Edge refuse to run as root without their sandbox, '
           'so a check cannot run in a root container.')
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a proxy must not carry the local DevTools calls


class BrowserError(Exception):
    """The browser could not be started; the text is plain enough to show."""


class BadSetting(Exception):
    """SOLIS_BROWSER is not a browser this check may start; the text is plain enough to show."""


def _fixed(name: str, env) -> list[str]:
    if os.name == 'nt':
        return [str(Path(env[k]) / WIN[name]) for k in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA') if env.get(k)]
    return [MAC[name]] if sys.platform == 'darwin' else []


def _root(env) -> Path:
    return state.find_project(env).resolve()


def _existing(text: str | None) -> str | None:
    """The real path of an absolute existing file; links are read, never followed into a share."""
    if not text or not os.path.isabs(text):
        return None
    real = real_local(text)
    return str(real) if real is not None and real.is_file() else None


def _program(text: str | None, root: Path) -> str | None:
    """A PATH or SOLIS_BROWSER program; refused when the link or its target is in the project or the current folder."""
    real = _existing(text)
    if real is None:
        return None
    cwd = Path.cwd()
    if named_inside(text, root) or named_inside(text, cwd) or inside(real, root) or inside(real, cwd):
        return None  # a planted program in the project or the current folder could run
    if _same_folder_up(real, root) or _same_folder_up(real, cwd):  # a short (8.3) name reaches the same folder
        return None
    return real if os.name == 'nt' else text  # Windows looks for Chrome's manifest beside a link, so a link there will not start


def _same_folder_up(real: str, folder: Path) -> bool:
    """True when a folder above the program is the same file as folder; short names and links to it compare equal. No network."""
    parent = os.path.dirname(real)
    while True:
        try:
            if os.path.samefile(parent, folder):
                return True
        except OSError:  # a folder that cannot be compared is not the same one
            pass
        up = os.path.dirname(parent)
        if up == parent:
            return False
        parent = up


def _known(text: str) -> bool:
    stem, ext = os.path.splitext(os.path.basename(text))
    return ext.lower() in ('', '.exe') and stem.lower() in KNOWN


def find(env) -> str | None:
    """The browser program to start, or None: fixed install paths of every browser before any PATH lookup.

    Raises BadSetting when SOLIS_BROWSER is neither a browser name nor a known program outside the project.
    """
    forced = (env.get('SOLIS_BROWSER') or '').strip()
    root = _root(env)
    if forced and forced.lower() not in WIN:
        program = _program(forced, root) if _known(forced) else None
        if program is None:
            raise BadSetting('SOLIS_BROWSER must be chrome, edge, chromium, or the full path of an existing browser program '
                             'outside the project folder.')
        return program
    names = [forced.lower()] if forced else ['chrome', 'edge', 'chromium']
    fixed = (_existing(p) for n in names for p in _fixed(n, env))
    on_path = (_program(shutil.which(e), root) for n in names for e in PATH_NAMES[n])
    return next((p for p in chain(fixed, on_path) if p), None)


def label(version: str) -> str:
    """A plain name such as 'Edge 157', from the browser's own version string."""
    name, _, full = version.partition('/')
    major = full.split('.')[0]
    pretty = 'Edge' if name.startswith('Edg') else 'Chromium' if name == 'Chromium' else 'Chrome'
    return f'{pretty} {major}' if major else pretty


@contextlib.contextmanager
def launch(exe: str, watch: bool):
    """Start the browser with a fresh profile; yields (DevTools socket URL, label). Always stops it and removes the profile."""
    try:
        profile = Path(tempfile.mkdtemp(prefix='solis-browser-'))
    except OSError as exc:
        raise BrowserError(f'The temporary folder for the browser could not be made ({exc.strerror or exc.__class__.__name__}).') from None
    args = [exe, *FLAGS, f'--user-data-dir={profile}', 'about:blank']
    if not watch:
        args.insert(1, '--headless=new')
    proc = watcher = None
    try:  # the profile is removed on every exit, including a failed start; the watcher does the same if this process is killed
        try:
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    **({} if os.name == 'nt' else {'start_new_session': True}))
            watcher = browser_watch.start(proc.pid, profile, _taskkill() if os.name == 'nt' else '')
        except OSError as exc:
            raise BrowserError(f'The browser could not be started ({exc.strerror or exc.__class__.__name__}).') from None
        info = _version_of(proc, profile)
        yield info['webSocketDebuggerUrl'], label(info.get('Browser', ''))
    finally:
        if proc is not None:
            _stop(proc)
        removed = _remove(profile)
        if watcher is not None:  # a folder still locked is left to the watcher, which retries; the browser is already stopped
            browser_watch.finish(watcher, 'done' if removed else 'clean')


def _version_of(proc: subprocess.Popen, profile: Path) -> dict:
    """The browser's version record once its DevTools port is up; BrowserError when it stops or is slow."""
    port_file = profile / 'DevToolsActivePort'
    end = time.monotonic() + START_LIMIT
    while time.monotonic() < end and proc.poll() is None:
        if port_file.exists():
            with contextlib.suppress(OSError, ValueError, IndexError):  # the file or the endpoint may not be ready yet
                port = int(port_file.read_text(encoding='utf-8').split()[0])
                with _OPENER.open(f'http://127.0.0.1:{port}/json/version', timeout=5) as reply:
                    info = json.load(reply)
                if info.get('webSocketDebuggerUrl'):
                    return info
        time.sleep(0.1)
    if proc.poll() is not None:
        raise BrowserError(NO_ROOT if hasattr(os, 'geteuid') and os.geteuid() == 0 else
                           'The browser stopped as it started, so the check could not run.')
    raise BrowserError(f'The browser did not start within {START_LIMIT} seconds.')


def _taskkill() -> str:
    """taskkill.exe in the Windows system folder, asked of the Windows API so PATH and the current folder are not used."""
    buf = ctypes.create_unicode_buffer(520)
    ctypes.windll.kernel32.GetSystemDirectoryW(buf, 520)  # type: ignore[attr-defined]
    return os.path.join(buf.value, 'taskkill.exe')


def _stop(proc: subprocess.Popen) -> None:
    """Kill the browser and its child processes: only the process we started, and on Linux and macOS only its own group."""
    if os.name == 'nt':
        if proc.poll() is None:  # a finished process's id may belong to another program now
            exe = _taskkill()
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                if os.path.isfile(exe):
                    subprocess.run([exe, '/T', '/F', '/PID', str(proc.pid)], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=20, check=False)
                else:
                    proc.kill()
    else:
        with contextlib.suppress(OSError):  # the group outlives the main process while its children run
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=10)


def _remove(profile: Path) -> bool:
    """Delete the profile; Windows keeps files locked for a moment after the browser exits, so retry for a few seconds. False if still locked."""
    end = time.monotonic() + 5
    while True:
        try:
            shutil.rmtree(profile)
            return True
        except OSError:
            if time.monotonic() > end:
                return False
            time.sleep(0.3)
