"""The state-init gate: each listed document has an answer that its contents allow, and each changed code file is read."""
from __future__ import annotations
import re, unicodedata
from pathlib import Path

from engine import code_version, state

CHECK_FILE = 'documents-check.md'
LINE = re.compile(r'^- (.+): (updated|still fits|asked the user)$')
READ_MIN = 15  # characters of "what it does now" a `- read <path>: <text>` line must carry
SHOWN = 10  # missing read lines named in a refusal


def check_rel(project) -> str:
    """The check file's path, relative to the project."""
    return f'{state.folder_name(project)}/initialization/state-init/{CHECK_FILE}'


def _nfc(text: str) -> str:
    return unicodedata.normalize('NFC', text)


def _lines(text: str) -> list[str]:
    """The lines split on \\n and \\r\\n only, in NFC, so a name with another line separator stays one line."""
    return [_nfc(ln.rstrip('\r')) for ln in text.split('\n')]


def _answers(text: str) -> dict:
    out = {}
    for line in _lines(text):
        line = line.strip()
        if line.startswith('- read '):  # proof of reading is never an answer
            continue
        m = LINE.match(line)
        if m:
            out.setdefault(_nfc(m.group(1)), set()).add(m.group(2))
    return out


def _control(path: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in path)  # cannot be written on one line: not required


def asked_paths(project, entries: list) -> set:
    """The listed paths (NFC) the user was asked about; when the check file cannot be read, all of them."""
    try:
        text = (Path(project) / check_rel(project)).read_text(encoding='utf-8-sig')
    except (OSError, ValueError):
        return {_nfc(e['path']) for e in entries}
    return {p for p, got in _answers(text).items() if 'asked the user' in got}


def _refusal(entry: dict, answer: str, changed: bool) -> list[str]:
    path = entry['path']
    if entry['kind'] == 'asked':
        if answer == 'updated':
            return [f'{path} is an asked document, and it is never updated: write "still fits" if the code still does '
                    'what it says, or "asked the user" after asking the user.']
        if answer == 'still fits' and changed:
            return [f'{path} is an asked document and its contents changed: ask the user whether the code or the document '
                    'is right, then write "asked the user".']
        return []
    if answer == 'updated' and not changed:
        return [f'{path} is marked updated, but its contents did not change: write "still fits" if it still fits.']
    if answer == 'still fits' and changed:
        return [f'{path} changed, so it does not still fit as it is: update the affected parts and write "updated", '
                'or write "asked the user".']
    return []


def _read_problems(project, entries: list, text: str, run) -> list[str]:
    """Every changed file has its read line; an unknown list needs one read line for a file of the run's code version."""
    lines = [ln.strip() for ln in _lines(text)]
    known = {_nfc(p) for p in code_version.load(project, run.get('code_version')) or {}}

    def read(path: str) -> bool:  # matched by the known path, so a ": " inside a name is no problem
        prefix = f'- read {path}: '
        return any(ln.startswith(prefix) and len(ln[len(prefix):].strip()) >= READ_MIN for ln in lines)

    def unknown_read() -> bool:
        for ln in lines:
            if ln.startswith('- read '):
                rest = ln[len('- read '):]
                if any(rest.startswith(': ', i) and rest[:i] in known and len(rest[i + 2:].strip()) >= READ_MIN
                       for i in range(len(rest))):
                    return True
        return False

    need, out = set(), []
    for e in entries:
        changed = e.get('changed')
        if changed is not None and e.get('changed_count') == len(changed):
            need.update(_nfc(p) for p in changed if not _control(p))
        elif not unknown_read():
            out.append(f'{e["path"]} changed in a way that is not listed: open the code files that changed and write at '
                       'least one "- read <path>: <what it does now>" line for a file of the saved code version.')
    missing = sorted(p for p in need if not read(p))
    if missing:
        more = f' and {len(missing) - SHOWN} more' if len(missing) > SHOWN else ''
        out.append(f'{len(missing)} changed code file(s) have no "- read <path>: <text>" line in {CHECK_FILE} (at least '
                   f'{READ_MIN} characters; for a deleted file: "deleted, and what that means for the documents"): '
                   f'{", ".join(missing[:SHOWN])}{more}. Open each one and compare its rules, limits and texts with the '
                   'documents before you answer.')
    return out


def check_problems(project, run) -> list[str]:
    """The state-init gate: the first line names this run, each open entry has an answer its contents allow, and its changed files are read."""
    entries = [e for e in run.get('documents') or [] if not e.get('written_again_by')]
    if not entries:
        return []
    rel = check_rel(project)
    try:
        text = (Path(project) / rel).read_text(encoding='utf-8-sig')
    except FileNotFoundError:
        return [f'{rel} is missing. Write it: the first line "run: {run["run_id"]}", then one line per listed document: '
                '"- <path>: updated", "- <path>: still fits" or "- <path>: asked the user".']
    except (OSError, ValueError) as exc:
        return [f'{rel} could not be read ({exc}): write it again as plain UTF-8 text.']
    problems = []
    head = [ln.strip() for ln in _lines(text) if ln.strip()][:1]
    if head != [f'run: {run["run_id"]}']:
        problems.append(f'{rel} must start with the line "run: {run["run_id"]}" (this run), written by this run.')
    answers = _answers(text)
    present = [e for e in entries if (Path(project) / e['path']).is_file()]  # a listed document that is gone is settled
    for e in present:
        path = e['path']
        got = answers.get(_nfc(path))
        if not got:
            problems.append(f'{path} is listed in {CHECK_FILE} with no line: add "- {path}: updated", "still fits" '
                            'or "asked the user".')
            continue
        if len(got) > 1:
            problems.append(f'{path} has two different answers in {CHECK_FILE}: keep one.')
            continue
        (answer,) = got
        now = code_version.document_digest(project, path)
        problems.extend(_refusal(e, answer, now is None or now != e.get('sha')))
    return problems + _read_problems(project, present, text, run)


def settled_line(project, run) -> str | None:
    """The one line for the user after state-init settled its documents; None when the user was asked or nothing is left."""
    entries = [e for e in run.get('documents') or []
               if not e.get('written_again_by') and (Path(project) / e['path']).is_file()]
    if not entries:
        return None
    try:
        answers = _answers((Path(project) / check_rel(project)).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None
    names = [_nfc(e['path']) for e in entries]
    if any('asked the user' in answers.get(p, ()) for p in names):
        return None
    updated = sum('updated' in answers.get(p, ()) for p in names)
    if all(e.get('changed') is None for e in entries):
        return 'I checked my older notes against the code.' + (f' I updated {updated} of them.' if updated else '')
    if updated:
        return f'The code changed since I last wrote about it, so I updated {updated} of my notes; the rest still fit.'
    return 'The code changed since I last wrote about it; my notes still fit.'
