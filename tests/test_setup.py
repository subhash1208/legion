import io, json, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine import setup, setup_cli
from installer import legion_cli


class Setup(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project = base / 'my project'
        self.project.mkdir()
        self.home = base / 'legion home'
        self.config = base / 'claude config'
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'LEGION_HOME': str(self.home),
                    'CLAUDE_CONFIG_DIR': str(self.config)}

    def touch(self, rel, text=''):
        p = self.project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def test_missing_and_broken_files_read_empty(self):
        self.assertEqual(setup.load(self.project), {})
        for text in ('', '{bad', '- a'):
            self.touch('.legion/setup.yaml', text)
            self.assertEqual(setup.load(self.project), {}, text)

    def test_save_then_load(self):
        setup.save(self.project, {'answer': 'yes', 'skills': [
            {'name': 'legion-python', 'path': '.claude/skills/legion-python/SKILL.md', 'sha1': 'ab'}]})
        data = setup.load(self.project)
        self.assertEqual(data['schema'], 1)
        self.assertEqual(data['answer'], 'yes')
        self.assertEqual(data['skills'][0]['name'], 'legion-python')

    def test_has_code(self):
        self.assertFalse(setup.has_code(self.project))
        for rel in ('README.md', 'LICENSE', '.gitignore', 'docs/x.md', '.legion/x.py', '.claude/x.py',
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

    def test_kind_from_detection(self):
        self.assertIsNone(setup.kind_from_detection(self.project))
        f = '.legion/initialization/workspace-detection/workspace-detection.md'
        self.touch(f, 'kind: brownfield\n\n## Classification\n')
        self.assertEqual(setup.kind_from_detection(self.project), 'brownfield')
        self.touch(f, 'Classification\nkind: greenfield\n')
        self.assertIsNone(setup.kind_from_detection(self.project))

    def test_status_json_and_decline(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = setup_cli.main(['status', '--json'], env=self.env)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), {'set_up': False, 'kind': None, 'answer': None,
                                                      'offered': None, 'has_code': False})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(setup_cli.main(['decline'], env=self.env), 0)
        self.assertEqual(setup.load(self.project)['offered'], 'declined')

    def test_legion_cli_reaches_setup(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(legion_cli.main(['setup', 'status'], env=self.env), 0)
            self.assertEqual(legion_cli.main(['setup', '--help'], env={}), 0)

    def test_record_done(self):
        setup.record_done(self.project, 'brownfield')
        data = setup.load(self.project)
        self.assertEqual(data['kind'], 'brownfield')
        self.assertTrue(data['set_up_at'])


if __name__ == '__main__':
    unittest.main()
