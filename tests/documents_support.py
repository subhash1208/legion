"""Shared setup for the documents tests: temp folders with their own SOLIS_HOME, HOME and USERPROFILE, and a few run helpers."""
import itertools, json, os, shutil, tempfile, unittest
from pathlib import Path
from unittest import mock

from engine import code_version, documents, graph, run_cli, state

LIFE = Path(__file__).resolve().parents[1] / 'lifecycle'
STAGES = graph.load_stages(LIFE)
COUNT = itertools.count(1)
INTENT = ('ideation', 'intent-capture', 'intent-statement')
SPEC = ('construction', 'functional-design', 'functional-spec')
ARCH = ('inception', 'reverse-engineering', 'architecture')
API = ('inception', 'reverse-engineering', 'api-documentation')
STRUCT = ('inception', 'reverse-engineering', 'code-structure')
TECH = ('inception', 'reverse-engineering', 'technology-stack')
REQ = ('inception', 'requirements-analysis', 'requirements')
QUEST = ('inception', 'requirements-analysis', 'requirements-analysis-questions')
HEX16 = r'^[0-9a-f]{16}$'
PLAN_TEXT = '# Code generation plan\n\n' + ''.join(f'## {h}\n\nWritten.\n\n' for h in (
    'Summary', 'Checks', 'Assumptions', 'Testing Contract', 'Plan Approval'))


def warnings(err):
    return [ln for ln in err.splitlines() if ln.strip()]


class Project(unittest.TestCase):
    """One temp base per test: HOME, USERPROFILE and SOLIS_HOME point inside it, the project is 'my project N'."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, True)
        env = mock.patch.dict(os.environ, {'HOME': str(self.base / 'home'), 'USERPROFILE': str(self.base / 'home'),
                                           'SOLIS_HOME': str(self.base / 'solis')})
        (self.base / 'home').mkdir()
        env.start()
        self.addCleanup(env.stop)
        self.fresh()

    def fresh(self):
        self.project = self.base / f'my project {next(COUNT)}'
        self.project.mkdir()
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'SOLIS_HOME': str(self.base / 'solis'),
                    'HOME': str(self.base / 'home'), 'USERPROFILE': str(self.base / 'home')}

    def path_of(self, parts):
        """The project-relative path of a document, as the run lists it (the Solis folder, then phase, slug, file)."""
        phase, slug, artifact = parts
        return f'{state.folder_name(self.project)}/{phase}/{slug}/{artifact}.md'

    def put(self, rel, data=b'x = 1\n'):
        p = self.project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p.relative_to(self.project).as_posix()

    def doc(self, parts, text='# doc\n'):
        """Writes <solis folder>/<phase>/<slug>/<artifact>.md and returns its project-relative path."""
        phase, slug, artifact = parts
        return self.put(f'{state.folder_name(self.project)}/{phase}/{slug}/{artifact}.md', text.encode('utf-8'))

    def stamp(self, *paths):
        """Stamps documents as an older run that finished: each path's stage is done, then the run is finished."""
        old = {'run_id': 'old-run', 'started_at': '2027-01-01T00:00:00',
               'code_version': code_version.save(self.project, code_version.files(self.project))}
        for slug in sorted({p.split('/')[-2] for p in paths}):
            documents.done(self.project, old, slug, STAGES)
        documents.finish(self.project, old)

    def cli(self, *argv):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run_cli.main(list(argv), env=self.env)
        return code, out.getvalue(), err.getvalue()

    def start(self, wt='bugfix', *extra):
        return self.cli('start', '--work-type', wt, '--request', 'fix the login', '--without-setup', *extra)

    def run_state(self):
        return state.load(self.project)

    def stored(self):
        return self.run_state()['documents']

    def stored_by_path(self):
        return {d['path']: d for d in self.stored()}

    def stage(self, slug):
        return next(s['status'] for s in self.run_state()['stages'] if s['slug'] == slug)

    def edit_stages(self, fn):
        run = self.run_state()
        for s in run['stages']:
            fn(s)
        run['current'] = None
        state.save(self.project, run)

    def reach(self, slug):
        """Activates stages until slug; the stages before it count as done without their gate (gates have their own tests)."""
        for _ in range(30):
            info = json.loads(self.cli('next', '--json')[1])
            if info['stage'] == slug:
                return info
            self.edit_stages(lambda s, name=info['stage']: s.update(status='done') if s['slug'] == name else None)
        self.fail(f'never reached {slug}')

    def complete(self, slug):
        """Writes every produced artifact of a stage, as the stage would, with the sections its gate asks for."""
        phase = STAGES[slug].phase
        for name in STAGES[slug].produces:
            name = name if isinstance(name, str) else name['artifact']
            if name == 'traceability':
                self.put(f'{state.folder_name(self.project)}/{phase}/{slug}/traceability.json', b'{}\n')
            elif name == 'code-generation-plan':
                self.doc((phase, slug, name), PLAN_TEXT)
            else:
                self.doc((phase, slug, name))

    def finish(self, last='code-generation', build=None):
        """Ends the run: the stages after `last` count as done, then `last` is done through the real command.
        `build` runs while `last` is active, so the code it writes is the run's own build."""
        names = [s['slug'] for s in self.run_state()['stages']]
        after = names[names.index(last) + 1:]
        self.edit_stages(lambda s: s.update(status='done') if s['slug'] in after else None)
        self.reach(last)
        if build:
            build()
        self.complete(last)
        code, out, err = self.cli('done', last)
        self.assertEqual((code, warnings(err)), (0, []), out + err)
        self.assertEqual(self.stage(last), 'done')

    def block_stamps(self):
        """Makes the stamps file a folder, so every write of it fails while reads see no stamps."""
        path = state.folder(self.project) / 'documents.json'
        if path.is_file():
            path.unlink()
        path.mkdir(parents=True, exist_ok=True)

    def gate_path(self):
        return state.folder(self.project) / 'initialization' / 'state-init' / 'documents-check.md'

    def read_lines(self):
        """The `- read` lines the gate wants: one per changed file of each listed entry, and one code file when unknown."""
        code = sorted(code_version.files(self.project) or {})
        out, seen = [], set()
        for d in self.stored() or []:
            if d.get('written_again_by'):
                continue
            for p in (d['changed'] if d['changed'] is not None else code[:1]):
                if p not in seen:
                    seen.add(p)
                    out.append(f'- read {p}: I opened it and compared it with the documents')
        return out

    def check(self, lines, run_line=True, reads=True):
        """Writes documents-check.md (run line, then the read lines, then lines) and runs `done state-init`."""
        gate = self.gate_path()
        gate.parent.mkdir(parents=True, exist_ok=True)
        head = [f'run: {self.run_state()["run_id"]}'] if run_line else []
        if lines is None:
            gate.unlink(missing_ok=True)
        else:
            body = (self.read_lines() if reads else []) + lines
            gate.write_text('\n'.join(head + body) + '\n', encoding='utf-8')
        return self.cli('done', 'state-init')

    def write_requirements(self):
        self.doc(REQ, '# Requirements\n\nR1: login works.\n')
        self.doc(QUEST, 'No questions.\n')

    def stale_pair(self):
        """An intent and a spec stamped by an older run, then the code changed."""
        self.put('app.py')
        paths = [self.doc(INTENT, 'we want X\n'), self.doc(SPEC, 'spec one\n')]
        self.stamp(*paths)
        self.put('app.py', b'x = 2\n')
        return paths
