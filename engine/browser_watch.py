"""Watcher for `solis browser`: a separate child that stops the browser and deletes its profile if the check is killed."""
from __future__ import annotations
import contextlib, os, subprocess, sys
from pathlib import Path

# Runs as `python -I -B -c CODE pid profile taskkill`. Reads stdin to its end: "done" exits; "clean" means the check
# already stopped the browser and only the folder is left (no pid is touched, and it retries longer); anything else is a kill.
CODE = r'''
import os, shutil, subprocess, sys, tempfile, time
pid, profile, taskkill = sys.argv[1], sys.argv[2], sys.argv[3]
word = sys.stdin.read().strip()
if word == "done":
    sys.exit(0)
if word != "clean":
    if os.name == "nt":
        subprocess.run([taskkill, "/T", "/F", "/PID", pid], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=20)
    else:
        import signal
        try:
            os.killpg(int(pid), signal.SIGKILL)  # only the group the browser was started in
        except OSError:
            pass
path = os.path.realpath(profile)
if os.path.basename(path).startswith("solis-browser-") and os.path.dirname(path) == os.path.realpath(tempfile.gettempdir()):
    end = time.monotonic() + 30
    while True:
        try:
            shutil.rmtree(path)
            break
        except OSError:
            if time.monotonic() > end:
                break
            time.sleep(0.3)
'''
DETACHED = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)  # Windows only


def start(pid: int, profile: Path, taskkill: str) -> subprocess.Popen:
    """A watcher for the browser with this pid; it outlives this process, so it is not killed with it."""
    where = {'creationflags': DETACHED} if os.name == 'nt' else {'start_new_session': True}
    return subprocess.Popen([sys.executable, '-I', '-B', '-c', CODE, str(pid), str(profile), taskkill], stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **where)


def finish(watcher: subprocess.Popen, word: str = 'done') -> None:
    """Tell the watcher how the check ended ('done', or 'clean' when only the folder is left), and wait briefly for it."""
    with contextlib.suppress(OSError, ValueError):  # the watcher may already be gone
        watcher.stdin.write(word.encode() + b'\n')
        watcher.stdin.close()
    with contextlib.suppress(subprocess.TimeoutExpired):
        watcher.wait(timeout=5)
