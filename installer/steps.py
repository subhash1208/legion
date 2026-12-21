"""Shared shapes: what a step is, what it returns, what it is given."""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Mapping

from .runner import Runner
from .ui import Ui


class Status(Enum):
    DONE = 'done'
    ALREADY = 'already'
    SKIPPED = 'skipped'
    FAILED = 'failed'


@dataclass(frozen=True)
class Outcome:
    status: Status
    message: str = ''


@dataclass(frozen=True)
class Options:
    assume_yes: bool = False
    dry_run: bool = False
    with_optional: tuple[str, ...] = ()
    marketplace_source: str | None = None
    security: str | None = None
    cloud: bool = False
    auto_update: bool = False
    installed: tuple[str, ...] = ()  # NAME=HOW from the setup scripts, e.g. git=winget
    path_added: tuple[str, ...] = ()  # Path folders the setup scripts added
    profile_added: str | None = None  # shell profile that got the mise shims block


@dataclass(frozen=True)
class Context:
    ui: Ui
    run: Runner
    env: Mapping[str, str]
    options: Options


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    why: str
    mandatory: bool
    run: Callable[[Context], Outcome]
