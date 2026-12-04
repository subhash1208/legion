"""Installs the skills Legion drafted for this project. A file the team changed is never overwritten: the new draft goes beside it as SKILL.proposed.md."""
import hashlib, re
from pathlib import Path

from engine import miniyaml, setup
from engine.miniyaml import frontmatter
from installer.floor import write_atomic

DRAFTS = '.legion/inception/skill-generation/drafts'
TARGET = '.claude/skills'
REPORT = '.legion/inception/skill-generation/generated-skills.md'
MAX_SKILLS = 6
NAME = re.compile(r'^legion-[a-z0-9]+(-[a-z0-9]+)*$')
MARKER = '<!-- legion-skill:'


class InstallError(Exception):
    pass


def skill_problems(text: str) -> list[str]:
    try:
        meta, body = frontmatter(text)
    except (miniyaml.YamlError, ValueError):
        return ['the frontmatter is not valid']
    problems = []
    if not isinstance(meta, dict):
        meta = {}
    if not meta.get('name'):
        problems.append('the frontmatter has no name')
    if not meta.get('description'):
        problems.append('the frontmatter has no description')
    if MARKER not in text:
        problems.append('the legion-skill marker is missing')
    lines = body.splitlines()
    start = next((i for i, l in enumerate(lines) if l.strip() == '## Sources'), None)
    sources = []
    if start is not None:
        for line in lines[start + 1:]:
            if line.lstrip().startswith('#'):
                break
            sources.append(line)
    if not any(l.strip() for l in sources):
        problems.append('the Sources section is empty')
    return problems


def _bullets(text: str) -> list[str]:
    return [l.strip()[2:].strip() for l in text.splitlines() if l.strip()[:2] in ('- ', '* ')]


def bullet_diff(old: str, new: str) -> list[str]:
    o, n = _bullets(old), _bullets(new)
    return [f'- removed: {b}' for b in o if b not in n] + [f'+ added: {b}' for b in n if b not in o]


def _recorded(data: dict) -> dict:
    skills = data.get('skills')
    out = {}
    if not isinstance(skills, list):
        return out
    for e in skills:
        if (isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ('name', 'path', 'sha1'))
                and NAME.match(e['name'])):
            out[e['name']] = e
    return out


def _inside(project: Path, path: Path) -> Path:
    resolved = path.resolve()  # follows symlinks and junctions, so a cloned repo cannot point writes elsewhere
    if not resolved.is_relative_to(project.resolve()):
        raise InstallError(f'{path.relative_to(project).as_posix()} points outside this project, '
                           'so I did not write anything.')
    return resolved


def _drafts(project: Path) -> list[tuple[str, str]]:
    root = project / DRAFTS
    dirs =sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    if not dirs:
        raise InstallError('There are no drafted skills to install. Nothing was written.')
    if len(dirs) > MAX_SKILLS:
        raise InstallError(f'Legion drafted {len(dirs)} skills; the limit is {MAX_SKILLS}. Nothing was written.')
    found = []
    for d in dirs:
        if not NAME.match(d.name):
            raise InstallError(f'The draft folder {d.name} is not a legion-* name made of lowercase letters, '
                               'digits and dashes. Nothing was written.')
        f = d / 'SKILL.md'
        if not f.is_file():
            raise InstallError(f'The draft {d.name} has no SKILL.md. Nothing was written.')
        try:
            text = f.read_bytes().decode('utf-8')
        except UnicodeDecodeError:
            raise InstallError(f'The draft {d.name} is not UTF-8 text. Nothing was written.') from None
        problems = skill_problems(text)
        if problems:
            raise InstallError(f'The draft {d.name} is not ready: {"; ".join(problems)}. Nothing was written.')
        if frontmatter(text)[0].get('name') != d.name:
            raise InstallError(f'The draft folder {d.name} has a different name in its frontmatter; '
                               'they must match. Nothing was written.')
        found.append((d.name, text))
    return found


def _write_report(project: Path, answer: str, items: list[dict]) -> None:
    lines = [f'answer: {answer}', '', '# Generated Skills', '', '## Skills', '']
    lines += [f'- {i["path"]} ({i["outcome"]})' for i in items] or ['- none']
    write_atomic(project / REPORT, '\n'.join(lines) + '\n')


def install(project, answer: str) -> list[dict]:
    if answer not in ('yes', 'no'):
        raise InstallError(f'The answer must be yes or no, not {answer!r}.')
    project = Path(project)
    for path in (DRAFTS, REPORT, TARGET, setup.path(project).relative_to(project).as_posix()):
        _inside(project, project / path)  # every fixed destination is checked before the first read or write
    data = setup.load(project)
    if answer == 'no':
        _write_report(project, 'no', [])
        setup.save(project, {**data, 'answer': 'no'})
        return []

    recorded = _recorded(data)
    drafts = _drafts(project)  # every check runs before the first write
    for name, _ in drafts:
        for leaf in ('SKILL.md', 'SKILL.proposed.md'):
            _inside(project, project / TARGET / name / leaf)
    plan = []  # (result, text to write or None, proposal text or None, sha1 of the bytes to record or None)
    for name, text in drafts:
        rel = f'{TARGET}/{name}/SKILL.md'
        target = project / rel
        new = text.encode('utf-8')
        rec = recorded.get(name)
        if not target.exists():
            outcome = 'not recreated' if rec else 'written'
            if outcome == 'written':
                plan.append(({'name': name, 'path': rel, 'outcome': outcome, 'changes': []},
                             text, None, hashlib.sha1(new).hexdigest()))
            else:
                plan.append(({'name': name, 'path': rel, 'outcome': outcome, 'changes': []}, None, None, None))
            continue
        current = target.read_bytes()
        if rec is None:
            team_changed = current != new
        else:
            team_changed = hashlib.sha1(current).hexdigest() != rec['sha1'] and current != new
        if team_changed:
            changes = bullet_diff(current.decode('utf-8', errors='replace'), text)
            plan.append(({'name': name, 'path': rel, 'outcome': 'kept', 'changes': changes}, None, text, None))
        else:
            plan.append(({'name': name, 'path': rel, 'outcome': 'updated', 'changes': []},
                         text, None, hashlib.sha1(new).hexdigest()))

    drafted = {name for name, _ in drafts}
    for name, rec in recorded.items():
        if name not in drafted:
            plan.append(({'name': name, 'path': rec['path'], 'outcome': 'no longer generated', 'changes': []},
                         None, None, None))

    skills = []
    for result, text, proposal, sha in plan:
        name, rel = result['name'], f'{TARGET}/{result["name"]}/SKILL.md'
        if text is not None:
            write_atomic(project / rel, text)
        if proposal is not None:
            write_atomic(project / f'{TARGET}/{name}/SKILL.proposed.md', proposal)
        if sha is not None:
            skills.append({'name': name, 'path': rel, 'sha1': sha})
        elif name in recorded:
            skills.append(recorded[name])  # a kept or missing skill keeps the hash the team's file was last checked against
    results = [r for r, *_ in plan]
    _write_report(project, 'yes', results)
    setup.save(project, {**data, 'answer': 'yes', 'skills': skills})
    return results
