"""`solis run`: the run state and the commands the lifecycle stage files call. Exit codes: 0 done, 1 refused,
2 bad input, 3 broken state. next, skip, wait, continue, review and reopen never mark a stage done."""
import datetime, json, os, re, shutil, sys
from pathlib import Path

from engine import approvals, documents, documents_gate, documents_view, gate, graph, miniyaml, setup, state
from engine.cli_common import Quiet, utf8_console
from installer import paths, profile

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
MAX_THEN = 2000
REOPEN_MAX = 3  # send-backs per stage before the user is asked
BUSY = ('running', 'waiting', 'paused')
HELPER_WAIT = 'a helper agent to report'
NO_RUN = 'There is no run in progress. Start one with: solis run start --work-type NAME --request "TEXT"'
SETUP_FIRST = ('This project is not set up for Solis yet. Ask the user the setup question first (/solis:run, step 1). '
               'Yes: run /solis:setup-project. No: run this again with --without-setup.')


def parser():
    p = Quiet(prog='solis run', description='Drive the lifecycle run for this project.')
    sub = p.add_subparsers(dest='cmd', required=True, parser_class=Quiet)
    s = sub.add_parser('start', help='begin a run')
    s.add_argument('--work-type', required=True)
    s.add_argument('--request', required=True)
    s.add_argument('--then', help='with --work-type setup: the original request, to start once setup is done')
    s.add_argument('--replace', action='store_true', help='move the current run aside and start again')
    s.add_argument('--without-setup', action='store_true',
                   help='the user said no to setting this project up first, for this run only')
    sub.add_parser('work-types', help='list the work types')
    n = sub.add_parser('next', help='make the next stage active and show it')
    n.add_argument('--json', action='store_true')
    k = sub.add_parser('skip', help='skip conditional stages')
    k.add_argument('slugs', nargs='+')
    k.add_argument('--reason', required=True)
    d = sub.add_parser('done', help='mark the active stage done, after the gate checks its outputs')
    d.add_argument('slug')
    rv = sub.add_parser('review', help='count a review round of the active stage')
    rv.add_argument('slug')
    w = sub.add_parser('wait', help='wait for an answer from the user, or for a helper agent')
    w.add_argument('question', nargs='?', default='')
    w.add_argument('--helper', action='store_true', help='wait for a helper agent that runs in the background')
    sub.add_parser('continue', help='the user answered, carry on')
    pa = sub.add_parser('pause', help='the user wants a break: stop the run until `solis run next`')
    pa.add_argument('--reason', default='')
    r = sub.add_parser('reopen', help='send finished work back to a stage')
    r.add_argument('slug')
    r.add_argument('--reason', required=True)
    a = sub.add_parser('approve', help='record the user yes to a deploy, spending or an irreversible step')
    a.add_argument('kind')
    a.add_argument('--said', required=True)
    a.add_argument('--target', default='', help='the tool an install approval is for (required for install)')
    t = sub.add_parser('status', help='where the run is')
    t.add_argument('--json', action='store_true')
    return p


def project_dir(env) -> Path:
    return state.find_project(env)


def _find(run, slug):
    return next((s for s in run['stages'] if s['slug'] == slug), None)


def _counts(run):
    done = sum(s['status'] in ('done', 'skipped') for s in run['stages'])
    return done, len(run['stages'])


def _docs(step, *args):
    """Run a document-check step; any failure is one warning line on stderr and the run goes on."""
    try:
        return step(*args)
    except Exception as exc:  # the document check never stops a run
        print(f'Warning: the document check could not finish ({exc}).', file=sys.stderr)
        return None


def _changed_note(paths, count=None) -> str:
    """'changed: a, b, c and N more' for a list of changed paths (None: the code version is unknown)."""
    if paths is None:
        return 'changed: unknown, no earlier record'
    extra = (count if count is not None else len(paths)) - 3
    return 'changed: ' + (', '.join(paths[:3]) or 'no file') + (f' and {extra} more' if extra > 0 else '')


def start(project, args, root) -> int:
    types = graph.load_work_types(root)
    if args.work_type not in types:
        print(f'I do not know the work type "{args.work_type}". Run `solis run work-types` to see them.')
        return 2
    if args.then is not None and args.work_type != 'setup':
        print('--then only goes with --work-type setup: it is the request to start once setup is done.')
        return 2
    if args.then is not None and len(args.then) > MAX_THEN:
        print(f'--then is too long ({len(args.then)} characters; the most is {MAX_THEN}). Shorten it.')
        return 2
    if args.without_setup and args.work_type == 'setup':
        print('--without-setup does not go with --work-type setup: setup is the run that sets the project up.')
        return 2
    stages = graph.load_stages(root)
    order = graph.plan_for(args.work_type, stages)
    if not order:
        print(f'The work type "{args.work_type}" has no stages.')
        return 2
    runs = state.folder(project) / 'runs'
    old, raw = None, state.path(project)
    try:
        old = state.load(project)
    except state.StateError as exc:
        if not args.replace:
            print(f'{exc} Start over with: solis run start --replace ...')
            return 3
    if old and old['status'] in BUSY and not args.replace:
        print(f'A run is already {old["status"]} ({old.get("run_id")}). See it with: solis run status. '
              'To drop it and start again, add --replace.')
        return 1
    if args.work_type != 'setup' and not args.without_setup and not setup.load(project).get('set_up_at'):
        print(SETUP_FIRST)
        return 2
    today = datetime.date.today().isoformat()
    placeholder = old is not None and not old['stages']  # made by `approve`: keep its approvals, archive nothing
    if raw.exists() and not placeholder:
        name = old['run_id'] if old and re.fullmatch(r'\d{4}-\d\d-\d\d-\d+', old['run_id']) \
            else 'broken-' + datetime.datetime.now().strftime('%Y%m%d%H%M%S')
        runs.mkdir(parents=True, exist_ok=True)
        dest, i = runs / f'{name}.yaml', 1
        while dest.exists():  # never overwrite an earlier archive
            i += 1
            dest = runs / f'{name}-{i}.yaml'
        shutil.move(str(raw), str(dest))
    n = 1 + len(list(runs.glob(today + '-*.yaml'))) if runs.exists() else 1
    run = {
        'schema': state.SCHEMA, 'run_id': f'{today}-{n}', 'request': args.request, 'work_type': args.work_type,
        'then_request': args.then or None,
        'status': 'running', 'waiting_for': None,
        'stages': [{'slug': s, 'phase': stages[s].phase, 'status': 'pending', 'reason': None, 'reviews': 0, 'reopens': 0}
                   for s in order],
        'current': None, 'approvals': old['approvals'] if placeholder else [], 'nudges': 0, 'progress_mark': '', 'paused': None,
        'stuck_reason': None, 'started_at': state.now(), 'documents': None}
    state.save(project, run)  # saved first: an interrupt before the list leaves every document unknown
    _docs(documents.begin, project, run, order, stages, documents.read_code(project))
    state.save(project, run)
    print(f'Started a {args.work_type} run with {len(order)} stages. Next: solis run next')
    return 0


# Printed with the list because the composer picks from this output; without it a small page got the 28-stage mvp.
HOW_TO_PICK = """
How to pick (by size and risk; new code alone is not a reason for a bigger one; when two fit, take the smaller):
- express: one small, clear thing described in a sentence or two (a to-do page, a script, a small API, one screen)
- bugfix, refactor, security-patch, infra, deploy: when the request is that kind of change
- poc: only to find out whether something is possible
- mvp: a new product with several features, or open questions about who it is for
- feature, classic, enterprise: a feature in a real product whose design others depend on"""


def work_types(root) -> int:
    for name, wt in graph.load_work_types(root).items():
        print(f'{name} ({wt.get("depth", "")}): {wt["description"]}')
    print(HOW_TO_PICK)
    return 0


def _reviewed(run, stage, root) -> bool:
    """True when the stage has a reviewer in this run: the work type may drop it (no_review)."""
    return bool(stage.reviewer) and stage.slug not in graph.no_review(graph.load_work_types(root), run.get('work_type'))


def describe(project, run, slug, stages, root) -> dict:
    s = stages[slug]
    reviewed = _reviewed(run, s, root)
    lead = s.lead or 'conductor'
    info = {'stage': slug, 'phase': s.phase, 'file': str(s.path.resolve()),
            'lead': lead if lead == 'conductor' else f'solis-{lead}', 'mode': s.mode,
            'reviewer': s.reviewer if reviewed else None,
            'reviewer_max_iterations': s.reviewer_max_iterations if reviewed else None,
            'produces': [documents_view.item(project, run, a, documents.artifact_path(project, s, a)) for a in s.produces],
            'consumes': documents_view.consumed(project, run, stages, s),
            'outdated_outputs': documents_view.optional_items(project, run, stages, slug),
            'plugin_root': str(Path(root).resolve().parent)}
    if slug == 'state-init':
        info.update(run_id=run['run_id'], outdated_documents=run.get('documents') or [],
                    check='failed' if run.get('documents') is None else 'ok')
    return info


def _stuck_line(run) -> str:
    return (f'The run is stuck: {run.get("stuck_reason") or "the reason was not recorded"}. '
            'Tell the user what stopped, and when they say so run: solis run continue')


def next_stage(project, run, as_json, root) -> int:
    if run['status'] == 'done':
        print('The run is finished. Every stage is done.')
        return 0
    if run['status'] == 'waiting' and run['waiting_for'] == HELPER_WAIT:
        print('The run is waiting for a helper agent to report. When it reports, run: solis run continue')
        return 1
    if run['status'] == 'waiting':
        print(f'The run is waiting for the user: {run["waiting_for"]}. After they answer, run: solis run continue')
        return 1
    if run['status'] == 'stuck':
        print(_stuck_line(run))
        return 1
    active = [s for s in run['stages'] if s['status'] == 'active']
    stage = next((s for s in active if s['slug'] == run['current']), None) or (active[0] if active else None) \
        or next((s for s in run['stages'] if s['status'] == 'pending'), None)
    for s in active:  # exactly one stage is ever active
        if s is not stage:
            s['status'] = 'pending'
    run['status'], run['paused'] = 'running', None
    if stage is None:
        run['status'], run['current'] = 'done', None
        state.save(project, run)
        if run['work_type'] == 'setup':
            try:
                setup.record_done(project, setup.kind_from_detection(project), run['run_id'])
            except OSError as exc:  # the run is done either way
                print(f'Warning: could not record the setup in {state.folder_name(project)}/setup.yaml ({exc}).', file=sys.stderr)
        print('No stages are left. The run is finished.')
        return 0
    stage['status'], run['current'] = 'active', stage['slug']
    state.save(project, run)
    info = describe(project, run, stage['slug'], graph.load_stages(root), root)
    if as_json:
        print(json.dumps(info, indent=2))
    else:
        print(f'Stage: {info["stage"]} ({info["phase"]}). Read "{info["file"]}" and follow it. Lead: {info["lead"]}, '
              f'mode: {info["mode"]}' + (f', reviewer: {info["reviewer"]}' if info['reviewer'] else '') + '.')
        for label, items in (('Writes', info['produces']), ('Reads', info['consumes'])):
            if items:
                print(f'{label}: ' + ', '.join(i['path'] for i in items))
        for i in info['consumes'] + info['produces'] + info['outdated_outputs']:
            if 'changed_since' in i:
                print(f'Changed since it was written: {i["path"]} ({_changed_note(i["changed_since"], i["changed_count"])})')
        if info.get('outdated_documents'):
            print('Outdated documents: ' + '; '.join(
                f'{e["path"]} ({_changed_note(e.get("changed"), e.get("changed_count"))})' for e in info['outdated_documents']))
    return 0


def _skip_problem(run, slug, stages):
    """(exit code, line) when the stage cannot be skipped now, else None."""
    stage = _find(run, slug)
    if stage is None:
        return 2, f'There is no stage "{slug}" in this run.'
    if stage['status'] not in ('pending', 'active'):
        return 1, f'The stage {slug} is already {stage["status"]}.'
    found = stages.get(slug)
    if not found or found.execution != 'CONDITIONAL':
        return 1, f'The stage {slug} always runs and cannot be skipped.'
    return None


def skip(project, run, args, root) -> int:
    stages = graph.load_stages(root)
    slugs = list(dict.fromkeys(args.slugs))
    for slug in slugs:  # all or none: the first refusal changes nothing
        bad = _skip_problem(run, slug, stages)
        if bad:
            print(bad[1])
            return bad[0]
    for slug in slugs:
        _find(run, slug).update(status='skipped', reason=args.reason)
        if run['current'] == slug:
            run['current'] = None
    if run['status'] == 'stuck':  # progress: the stop hook may nudge again
        run.update(status='running', nudges=0, stuck_reason=None)
    state.save(project, run)
    _docs(documents.wrap_up, project, run)
    for slug in slugs:
        print(f'Skipped {slug}: {args.reason}')
    return 0


def review(project, run, slug, root) -> int:
    stage = _find(run, slug)
    if stage is None:
        print(f'There is no stage "{slug}" in this run.')
        return 2
    if stage['status'] != 'active':
        print(f'The stage {slug} is {stage["status"]}, and reviews are counted only for the active stage. '
              'Run: solis run next')
        return 1
    found = graph.load_stages(root)[slug]
    if not _reviewed(run, found, root):
        print(f'The stage {slug} has no reviewer in this run, so there is no review to count.')
        return 1
    used, limit = stage.get('reviews', 0), found.reviewer_max_iterations
    if used >= limit:  # changes nothing: the stage goes on with what is open listed
        print(f'The review limit for {slug} is used up ({limit} rounds): stop reviewing, fix what is clear, list what '
              f'is still open in the stage summary, then run: solis run done {slug}')
        return 1
    stage['reviews'] = used + 1
    state.save(project, run)
    print(f'Review round {used + 1} of {limit} for {slug}.')
    return 0


def done(project, run, args, root, env) -> int:
    stage = _find(run, args.slug)
    if stage is None:
        print(f'There is no stage "{args.slug}" in this run.')
        return 2
    if stage['status'] != 'active':
        print(f'The stage {args.slug} is {stage["status"]}, and only the active stage can be marked done. '
              'Run: solis run next')
        return 1
    stages = graph.load_stages(root)
    problems = gate.check(project, stages[args.slug], root)
    if args.slug == 'state-init':
        gate_problems = _docs(documents_gate.check_problems, project, run)
        if gate_problems is None:  # the check failed: nothing is settled, so every document reads as unknown
            run['documents'] = None
        problems += gate_problems or []
    if problems:
        print(f'The stage {args.slug} is not done yet:')
        for p in problems:
            print(f'- {p}')
        return 1
    line = _docs(documents_gate.settled_line, project, run) if args.slug == 'state-init' else None
    stage['status'] = 'done'
    _docs(documents.done, project, run, args.slug, stages)
    _clear_marks(run)
    run.update(current=None, nudges=0)
    if run['status'] == 'stuck':  # progress: the stop hook may nudge again
        run.update(status='running', nudges=0, stuck_reason=None)
    strict = (profile.read(paths.solis_home(env)) or {}).get('approvals') == 'strict'
    if strict:
        run.update(status='waiting', waiting_for=f'Stage {args.slug} is done. Say continue to go on, or tell me what to change.')
    state.save(project, run)
    _docs(documents.wrap_up, project, run)
    if line:
        print(f'Tell the user now, in this one line: "{line}"')
    if strict:
        print(f'The stage {args.slug} is done. The run is now waiting for the user: '
              'ask them to say continue or what to change, then run: solis run continue')
    else:
        print(f'The stage {args.slug} is done. Next: solis run next')
    return 0


def wait(project, run, question, helper=False) -> int:
    if run['status'] == 'done':
        print('The run is finished, so there is nothing to wait for.')
        return 1
    if helper:
        question = HELPER_WAIT
    elif not question:
        print('Name the question for the user: solis run wait "<question>". For a helper agent: solis run wait --helper')
        return 2
    if not helper:  # the refused send-backs are now put to the user; their answer grants one more each
        for s in run['stages']:
            if s.get('reopen_asked'):
                s['reopen_put'] = True
    run['status'], run['waiting_for'] = 'waiting', question
    state.save(project, run)
    if helper:
        print('Waiting for a helper. End your turn now without a message to the user. When the helper reports, run: solis run continue')
        return 0
    # said here, right before the reply is written: a rule in a stage file did not stop a long report around the question
    print('Waiting for the user. End your turn now. Reply with the question you just recorded and nothing else: no heading, '
          'recap, list or notes, unless the stage file tells you to show something with it. When they answer, run: '
          'solis run continue')
    return 0


def pause(project, run, reason) -> int:
    if run['status'] != 'running':
        print(f'The run is {run["status"]}, so there is nothing to pause.')
        return 1
    run.update(status='paused', paused={'reason': 'user', 'at': state.now(), **({'note': reason} if reason else {})})
    state.save(project, run)
    print('Paused. When the user says to go on, run: solis run next')
    return 0


def resume(project, run) -> int:
    if run['status'] not in ('waiting', 'paused', 'stuck'):
        print(f'The run is {run["status"]}, so there is nothing to continue.')
        return 1
    # a wait with a question sets reopen_put; a done, reopen, helper wait or stop never does, so only that answer grants
    answered = run['status'] == 'waiting' and run['waiting_for'] not in (None, HELPER_WAIT)
    for s in run['stages']:
        if answered and s.pop('reopen_put', False):  # else the marks wait for the answer
            s.pop('reopen_asked', None)
            s['reopen_limit'] = s.get('reopen_limit', REOPEN_MAX) + 1
    run.update(status='running', waiting_for=None, nudges=0, paused=None, stuck_reason=None)
    state.save(project, run)
    print('Carrying on. Next: solis run next')
    return 0


def _clear_marks(run) -> None:
    """Drop the send-back marks: a later question or continue must not grant a send-back the user never answered."""
    for s in run['stages']:
        s.pop('reopen_asked', None)
        s.pop('reopen_put', None)


def reopen(project, run, args, root) -> int:
    stage = _find(run, args.slug)
    if stage is None:
        print(f'There is no stage "{args.slug}" in this run.')
        return 2
    if stage['status'] != 'done':
        print(f'The stage {args.slug} is {stage["status"]}, and only a finished stage can be reopened.')
        return 1
    limit = stage.get('reopen_limit', REOPEN_MAX)
    if stage.get('reopens', 0) >= limit:
        stage['reopen_asked'] = True  # `reopen_put` follows once `solis run wait "<question>"` asks the user
        state.save(project, run)
        print(f'The stage {args.slug} has been sent back {limit} times already. Ask the user what to do with: '
              'solis run wait "<question>"; when they answer, run: solis run continue, and reopen again only on a yes')
        return 1
    stage['reopens'] = stage.get('reopens', 0) + 1
    later = False
    for s in run['stages']:
        later = later or s is stage
        if later and s['status'] != 'skipped' or s['status'] == 'active':
            s['status'] = 'pending'
            s['reviews'] = 0  # rebuilt work gets its own review rounds
    _clear_marks(run)
    stage['reason'] = args.reason
    dropped = {s['slug'] for s in run['stages'][run['stages'].index(stage):]}  # a second pass asks again
    run['approvals'] = [a for a in run['approvals'] if not isinstance(a, dict) or a.get('stage') not in dropped]
    _docs(documents.reopened, project, run, graph.load_stages(root), dropped)
    run.update(current=None, status='running', waiting_for=None, paused=None)
    state.save(project, run)
    print(f'Sent the work back to {args.slug}. Next: solis run next')
    return 0


def approve(project, run, args, env) -> int:
    said = args.said.strip()
    if args.kind not in approvals.KINDS:
        print(f'I do not know the approval kind "{args.kind}". It is one of: ' + ', '.join(approvals.KINDS) + '.')
        return 2
    if not said:
        print('An approval must carry the words the user said. Add them with --said "TEXT".')
        return 2
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in args.target.strip()):  # a target is one name: a line break could fake an output line
        print('The --target must be one plain name, with no line break or other control character.')
        return 2
    target = args.target.strip()
    if args.kind == 'install' and not target:
        print('An install approval is for one tool. Name it with --target NAME (the MCP server, plugin or marketplace '
              'source), once for each tool the user said yes to.')
        return 2
    problem = approvals.said_problem(project, said, env)
    if problem:
        print(problem)
        return 1
    run = run or {'schema': state.SCHEMA, 'run_id': 'approvals-only', 'request': '', 'work_type': '', 'status': 'done',
                  'waiting_for': None, 'stages': [], 'current': None, 'approvals': [], 'nudges': 0,
                  'progress_mark': '', 'paused': None, 'started_at': state.now()}
    run['approvals'].append({'kind': args.kind, 'said': said, 'stage': run['current'], 'at': state.now(),
                             **({'target': target} if args.kind == 'install' else {})})
    state.save(project, run)
    print(f'Recorded the approval to {args.kind}' + (f' {target}.' if args.kind == 'install' else '.'))
    return 0


def status(run, as_json) -> int:
    done, total = _counts(run)
    if as_json:
        print(json.dumps({'work_type': run['work_type'], 'request': run['request'], 'status': run['status'],
                          'done': done, 'total': total, 'current': run['current'], 'waiting_for': run['waiting_for'],
                          'then_request': run.get('then_request'), 'stages': run['stages']}, indent=2))
        return 0
    text = f'This is a {run["work_type"]} run: {done} of {total} stages are done. '
    text += f'The current stage is {run["current"]}. ' if run['current'] else 'No stage is active right now. '
    text += _stuck_line(run) if run['status'] == 'stuck' else f'The run is {run["status"]}.'
    if run['waiting_for'] == HELPER_WAIT:
        text += ' It is waiting for a helper agent to report.'
    elif run['waiting_for']:
        text += f' It is waiting for the user: {run["waiting_for"]}'
    print(text)
    print(f'The request: {run["request"]}')
    if run['status'] == 'done' and run['work_type'] == 'setup' and run.get('then_request'):
        print(f'Setup is done. Next: start the run for the request recorded at setup: "{run["then_request"]}"')
    return 0


def main(argv, *, env=None, root=None) -> int:
    utf8_console()
    env = os.environ if env is None else env
    root = Path(root) if root else PLUGIN_ROOT / 'lifecycle'
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    project = project_dir(env)
    try:
        if args.cmd == 'start':
            return start(project, args, root)
        if args.cmd == 'work-types':
            return work_types(root)
        run = state.load(project)
        if args.cmd == 'approve':
            return approve(project, run, args, env)
        if run is not None and not run['stages']:  # only approvals so far
            run = None
        if run is None:
            print(NO_RUN)
            return 0 if args.cmd == 'status' else 1
        known = graph.load_stages(root)
        for s in run['stages']:
            if s['slug'] not in known:
                raise state.StateError(f'The run state ({state.path(project)}) could not be read '
                                       f'(stage "{s["slug"]}" is not in the lifecycle).')
        if args.cmd == 'status':
            return status(run, args.json)
        if args.cmd == 'next':
            return next_stage(project, run, args.json, root)
        if args.cmd == 'skip':
            return skip(project, run, args, root)
        if args.cmd == 'done':
            return done(project, run, args, root, env)
        if args.cmd == 'review':
            return review(project, run, args.slug, root)
        if args.cmd == 'wait':
            return wait(project, run, args.question, args.helper)
        if args.cmd == 'pause':
            return pause(project, run, args.reason)
        if args.cmd == 'continue':
            return resume(project, run)
        if args.cmd == 'reopen':
            return reopen(project, run, args, root)
    except state.StateError as exc:
        print(f'{exc} Start over with: solis run start --replace ...')
        return 3
    except (miniyaml.YamlError, OSError) as exc:
        print(f'The lifecycle files could not be read ({exc}). Reinstall Solis.')
        return 3
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
