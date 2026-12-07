"""Start a built trial app from its README `## Run` command, wait until it answers, and stop it.
Usage: python -m trials.serve <project_results>   (prints the URL, then stops the app when stdin gives a line or EOF)
The app's output goes to serve.log in the results folder. It is never a pipe: an unread pipe would hang the app."""
from __future__ import annotations
import contextlib, json, os, socket, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from trials import claude  # noqa: E402
from trials.common import readme_command  # noqa: E402

WAIT_UP_S = 60
LOG_TAIL = 20


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def start(folder: Path, port: int, log: Path | None = None) -> subprocess.Popen:
    """Runs the README Run command. Without a log the app's output is discarded."""
    command = readme_command(folder, 'Run')
    if command is None:
        raise ValueError('the README has no Run command')
    kwargs = {'start_new_session': True} if os.name != 'nt' else {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP}
    env = {**os.environ, 'PORT': str(port)}
    with open(log or os.devnull, 'w', encoding='utf-8') as out:  # the child keeps its own copy of the handle
        return subprocess.Popen(command, shell=True, cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, **kwargs)


def wait_up(port: int, timeout_s: int = 60, proc: subprocess.Popen | None = None) -> bool:
    """True once http://localhost:<port>/ answers below 400. An app that exits first is not coming up."""
    deadline = time.monotonic() + timeout_s
    while True:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f'http://localhost:{port}/', timeout=2) as response:
                if response.status < 400:
                    return True
        except urllib.error.HTTPError:
            pass  # a 4xx or 5xx: keep waiting until the timeout, the app may still be starting
        except OSError:
            pass  # refused or timed out: not up yet
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


def stop(proc: subprocess.Popen) -> None:
    claude._kill_tree(proc)  # on Windows the tree is taken from the cmd shell, so it must still be alive
    try:
        proc.wait(timeout=claude.WAIT_S)
    except subprocess.TimeoutExpired:
        pass
    if os.name != 'nt':  # only the shell is waited for; the app it started may still hold the port for a moment
        deadline = time.monotonic() + claude.WAIT_S
        with contextlib.suppress(OSError):  # raised once the group is gone
            while time.monotonic() < deadline:
                os.killpg(proc.pid, 0)
                time.sleep(0.05)


def main(argv: list[str]) -> int:
    results = Path(argv[1])
    try:
        folder = Path(json.loads((results / 'meta.json').read_text(encoding='utf-8'))['folder'])
    except (OSError, ValueError, KeyError, TypeError):
        print('This results folder has no usable meta.json.')
        return 2
    if readme_command(folder, 'Run') is None:
        print('This project has no Run command in its README.')
        return 2
    port = free_port()
    log = results / 'serve.log'
    proc = start(folder, port, log)
    try:
        if not wait_up(port, WAIT_UP_S, proc):
            tail = log.read_text(encoding='utf-8', errors='replace').splitlines()[-LOG_TAIL:]
            print('\n'.join(tail))
            return 1
        print(f'URL http://localhost:{port}/', flush=True)
        sys.stdin.readline()  # a line or EOF means the checks are done
    finally:
        stop(proc)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
