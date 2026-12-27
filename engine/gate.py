"""The stage gate: a stage is done only when its outputs are real. check() returns plain-sentence problems."""
import json, re
from pathlib import Path

from engine import deploy, graph, state
from engine.skill_install import skill_problems

PLACEHOLDER = re.compile(r'\b(TODO|TBD|FIXME|XXX)\b')
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')
ANSWER = re.compile(r'\[Answer\]:(.*)')
# a heading, or the start of the next question: Q1, **Q1, - [ ], 1. or 2)
NOT_ANSWER = re.compile(r'#|\*{0,2}Q(\d|:)|- \[ \]|\d+[.)]\s')


def _headings(text):
    """The normalised `## ` headings: no trailing #s, no leading emoji or symbols, case-folded."""
    out = set()
    for line in text.splitlines():
        if line.startswith('## '):
            out.add(re.sub(r'^[\W_]+', '', line[3:].strip().rstrip('#').strip()).casefold())
    return out


def _outside_code(text):
    """(the lines outside fenced code blocks, whether every block was closed). CommonMark fence rules."""
    out, opener = [], None
    for line in text.splitlines():
        m = FENCE.match(line)
        if opener is None:
            if m:
                opener = m.group(1)
            else:
                out.append(line)
        elif m and m.group(1)[0] == opener[0] and len(m.group(1)) >= len(opener) and not line.strip().strip('`~'):
            opener = None
    return out, opener is None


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
    lines, closed = _outside_code(text)
    if not closed:
        problems.append(f'{rel} has a code block that is never closed.')
    for word in sorted({m.group(1) for l in lines for m in PLACEHOLDER.finditer(l)}):
        problems.append(f'{rel} still has a {word} placeholder.')
    if name.endswith('-questions'):
        n = sum(1 for _ in _unanswered(text.splitlines()))
        if n:
            problems.append(f'{rel} has {n} question{"s" if n > 1 else ""} with no answer after [Answer]:.')
    template = Path(lifecycle) / 'templates' / f'{name}.md'
    if template.exists():
        have = _headings(text)
        try:
            wanted = re.findall(r'^## (.*)$', template.read_text(encoding='utf-8-sig'), re.M)
        except (UnicodeDecodeError, OSError):
            return problems + [f'The template {template.name} in the lifecycle templates could not be read. Reinstall Solis.']
        for h in wanted:
            if next(iter(_headings('## ' + h))) not in have:
                problems.append(f'{rel} is missing the section "{h.strip()}".')
    return problems


LINE = re.compile(r'^- (\S+) \((written|updated|kept|not recreated|no longer generated)\)$')
SECRET_SHAPE = re.compile(r'BBDC-[\w+/=-]{8,}|gh[pousr]_\w{30,}|\bsk-[\w-]{20,}|AKIA[0-9A-Z]{16}'
                          r'|xox[baprs]-[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----')
GENERIC_KEY = re.compile(r'\b[A-Za-z0-9_-]{40,}\b')
WORDS_ONLY = re.compile(r'[a-z]+(?:[-_][a-z]+)*')  # a long placeholder of plain lowercase words is not a key
PRICE = re.compile(r'(?i)price:.*([$€£₹]\s?\d|\d+(\.\d+)?\s?(usd|eur|gbp|inr)|\bfree\b)')
URL = re.compile(r'https?://\S+')
DATE = re.compile(r'\d{4}-\d{2}-\d{2}')
ENV_LINE = re.compile(r'^(?:export\s+)?([A-Za-z_]\w*)\s*=(.*)$')
INLINE_COMMENT = re.compile(r'(^|\s)#.*$')
PLACEHOLDER_VALUE = re.compile(r'^(<.*>|your[-_].*|changeme.*)$')


def hosting_decision_problems(text: str) -> list[str]:
    options, current, in_options = [], None, False
    for line in text.splitlines():
        if line.startswith('## '):
            in_options = line[3:].strip().casefold() == 'options'
            current = None
        elif line.strip().startswith('Recommended:'):
            current = None  # the recommendation's own links and dates do not count for the last option
        elif in_options and (line.startswith('### ') or line.rstrip() == '###'):
            current = (line[3:].strip() or str(len(options) + 1), [])
            options.append(current)
        elif current is not None:
            current[1].append(line)
    problems = []
    if len(options) < 2:
        problems.append('The hosting decision needs two options under ## Options.')
    for name, lines in options:
        if not any(PRICE.search(l) for l in lines):
            problems.append(f'Option {name} has no price line, such as "Price: $5 per month" or "Price: free".')
        if not any(URL.search(l) for l in lines):
            problems.append(f'Option {name} has no source link.')
        if not any(DATE.search(l) for l in lines):
            problems.append(f'Option {name} has no date (YYYY-MM-DD) for when its price was checked.')
    recommended = sum(1 for l in text.splitlines() if l.strip().startswith('Recommended:'))
    if recommended != 1:
        problems.append('The hosting decision needs exactly one line starting "Recommended:" '
                        f'(it has {recommended}).')
    return problems


def go_live_log_problems(text: str) -> list[str]:
    problems = []
    if not any(URL.search(l) for l in text.splitlines()):
        problems.append('The go-live log has no link to the live app.')
    if not re.search(r'^Smoke check: (\d{3}|failed)', text, re.M):
        problems.append('The go-live log needs a line "Smoke check: <HTTP status>" or "Smoke check: failed".')
    return problems


def deploy_ready_problems(project: Path) -> list[str]:
    project = Path(project)
    problems = []
    env = project / '.env.example'
    if deploy.reads_env(project) and not env.is_file():
        problems.append('The app reads settings from the environment, so .env.example must list them.')
    if env.is_file():
        for n, line in enumerate(env.read_text(encoding='utf-8-sig', errors='replace').splitlines(), 1):
            m = ENV_LINE.match(line.strip())
            if not m:
                continue
            value = INLINE_COMMENT.sub('', m.group(2)).strip().strip('"\'')
            comment = m.group(2)[len(INLINE_COMMENT.sub('', m.group(2))):]
            long_token = any(not WORDS_ONLY.fullmatch(s.group()) for s in GENERIC_KEY.finditer(value))
            if (value and not PLACEHOLDER_VALUE.match(value)) or SECRET_SHAPE.search(value) or GENERIC_KEY.search(comment) \
                    or SECRET_SHAPE.search(comment) or long_token:  # a key in a comment is still a key
                problems.append(f'.env.example line {n} holds what looks like a real value; use a placeholder.')
    if not (project / 'DEPLOY.md').is_file():
        problems.append('DEPLOY.md is missing.')
    return problems


def generated_skills_problems(project: Path, text: str) -> list[str]:
    lines = [l.strip() for l in text.splitlines()]
    first = next((l for l in lines if l), '')
    if first not in ('answer: yes', 'answer: no'):
        return ['The first line must be "answer: yes" or "answer: no".']
    if first == 'answer: no':
        return [] if '- none' in lines else ['The report answers no but has no "- none" line.']
    entries = [m.groups() for m in map(LINE.match, lines) if m]
    problems = []
    # every drafted skill is written, updated, kept or not recreated; a yes with none of those was not produced by install
    if not any(outcome in ('written', 'updated', 'kept', 'not recreated') for _, outcome in entries):
        problems.append('The report answers yes but lists no written, updated, kept or not recreated skill.')
    for path, outcome in entries:
        if not path.startswith('.claude/skills/') or '..' in path.split('/'):
            problems.append(f'{path} is not a path under .claude/skills/.')
            continue
        if outcome not in ('written', 'updated', 'kept'):
            continue  # a skill that was deleted or dropped has no file to check
        f = project / path
        if not f.is_file():
            problems.append(f'{path} is listed as {outcome} but the file is missing.')
            continue
        if outcome in ('written', 'updated'):
            try:
                body = f.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                problems.append(f'{path} is not UTF-8 text.')
                continue
            problems += [f'{path}: {p}' for p in skill_problems(body)]
    return problems


def check(project, stage, lifecycle) -> list:
    problems = []
    for names, required in ((stage.produces, True), (stage.optional_produces, False)):
        for name in names:
            rel = f'{state.folder_name(project)}/{stage.phase}/{stage.slug}/{graph.artifact_file(name)}'
            path = Path(project) / rel
            if path.is_file():
                found = _check_one(path, rel, name, lifecycle)
                problems += found
                if name == 'generated-skills' and not found:
                    problems += generated_skills_problems(Path(project), path.read_text(encoding='utf-8-sig'))
                if name == 'hosting-decision' and not found:
                    problems += hosting_decision_problems(path.read_text(encoding='utf-8-sig'))
                if name == 'go-live-log' and not found:
                    problems += go_live_log_problems(path.read_text(encoding='utf-8-sig'))
                if name == 'deploy-ready' and not found:
                    problems += deploy_ready_problems(Path(project))
            elif required:
                problems.append(f'{rel} is missing.')
    return problems
