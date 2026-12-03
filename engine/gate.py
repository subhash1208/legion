"""The stage gate: a stage is done only when its outputs are real. check() returns plain-sentence problems."""
import json, re
from pathlib import Path

from engine import graph

PLACEHOLDER = re.compile(r'\b(TODO|TBD|FIXME|XXX)\b')
FENCE = re.compile(r'^\s*(```|~~~)')
ANSWER = re.compile(r'\[Answer\]:(.*)')
# a heading, or the start of the next question: Q1, **Q1, - [ ], 1. or 2)
NOT_ANSWER = re.compile(r'#|\*{0,2}Q|- \[ \]|\d+[.)]\s')


def _headings(text):
    """The normalised `## ` headings: no trailing #s, no leading emoji or symbols, case-folded."""
    out = set()
    for line in text.splitlines():
        if line.startswith('## '):
            out.add(re.sub(r'^[\W_]+', '', line[3:].strip().rstrip('#').strip()).casefold())
    return out


def _outside_code(text):
    fenced = False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            yield line


def _unanswered(lines):
    for i, line in enumerate(lines):
        m = ANSWER.search(line)
        if not m or m.group(1).strip():
            continue
        nxt = next((l.strip() for l in lines[i + 1:] if l.strip()), '')
        if not nxt or ANSWER.search(nxt) or NOT_ANSWER.match(nxt) or nxt.endswith('?'):
            yield line


def _check_one(path, rel, name, lifecycle):
    try:
        text = path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        return [f'{rel} could not be read as text.']
    except OSError as exc:
        return [f'{rel} could not be read ({exc.strerror or exc}).']
    if not text.strip():
        return [f'{rel} is empty.']
    if rel.endswith('.json'):
        try:
            json.loads(text)
        except ValueError:
            return [f'{rel} is not valid JSON.']
        return []
    if name.endswith('-timestamp'):
        return []
    problems = []
    lines = list(_outside_code(text))
    for word in sorted({m.group(1) for l in lines for m in PLACEHOLDER.finditer(l)}):
        problems.append(f'{rel} still has a {word} placeholder.')
    if name.endswith('-questions'):
        n = sum(1 for _ in _unanswered(text.splitlines()))
        if n:
            problems.append(f'{rel} has {n} question{"s" if n > 1 else ""} with no answer after [Answer]:.')
    template = Path(lifecycle) / 'templates' / f'{name}.md'
    if template.exists():
        have = _headings(text)
        for h in re.findall(r'^## (.*)$', template.read_text(encoding='utf-8-sig'), re.M):
            if next(iter(_headings('## ' + h))) not in have:
                problems.append(f'{rel} is missing the section "{h.strip()}".')
    return problems


def check(project, stage, lifecycle) -> list:
    problems = []
    for names, required in ((stage.produces, True), (stage.optional_produces, False)):
        for name in names:
            rel = f'.legion/{stage.phase}/{stage.slug}/{graph.artifact_file(name)}'
            path = Path(project) / rel
            if path.is_file():
                problems += _check_one(path, rel, name, lifecycle)
            elif required:
                problems.append(f'{rel} is missing.')
    return problems
