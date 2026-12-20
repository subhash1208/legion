"""A moving "Working..." line with a tip, shown while the installer waits on a slow command."""
from __future__ import annotations
import shutil, threading, time
from typing import Callable

TIPS = [
    'Type `legion` in a terminal to see your settings.',
    '`legion update` gets the newest Legion.',
    'In Claude Code, `/legion:run` and what you want starts a full run.',
    '`/legion:setup-project` teaches Legion your project\'s style.',
    '`/legion:settings` changes your answers from inside Claude Code.',
    'Only you can loosen security, with `legion security` in your own terminal.',
    'Hit a usage limit? Say continue later and Legion picks up where it was.',
    '`legion run status` shows where a run is.',
    '`/legion:explain` explains the last question in plain words.',
    '`legion --version` shows which Legion you have.',
]
MARKS = '|/-\\'


class Busy:
    def __init__(self, stream, *, delay: float = 1.0, tick: float = 0.25, tip_every: float = 5.0,
                 clock=time.monotonic, width: int | None = None):
        self.stream = stream
        self.delay, self.tick, self.tip_every, self.clock = delay, tick, tip_every, clock
        self.width = shutil.get_terminal_size().columns if width is None else width
        self.done = threading.Event()
        self.thread: threading.Thread | None = None
        self.started = 0.0
        self.last_len = 0

    def __enter__(self) -> 'Busy':
        self.started = self.clock()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.done.set()
        self.thread.join(timeout=2)
        if self.last_len:
            self._write('\r' + ' ' * self.last_len + '\r')

    def _loop(self) -> None:
        if self.done.wait(self.delay):  # quick commands finish before anything is drawn
            return
        i = 0
        while not self.done.is_set():
            self._draw(i)
            i += 1
            self.done.wait(self.tick)

    def _draw(self, i: int) -> None:
        secs = int(self.clock() - self.started)
        tip = TIPS[int(secs // self.tip_every) % len(TIPS)]
        line = f'  {MARKS[i % 4]} Working... {secs}s   Tip: {tip}'[:self.width - 1]
        pad = ' ' * max(0, self.last_len - len(line))  # erase whatever the previous, longer line left behind
        self._write('\r' + line + pad)
        self.last_len = len(line) + len(pad)

    def _write(self, text: str) -> None:
        try:  # a broken progress line must never stop the install
            self.stream.write(text)
            self.stream.flush()
        except (OSError, ValueError):
            pass


def busy_factory(stream, interactive: bool) -> Callable[[], Busy] | None:
    return (lambda: Busy(stream)) if interactive else None
