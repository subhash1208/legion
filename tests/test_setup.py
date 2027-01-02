import io, json, re, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine import run_cli, setup, setup_cli, skill_install, state
from installer import solis_cli


class Setup(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project = base / 'my project'
        self.project.mkdir()
        self.home = base / 'solis home'
        self.config = base / 'claude config'
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'SOLIS_HOME': str(self.home),
                    'CLAUDE_CONFIG_DIR': str(self.config)}

    def touch(self, rel, text=''):
        p = self.project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def test_missing_and_broken_files_read_empty(self):
        self.assertEqual(setup.load(self.project), {})
        for text in ('', '{bad', '- a'):
            self.touch('.solis/setup.yaml', text)
            self.assertEqual(setup.load(self.project), {}, text)

    def test_save_then_load(self):
        setup.save(self.project, {'answer': 'yes', 'skills': [
            {'name': 'solis-python', 'path': '.claude/skills/solis-python/SKILL.md', 'sha1': 'ab'}]})
        data = setup.load(self.project)
        self.assertEqual(data['schema'], 1)
        self.assertEqual(data['answer'], 'yes')
        self.assertEqual(data['skills'][0]['name'], 'solis-python')

    def test_has_code(self):
        self.assertFalse(setup.has_code(self.project))
        for rel in ('README.md', 'LICENSE', '.gitignore', 'docs/x.md', '.solis/x.py', '.claude/x.py',
                    'node_modules/a.js'):
            self.touch(rel)
        self.assertFalse(setup.has_code(self.project))
        self.touch('app.py')
        self.assertTrue(setup.has_code(self.project))

    def test_has_code_finds_nested_and_terraform(self):
        self.touch('services/api/main.py')
        self.assertTrue(setup.has_code(self.project))
        other = Path(tempfile.mkdtemp())
        (other / 'infra').mkdir()
        (other / 'infra' / 'main.tf').write_text('', encoding='utf-8')
        self.project = other
        self.assertTrue(setup.has_code(self.project))

    def test_has_code_new_suffixes_and_depth(self):
        self.touch('src/main/java/com/acme/App.java')
        self.touch('pom.xml')
        self.assertTrue(setup.has_code(self.project))
        for rel in ('include/a.hpp', 'lib/b.dart', 'web/c.vue', 'db/d.sql', 'x/e.exs'):
            other = Path(tempfile.mkdtemp())
            (other / rel).parent.mkdir(parents=True)
            (other / rel).write_text('', encoding='utf-8')
            self.assertTrue(setup.has_code(other), rel)
        deep = Path(tempfile.mkdtemp())
        (deep / 'a/b/c/d/e/f/g/h').mkdir(parents=True)
        (deep / 'a/b/c/d/e/f/g/h/x.py').write_text('', encoding='utf-8')
        self.assertTrue(setup.has_code(deep))
        too_deep = Path(tempfile.mkdtemp())
        (too_deep / 'a/b/c/d/e/f/g/h/i').mkdir(parents=True)
        (too_deep / 'a/b/c/d/e/f/g/h/i/y.py').write_text('', encoding='utf-8')
        self.assertFalse(setup.has_code(too_deep))
        docs = Path(tempfile.mkdtemp())
        (docs / 'docs/a/b/c/d/e/f/g').mkdir(parents=True)
        (docs / 'docs/a/b/c/d/e/f/g/x.py').write_text('', encoding='utf-8')
        self.assertFalse(setup.has_code(docs))

    def test_kind_from_detection(self):
        self.assertIsNone(setup.kind_from_detection(self.project))
        f = '.solis/initialization/workspace-detection/workspace-detection.md'
        self.touch(f, 'kind: brownfield\n\n## Classification\n')
        self.assertEqual(setup.kind_from_detection(self.project), 'brownfield')
        self.touch(f, 'Classification\nkind: greenfield\n')
        self.assertIsNone(setup.kind_from_detection(self.project))

    def test_status_json_has_no_offered_and_decline_is_gone(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = setup_cli.main(['status', '--json'], env=self.env)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), {'set_up': False, 'kind': None, 'answer': None,
                                                      'has_code': False})
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(setup_cli.main(['decline'], env=self.env), 2)
            self.assertEqual(solis_cli.main(['setup', 'decline'], env=self.env), 2)
        self.assertFalse(setup.path(self.project).exists())

    def test_solis_cli_reaches_setup(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(solis_cli.main(['setup', 'status'], env=self.env), 0)
            self.assertEqual(solis_cli.main(['setup', '--help'], env={}), 0)

    def test_finished_setup_run_marks_set_up(self):
        life = Path(__file__).resolve().parent.parent / 'lifecycle'

        def cli(*argv):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                return run_cli.main(list(argv), env=self.env)

        self.assertEqual(cli('start', '--work-type', 'setup', '--request', 'study this project'), 0)
        while True:
            # `next` prints plain text, not JSON, once no stages are left
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                run_cli.main(['next', '--json'], env=self.env)
            if not out.getvalue().lstrip().startswith('{'):
                break
            info = json.loads(out.getvalue())
            slug = info['stage']
            if slug in ('stack-selection', 'tool-suggestions'):
                self.assertEqual(cli('skip', slug, '--reason', 'test'), 0)
                continue
            if slug == 'skill-generation':
                self.touch(f'{skill_install.drafts_rel(self.project)}/solis-python/SKILL.md',
                           f'---\nname: solis-python\ndescription: Rules for solis-python\n---\n'
                           '<!-- solis-skill: generated by /solis:setup-project on 2026-12-05; edit freely, rerun keeps your edits -->\n'
                           '# solis-python\n\n- rule one\n\n'
                           '## Sources\n\n- https://example.org (read 2026-12-05)\n')
                skill_install.install(self.project, 'yes')  # writes generated-skills.md itself
            for item in info['produces']:
                if item['artifact'] == 'generated-skills':
                    continue
                if slug == 'workspace-detection':
                    body = 'kind: brownfield\n\n## Classification\n\nWritten for the test.\n'
                else:
                    template = life / 'templates' / f'{item["artifact"]}.md'
                    heads = re.findall(r'^## (.*)$', template.read_text(encoding='utf-8'), re.M) if template.exists() else []
                    body = '# Notes\n\n' + ''.join(f'## {h}\n\nWritten for the test.\n\n' for h in heads) + 'Done.\n'
                self.touch(item['path'], body)
            self.assertEqual(cli('done', slug), 0, slug)

        data = setup.load(self.project)
        self.assertEqual(data['kind'], 'brownfield')
        self.assertTrue(data['set_up_at'])

    def test_source_file_in_skipped_dir_does_not_count(self):
        self.touch('docs/x.py')
        self.touch('vendor/y.go')
        self.assertFalse(setup.has_code(self.project))

    def test_has_code_max_depth_boundary(self):
        at = setup.MAX_DEPTH
        self.touch('/'.join(['d'] * at) + '/ok.py')
        self.assertTrue(setup.has_code(self.project))
        other = Path(tempfile.mkdtemp())
        deeper = other.joinpath(*['d'] * (at + 1))
        deeper.mkdir(parents=True)
        (deeper / 'no.py').write_text('', encoding='utf-8')
        self.assertFalse(setup.has_code(other))

    def test_record_done_keeps_first_set_up_at_for_the_same_run(self):
        setup.record_done(self.project, 'brownfield', 'run-1')
        data = setup.load(self.project)
        data['set_up_at'] = '2026-01-01T00:00:00+00:00'
        setup.save(self.project, data)
        setup.record_done(self.project, 'brownfield', 'run-1')
        self.assertEqual(setup.load(self.project)['set_up_at'], '2026-01-01T00:00:00+00:00')
        setup.record_done(self.project, 'brownfield', 'run-2')
        self.assertNotEqual(setup.load(self.project)['set_up_at'], '2026-01-01T00:00:00+00:00')

    def test_unwritable_setup_record_is_a_warning_not_a_traceback(self):
        from unittest import mock
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run_cli.main(['start', '--work-type', 'setup', '--request', 'x'], env=self.env), 0)
        run = state.load(self.project)
        for s in run['stages']:
            s['status'] = 'done'
        state.save(self.project, run)
        err, out = io.StringIO(), io.StringIO()
        with mock.patch.object(setup, 'save', side_effect=OSError('disk full')), redirect_stdout(out), redirect_stderr(err):
            code = run_cli.main(['next'], env=self.env)
        self.assertEqual(code, 0)
        self.assertEqual(state.load(self.project)['status'], 'done')
        self.assertIn('could not record', err.getvalue())
        self.assertEqual(len(err.getvalue().strip().splitlines()), 1)

    def test_record_done(self):
        setup.record_done(self.project, 'brownfield')
        data = setup.load(self.project)
        self.assertEqual(data['kind'], 'brownfield')
        self.assertTrue(data['set_up_at'])


if __name__ == '__main__':
    unittest.main()
