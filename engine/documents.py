"""Documents match the code: the stamps on the documents Solis writes, the list of those the code has outrun, and what the stages see."""
from __future__ import annotations
import sys, unicodedata
from pathlib import Path

from engine import code_version, documents_gate, graph, state

ASKED = frozenset({'intent-statement', 'scope-document', 'intent-backlog', 'initiative-brief', 'requirements',
                   'stories', 'personas', 'stack-decision'})
# deploy-ready, deploy-answer and log-queries are what happened or the logs themselves; cd-config,
# deployment-strategy, rollback-runbook and hosting-decision say how the system is meant to run: describes.
# The market, team, story-assessment and result names say nothing about the code: record.
RECORD = frozenset({'evidence', 'workspace-detection', 'generated-skills', 'tool-suggestions', 'code-generation-plan',
                    'code-summary', 'build-test-results', 'build-and-test-summary', 'smoke-test-results',
                    'health-check-report', 'deploy-ready', 'deploy-answer', 'log-queries',
                    'competitive-analysis', 'market-trends', 'build-vs-buy', 'stakeholder-map', 'team-allocation',
                    'skill-matrix', 'mob-composition', 'team-assessment', 'user-stories-assessment',
                    'risk-order-rationale', 'load-test-results', 'nfr-validation-matrix', 'slo-report', 'drift-report',
                    'validation-report'})
RECORD_SUFFIXES = ('-questions', '-timestamp', '-contribution', '-log')
ALWAYS_READ = ('requirements', 'stories')
LIST_MAX = 50
REVERSE = 'reverse-engineering'  # its documents are final when it is done: this run's later builds show at the next run


def kind(artifact: str) -> str:
    """'asked', 'record' or 'describes' for an artifact name."""
    if artifact in ASKED:
        return 'asked'
    if artifact in RECORD or artifact.endswith(RECORD_SUFFIXES) or 'traceability' in artifact:
        return 'record'
    return 'describes'


def stamps(project) -> dict:
    """The stamps file as {path inside the Solis folder: stamp}; broken or missing reads as none."""
    return code_version.read_stamps(project)


def _key(rel: str) -> str:
    """A document's stamp key: its path inside the Solis folder, so a renamed folder keeps its stamps."""
    return rel.split('/', 1)[1]


def _valid(stamp) -> bool:
    return isinstance(stamp, dict) and isinstance(stamp.get('version'), str) and isinstance(stamp.get('sha'), str)


def _owner(run) -> str:
    return f"{run['run_id']} {run['started_at']}"


def _producer(stages, artifact):
    return next((s for s in stages.values() if artifact in s.produces or artifact in s.optional_produces), None)


def artifact_path(project, stage, artifact) -> str:
    """The project-relative path an artifact lives at in the stage that produces it."""
    return f'{state.folder_name(project)}/{stage.phase}/{stage.slug}/{graph.artifact_file(artifact)}'


def input_path(project, stages, artifact) -> str | None:
    """The path of an input, from the first stage that produces it (None if no stage does)."""
    s = _producer(stages, artifact)
    return None if s is None else artifact_path(project, s, artifact)


def consumed_names(stage) -> list:
    return [c.get('artifact') if isinstance(c, dict) else c for c in stage.consumes]


def _candidates(project, plan, stages) -> list:
    """(artifact, producing stage, path, written_again_by) for each existing asked or describes document the plan reads."""
    planned = set(plan)
    read = set(ALWAYS_READ)
    for s in stages.values():
        if s.slug in planned:
            read.update(consumed_names(s), s.optional_produces)
            if s.execution != 'ALWAYS':  # a conditional stage's own older outputs: its lead rewrites them only if it runs
                read.update(s.produces)
    out = []
    for name in sorted(read):
        prod = _producer(stages, name)
        if prod is None or kind(name) == 'record':
            continue
        rel = artifact_path(project, prod, name)
        if not (Path(project) / rel).is_file():
            continue
        written = None
        if prod.slug in planned:
            if name in prod.optional_produces and name not in prod.produces:  # its stage writes it again if it runs
                written = prod.slug
            elif kind(name) == 'describes':
                if prod.execution == 'ALWAYS':  # its own stage writes it new in this run
                    continue
                written = prod.slug
        out.append((name, prod, rel, written))
    return out


def outdated(project, plan, stages, now: dict) -> list[dict]:
    """The documents the plan reads that are unknown (no stamp, open, or changed since its stamp) or were stamped before the code changed."""
    version = code_version.version_id(now)
    saved, seen, out = stamps(project), {}, []
    for name, prod, rel, written in _candidates(project, plan, stages):
        sha = code_version.document_digest(project, rel)
        old = saved.get(_key(rel))
        old = old if _valid(old) else None
        unknown = old is None or sha != old['sha'] or (kind(name) == 'describes' and bool(old.get('open')))
        if not unknown and old['version'] == version:
            continue
        paths = None
        if not unknown:
            if old['version'] not in seen:
                seen[old['version']] = code_version.changed(project, old['version'], now)
            paths = seen[old['version']]
        out.append({'path': rel, 'artifact': name, 'kind': kind(name), 'stage': prod.slug,
                    'changed': None if paths is None else paths[:LIST_MAX],
                    'changed_count': None if paths is None else len(paths),
                    'written_again_by': written, 'sha': sha})
    return out


def read_code(project) -> dict | None:
    """The code's file list; None when it is unknown, with one warning line on stderr (start is the only reader)."""
    try:
        return code_version.files(project)
    except Exception as exc:  # the check never stops a run: an error reads as an unknown version
        print(f'Warning: the code could not be read to compare documents ({exc}).', file=sys.stderr)
        return None


def begin(project, run, plan, stages, now) -> None:
    """Save the code version this run starts from and list its documents; an unknown version leaves both unknown."""
    run.update(documents=None, code_version=None)
    (Path(project) / documents_gate.check_rel(project)).unlink(missing_ok=True)  # an old check is not this run's
    cands = _candidates(project, plan, stages)
    if now is None or (not now and cands):  # unknown, or documents with no code to compare them with
        return
    run['code_version'] = code_version.save(project, now)  # also prunes versions that no stamp names
    run['documents'] = outdated(project, plan, stages, now) if cands else []


def _save(project, data: dict) -> None:
    """Write the stamps, dropping those whose document is gone or whose shape is wrong."""
    code_version.write_stamps(project, {k: v for k, v in data.items()
                                        if _valid(v) and (state.folder(project) / k).is_file()})


def _write(project, marks: dict, run) -> None:
    """Stamp each existing document in marks ({path: (stage, final)}) with the run's code version; not final means open."""
    data = code_version.read_stamps(project)
    vid, at, owner = run['code_version'], state.now(), _owner(run)
    for rel, (stage, final) in marks.items():
        sha = code_version.document_digest(project, rel)
        if sha is not None:
            data[_key(rel)] = {'version': vid, 'sha': sha, 'stage': stage, 'owner': owner, 'at': at,
                               **({} if final else {'open': True})}
    _save(project, data)


def _stamp_sha(saved: dict, rel: str):
    s = saved.get(_key(rel))
    return s.get('sha') if _valid(s) else None


def done(project, run, slug, stages) -> None:
    """Stamp what the stage wrote and close the entries it settled; state-init settles every entry the gate covered."""
    stage, entries = stages[slug], run.get('documents')
    held, saved = {e['path']: e for e in entries or []}, stamps(project)
    marks, close = {}, set()
    for a in stage.produces + stage.optional_produces:
        rel = artifact_path(project, stage, a)
        if kind(a) == 'record' or not (Path(project) / rel).is_file():
            continue
        sha = code_version.document_digest(project, rel)
        if a in stage.optional_produces and sha in (_stamp_sha(saved, rel), held.get(rel, {}).get('sha')):
            continue  # not rewritten: it keeps what it had
        marks[rel] = (slug, slug == REVERSE)
        close.add(rel)
    for name in consumed_names(stage):  # a listed input that this stage changed is brought up to date by it
        rel = input_path(project, stages, name)
        e = held.get(rel)
        if e and e.get('kind') != 'asked' and rel not in marks \
                and code_version.document_digest(project, rel) != e.get('sha'):
            marks[rel] = (slug, True)
            close.add(rel)
    if slug == 'state-init':  # the gate has just settled every entry it covered; an asked one keeps its old stamp
        listed = [e for e in entries or [] if not e.get('written_again_by')]
        asked = documents_gate.asked_paths(project, listed)
        for e in listed:
            close.add(e['path'])
            if unicodedata.normalize('NFC', e['path']) not in asked:
                marks[e['path']] = (slug, True)
    if marks:
        if run.get('code_version') is None:  # no code version for this run: nothing is stamped or closed
            return
        _write(project, marks, run)
    if entries is not None:
        run['documents'] = [e for e in entries if e['path'] not in close]


def finish(project, run) -> None:
    """Drop the open mark from this run's provisional stamps; their version and sha stay as they were written."""
    owner = _owner(run)
    data = code_version.read_stamps(project)
    for v in data.values():
        if _valid(v) and v.get('owner') == owner:
            v.pop('open', None)
    _save(project, data)


def wrap_up(project, run) -> None:
    """Call after a command that may have finished the last stage: finish() once no stage is pending or active."""
    owner = _owner(run)
    if any(s['status'] in ('pending', 'active') for s in run['stages']) or not any(
            _valid(v) and v.get('open') and v.get('owner') == owner for v in code_version.read_stamps(project).values()):
        return
    finish(project, run)


def reopened(project, run, stages, slugs) -> None:
    """Put the finished documents of the sent-back stages on the list as unknown: their stages write them again."""
    if 'state-init' in slugs:  # the next state-init settles everything afresh
        (Path(project) / documents_gate.check_rel(project)).unlink(missing_ok=True)
    docs = run.get('documents')
    if docs is None:
        return
    by_path = {e['path']: e for e in docs}
    for slug in slugs:
        s = stages[slug]
        for a in s.produces + s.optional_produces:
            rel = artifact_path(project, s, a)
            if kind(a) == 'record' or not (Path(project) / rel).is_file():
                continue
            prev = by_path.get(rel, {})
            by_path[rel] = {'path': rel, 'artifact': a, 'kind': kind(a), 'stage': slug, 'changed': None,
                            'changed_count': None, 'written_again_by': slug,
                            'sha': prev.get('sha') or code_version.document_digest(project, rel)}
    run['documents'] = list(by_path.values())
