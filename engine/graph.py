"""The AWS AI-DLC stage graph: stage files, work types, and the plan for a work type."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path

from engine import miniyaml

PHASES = ('initialization', 'ideation', 'inception', 'construction', 'operation')


# artifacts that are not markdown, or that sit in a subfolder of their stage (the support agents' contributions)
ARTIFACT_FILES = {'traceability': 'traceability.json', 'tester-contribution': 'contributions/tester.md',
                  'implementer-contribution': 'contributions/implementer.md',
                  'devsecops-contribution': 'contributions/devsecops.md'}


def artifact_file(name):
    return ARTIFACT_FILES.get(name, f'{name}.md')


@dataclass
class Stage:
    slug: str
    phase: str
    path: Path
    lead: str | None
    mode: str | None
    reviewer: str | None
    produces: list
    optional_produces: list
    consumes: list
    requires_stage: list
    scopes: list
    execution: str | None
    summary_confirmation: bool
    reviewer_max_iterations: int | None = None
    iterations_ok: bool = True


def load_stages(root):
    stages = {}
    for phase in PHASES:
        for path in sorted((Path(root) / 'stages' / phase).glob('*.md')):
            fm, _ = miniyaml.frontmatter(path.read_text(encoding='utf-8'))
            slug = fm.get('slug', path.stem)
            raw = fm.get('reviewer_max_iterations')
            iters_ok = raw is None or (isinstance(raw, int) and not isinstance(raw, bool) and raw > 0)
            iters = raw if iters_ok and raw is not None else 1
            stage = Stage(
                slug=slug, phase=phase, path=path, lead=fm.get('lead_agent'), mode=fm.get('mode'),
                reviewer=fm.get('reviewer'), produces=fm.get('produces') or [],
                optional_produces=fm.get('optional_produces') or [], consumes=fm.get('consumes') or [],
                requires_stage=fm.get('requires_stage') or [], scopes=fm.get('scopes') or [],
                execution=fm.get('execution'), summary_confirmation=fm.get('summary_confirmation') in ('required', True),
                reviewer_max_iterations=iters if fm.get('reviewer') else None, iterations_ok=iters_ok)
            # a repeated slug keeps its own entry so problems() can report it
            key = slug
            while key in stages:
                key += '#dup'
            stages[key] = stage
    return stages


def load_work_types(root):
    out = {}
    for path in sorted((Path(root) / 'work-types').glob('*.md')):
        fm, body = miniyaml.frontmatter(path.read_text(encoding='utf-8'))
        out[path.stem] = {**fm, 'description': fm.get('description', body.strip())}
    return out


def no_review(work_types, work_type):
    """The stage slugs that a work type runs without a reviewer."""
    return set((work_types.get(work_type) or {}).get('no_review') or [])


def plan_for(work_type, stages):
    pending = sorted((s for s in stages.values() if work_type in s.scopes),
                     key=lambda s: (PHASES.index(s.phase), s.path.name))
    inside = {s.slug for s in pending}
    done, order = set(), []
    while pending:
        # first stage in phase/file order whose in-scope requirements are all placed
        nxt = next((s for s in pending if all(r in done or r not in inside for r in s.requires_stage)), pending[0])
        pending.remove(nxt)  # on a cycle pending[0] is forced; problems() reports it
        done.add(nxt.slug)
        order.append(nxt.slug)
    return order


def problems(stages, work_types, roles):
    out = []
    for key, s in stages.items():
        if key != s.slug:
            out.append(f'duplicate slug: {s.slug}')
        if s.lead not in roles:
            out.append(f'{s.slug}: unknown lead role {s.lead!r}')
        if s.reviewer is not None and s.reviewer not in roles:
            out.append(f'{s.slug}: unknown reviewer role {s.reviewer!r}')
        if not s.iterations_ok:
            out.append(f'{s.slug}: reviewer_max_iterations must be a positive whole number')
        if s.mode not in ('inline', 'subagent'):
            out.append(f'{s.slug}: mode must be inline or subagent, got {s.mode!r}')
        for w in s.scopes:
            if w not in work_types:
                out.append(f'{s.slug}: work type {w!r} has no work-type file')
    for w, wt in work_types.items():
        for slug in wt.get('no_review') or []:
            if not any(s.slug == slug and w in s.scopes for s in stages.values()):
                out.append(f'{w}: no_review names {slug!r}, which is not a stage of this work type')
    # Kahn over everything: what never frees up is on or behind a cycle
    slugs = {s.slug for s in stages.values()}
    left = {s.slug: {r for r in s.requires_stage if r in slugs} for s in stages.values()}
    while True:
        free = [k for k, v in left.items() if not v]
        if not free:
            break
        for k in free:
            del left[k]
        for v in left.values():
            v.difference_update(free)
    if left:
        out.append('requires_stage cycle among: ' + ', '.join(sorted(left)))
    return out
