"""What a stage sees of the documents: changed_since, changed_count and kind for each document the run lists or cannot tell."""
from __future__ import annotations
from pathlib import Path

from engine.documents import artifact_path, consumed_names, input_path, kind


def _since(project, run, rel: str, artifact: str) -> dict:
    """changed_since, changed_count and kind for a document the run lists; unknown on every existing one when the list is null."""
    docs = run.get('documents')
    if docs is None:
        if kind(artifact) == 'record' or not (Path(project) / rel).is_file():
            return {}
        return {'changed_since': None, 'changed_count': None, 'kind': kind(artifact)}
    for e in docs:
        if e['path'] == rel:
            return {'changed_since': e['changed'], 'changed_count': e['changed_count'], 'kind': e['kind']}
    return {}


def item(project, run, artifact, rel) -> dict:
    """{artifact, path} of an artifact at rel, with its changed fields when the run lists it."""
    return {'artifact': artifact, 'path': rel, **_since(project, run, rel, artifact)}


def consumed(project, run, stages, stage) -> list[dict]:
    """The stage's inputs that exist, as item() gives them."""
    found = [(n, input_path(project, stages, n)) for n in consumed_names(stage)]
    items = [item(project, run, n, rel) for n, rel in found if rel]
    return [i for i in items if (Path(project) / i['path']).exists()]


def optional_items(project, run, stages, slug) -> list[dict]:
    """The stage's optional outputs that the run lists as changed or unknown."""
    stage, docs = stages[slug], run.get('documents')
    if docs is None:
        items = [item(project, run, a, artifact_path(project, stage, a)) for a in stage.optional_produces]
        return [i for i in items if 'changed_since' in i]
    required = {artifact_path(project, stage, a) for a in stage.produces}
    return [{'artifact': e['artifact'], 'path': e['path'], 'changed_since': e['changed'],
             'changed_count': e['changed_count'], 'kind': e['kind']}
            for e in docs if e['stage'] == slug and e['path'] not in required]
