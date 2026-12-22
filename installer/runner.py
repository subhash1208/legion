"""The one place that starts other programs: no shell, never raises."""
from __future__ import annotations
import contextlib, shutil, subprocess
from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str


class Runner:
    busy = None  # optional factory of a context shown while a command runs

    def __init__(self, busy=None):
        self.busy = busy

    def run(self, argv: list[str], *, changes: bool = False, timeout: int = 600,
            env: Mapping[str, str] | None = None) -> Result:
        # env (optional) lets a check run with a clean environment; PATH inside it is used to find the program
        exe = shutil.which(argv[0], path=env.get('PATH')) if env else shutil.which(argv[0])
        if not exe: return Result(127, '', f'{argv[0]} not found')
        try:
            with (self.busy() if self.busy else contextlib.nullcontext()):
                p = subprocess.run([exe, *argv[1:]], capture_output=True, text=True, encoding='utf-8', errors='replace',
                                   timeout=timeout, env=dict(env) if env else None)
        except subprocess.TimeoutExpired:
            return Result(124, '', f'{argv[0]} timed out after {timeout}s')
        except OSError as e:
            return Result(126, '', f'{argv[0]} could not start: {e}')
        return Result(p.returncode, p.stdout, p.stderr)


class DryRunner(Runner):
    """Records mutating calls instead of running them; read-only calls run for real."""

    def __init__(self):
        self.planned: list[list[str]] = []

    def run(self, argv, *, changes=False, timeout=600, env=None):
        if changes:
            self.planned.append(list(argv))
            return Result(0, '', '')
        return super().run(argv, timeout=timeout, env=env)
