import json, os, re, tempfile, unittest
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import mock

from installer import floor
from installer.runner import Result, Runner
from installer.steps import Context, Options, Status
from installer.ui import Ui

WELL_FORMED = re.compile(r'^(Bash|PowerShell|Read|Edit|Write)\(.+\)$')


def glob_re(pattern: str) -> re.Pattern:
    """Gitignore-style: ** crosses folders, * stays inside one."""
    out, i = '', 0
    while i < len(pattern):
        if pattern.startswith('**/', i): out += '(?:.*/)?'; i += 3
        elif pattern.startswith('**', i): out += '.*'; i += 2
        elif pattern[i] == '*': out += '[^/]*'; i += 1
        else: out += re.escape(pattern[i]); i += 1
    return re.compile(out + '$')


PIN = 'C:/Py314/python.exe'


class PyRunner(Runner):
    """No real programs: python3 and the pinned exe answer --version; `-c` prints sys.executable."""
    def __init__(self, exe=PIN, version='Python 3.14.0', pinned_version=None):
        self.exe, self.version, self.pinned_version = exe, version, pinned_version or version

    def run(self, argv, *, changes=False, timeout=600, env=None):
        if argv[0] == 'mise': return Result(127, '', 'mise not found')
        if '-c' in argv: return Result(0, self.exe + '\n', '')
        return Result(0, (self.pinned_version if argv[0] == self.exe else self.version) + '\n', '')


def env_of(home: Path) -> dict:
    return {'CLAUDE_CONFIG_DIR': str(home), 'SOLIS_HOME': str(home.parent / 'solis')}


def ctx(home: Path, dry_run=False, runner=None, env=None) -> Context:
    return Context(Ui(True, False, out=lambda s: None), runner or PyRunner(), env or env_of(home),
                   Options(assume_yes=True, dry_run=dry_run))


class FloorData(unittest.TestCase):
    def test_no_rule_ends_in_backslash_paren(self):
        # Claude Code drops a rule such as PowerShell(... C:\) when it rewrites settings (seen live)
        self.assertFalse([r for r in floor.floor_rules() if r.endswith('\\)')])

    def test_every_category_has_bash_and_powershell_rules(self):
        data = floor.load_floor()
        for cat in ('wipe', 'force_push', 'pipe_to_shell'):
            self.assertTrue(any(r.startswith('Bash(') for r in data[cat]), cat)
            self.assertTrue(any(r.startswith('PowerShell(') for r in data[cat]), cat)
        self.assertTrue(any(r.startswith('Read(') for r in data['secrets']))
        weak = data['weaken_permissions']
        self.assertTrue(any(r.startswith('Edit(') and 'settings*.json' in r for r in weak))
        self.assertTrue(any('--dangerously-skip-permissions' in r for r in weak))
        # Edit rules cover Write and shell redirects/tee (docs); a Write(path) rule would never match
        self.assertTrue(any(r.startswith('Edit(') and r.endswith('.solis/security.json)') for r in weak))
        self.assertIn('Edit(~/.solis/python)', weak)

    def test_secret_rules_block_env_but_not_example(self):
        res = [glob_re(r[5:-1]) for r in floor.load_floor()['secrets'] if r.startswith('Read(')]
        hit = lambda p: any(x.match(p) for x in res)
        for p in ('.env', 'a/.env', '.env.local', '.env.production', 'x/.env.test'): self.assertTrue(hit(p), p)
        self.assertFalse(hit('.env.example'))
        self.assertFalse(hit('a/.env.example'))

    def test_force_with_lease_not_denied(self):
        for r in floor.load_floor()['force_push']:
            self.assertNotIn('lease', r)
            self.assertFalse(r.startswith(('Bash(git push --force*', 'PowerShell(git push --force*')), r)

    def test_all_rules_are_well_formed(self):
        rules = [r for v in floor.load_floor().values() for r in v]
        self.assertEqual(len(rules), len(set(rules)))
        for r in rules: self.assertRegex(r, WELL_FORMED)


class Merge(unittest.TestCase):
    def test_merge_adds_only_missing_and_keeps_order(self):
        s, added = floor.merge_floor({'permissions': {'deny': ['Bash(x)']}}, ['Bash(x)', 'Read(y)'])
        self.assertEqual(s['permissions']['deny'], ['Bash(x)', 'Read(y)'])
        self.assertEqual(added, ['Read(y)'])

    def test_merge_keeps_other_keys(self):
        src = {'model': 'm', '//note': 'keep', 'permissions': {'allow': ['A'], 'defaultMode': 'default'}}
        s, _ = floor.merge_floor(src, ['Read(y)'])
        self.assertEqual({k: v for k, v in s.items() if k != 'permissions'}, {'model': 'm', '//note': 'keep'})
        self.assertEqual(s['permissions']['allow'], ['A'])
        self.assertEqual(s['permissions']['defaultMode'], 'default')
        self.assertNotIn('deny', src['permissions'])  # input not mutated

    def test_merge_second_time_adds_nothing(self):
        s, _ = floor.merge_floor({}, floor.floor_rules())
        s2, added = floor.merge_floor(s, floor.floor_rules())
        self.assertEqual(added, [])
        self.assertEqual(s, s2)

    def test_merge_rejects_bad_shapes(self):
        for bad in ({'permissions': []}, {'permissions': {'deny': 'x'}}):
            with self.assertRaises(floor.FloorError): floor.merge_floor(bad, ['Read(y)'])


class ForkSubagent(unittest.TestCase):
    KEY = 'CLAUDE_CODE_FORK_SUBAGENT'

    def test_added_when_absent(self):
        s, added = floor.merge_fork({'model': 'm'})
        self.assertEqual(s['env'], {self.KEY: '0'})
        self.assertTrue(added)

    def test_other_env_keys_kept(self):
        s, added = floor.merge_fork({'env': {'FOO': '1'}})
        self.assertEqual(s['env'], {'FOO': '1', self.KEY: '0'})
        self.assertTrue(added)

    def test_user_value_left_alone(self):
        for value in ('1', '0', ''):
            src = {'env': {self.KEY: value}}
            s, added = floor.merge_fork(src)
            self.assertEqual(s, src)
            self.assertFalse(added)

    def test_second_time_changes_nothing(self):
        s, _ = floor.merge_fork({})
        s2, added = floor.merge_fork(s)
        self.assertEqual(s, s2)
        self.assertFalse(added)

    def test_input_not_mutated_and_bad_shape_refused(self):
        src = {'env': {'FOO': '1'}}
        floor.merge_fork(src)
        self.assertNotIn(self.KEY, src['env'])
        with self.assertRaises(floor.FloorError):
            floor.merge_fork({'env': []})


class StepTests(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.home = Path(self._t.name) / 'claude'
        self.home.mkdir()
        self.f = self.home / 'settings.json'
        self.bak = self.home / 'settings.json.solis-backup'

    def test_step_creates_missing_file(self):
        o = floor.step_floor(ctx(self.home))
        self.assertIs(o.status, Status.DONE)
        self.assertEqual(json.loads(self.f.read_text('utf-8'))['permissions']['deny'],
                         floor.floor_rules() + floor.custom_rules(env_of(self.home)))
        self.assertFalse(self.bak.exists())

    def test_step_empty_file_treated_as_empty_object(self):
        self.f.write_text('')
        self.assertIs(floor.step_floor(ctx(self.home)).status, Status.DONE)
        self.assertIn('deny', json.loads(self.f.read_text('utf-8'))['permissions'])

    def test_step_accepts_bom(self):
        self.f.write_bytes(b'\xef\xbb\xbf{"model":"m"}')
        self.assertIs(floor.step_floor(ctx(self.home)).status, Status.DONE)
        self.assertEqual(json.loads(self.f.read_text('utf-8'))['model'], 'm')

    def test_step_backs_up_once_then_writes(self):
        orig = b'{"model": "m", "//note": "keep"}'
        self.f.write_bytes(orig)
        floor.step_floor(ctx(self.home))
        self.assertEqual(self.bak.read_bytes(), orig)
        data = json.loads(self.f.read_text('utf-8'))
        self.assertEqual((data['model'], data['//note']), ('m', 'keep'))

    def test_step_second_run_is_already_and_writes_nothing(self):
        self.f.write_text('{"model": "m"}')
        floor.step_floor(ctx(self.home))
        before = (self.f.read_bytes(), self.f.stat().st_mtime_ns, self.bak.read_bytes(), self.bak.stat().st_mtime_ns)
        o = floor.step_floor(ctx(self.home))
        self.assertIs(o.status, Status.ALREADY)
        self.assertEqual(before, (self.f.read_bytes(), self.f.stat().st_mtime_ns,
                                  self.bak.read_bytes(), self.bak.stat().st_mtime_ns))

    def test_step_invalid_json_untouched(self):
        self.f.write_bytes(b'{oops')
        o = floor.step_floor(ctx(self.home))
        self.assertIs(o.status, Status.FAILED)
        self.assertEqual(self.f.read_bytes(), b'{oops')
        self.assertIn('settings.json', o.message)
        self.assertIn('fix or delete it, then run the installer again', o.message.lower())
        self.assertFalse(self.bak.exists())

    def test_step_bad_shape_untouched(self):
        self.f.write_text('{"permissions": []}')
        o = floor.step_floor(ctx(self.home))
        self.assertIs(o.status, Status.FAILED)
        self.assertEqual(self.f.read_text(), '{"permissions": []}')

    def test_step_turns_helper_fork_off_and_keeps_other_env(self):
        self.f.write_text('{"model": "m", "env": {"FOO": "1"}}')
        o = floor.step_floor(ctx(self.home))
        self.assertIs(o.status, Status.DONE)
        data = json.loads(self.f.read_text('utf-8'))
        self.assertEqual(data['env'], {'FOO': '1', 'CLAUDE_CODE_FORK_SUBAGENT': '0'})
        self.assertIn('Set Claude Code so that helper agents finish before Claude carries on.', o.message)
        self.assertNotIn('CLAUDE_CODE_FORK_SUBAGENT', o.message)

    def test_step_user_value_left_alone(self):
        self.f.write_text('{"env": {"CLAUDE_CODE_FORK_SUBAGENT": "1"}}')
        floor.step_floor(ctx(self.home))
        self.assertEqual(json.loads(self.f.read_text('utf-8'))['env'], {'CLAUDE_CODE_FORK_SUBAGENT': '1'})
        self.assertIs(floor.step_floor(ctx(self.home)).status, Status.ALREADY)

    def test_step_fork_dry_run_shows_it_and_writes_nothing(self):
        self.f.write_text('{"permissions": {"deny": []}}')
        o = floor.step_floor(ctx(self.home, dry_run=True))
        self.assertIn('Would set Claude Code so that helper agents finish before Claude carries on.', o.message)
        self.assertNotIn('CLAUDE_CODE_FORK_SUBAGENT', o.message)
        self.assertEqual(self.f.read_text(), '{"permissions": {"deny": []}}')

    def test_step_dry_run_writes_nothing(self):
        self.f.write_text('{"model": "m"}')
        o = floor.step_floor(ctx(self.home, dry_run=True))
        self.assertIn('Would add', o.message)
        self.assertEqual(self.f.read_text(), '{"model": "m"}')
        self.assertFalse(self.bak.exists())

    def test_step_writes_the_python_pin_once(self):
        pin = self.home.parent / 'solis' / 'python'
        o = floor.step_floor(ctx(self.home))
        self.assertIs(o.status, Status.DONE)
        self.assertIn(f"Solis's safety checks will use the Python at {PIN}.", o.message)
        self.assertNotIn('Pinned', o.message)
        self.assertEqual(pin.read_bytes(), (PIN + '\n').encode())
        before = (self.f.read_bytes(), self.f.stat().st_mtime_ns, pin.stat().st_mtime_ns)
        self.assertIs(floor.step_floor(ctx(self.home)).status, Status.ALREADY)
        self.assertEqual(before, (self.f.read_bytes(), self.f.stat().st_mtime_ns, pin.stat().st_mtime_ns))
        self.assertEqual(sorted(p.name for p in pin.parent.iterdir()), ['installed.json', 'python'])  # no temp file left

    def test_step_rewrites_a_stale_pin(self):
        pin = self.home.parent / 'solis' / 'python'
        pin.parent.mkdir(); pin.write_text('C:/Old/python.exe\n')
        floor.step_floor(ctx(self.home))
        self.assertEqual(pin.read_text(), PIN + '\n')

    def test_step_dry_run_writes_no_pin(self):
        o = floor.step_floor(ctx(self.home, dry_run=True))
        self.assertIn('Would', o.message)
        self.assertFalse((self.home.parent / 'solis').exists())
        self.assertFalse(self.f.exists())

    def test_pin_only_change_is_reported_when_rules_are_in_place(self):
        floor.step_floor(ctx(self.home))
        (self.home.parent / 'solis' / 'python').unlink()
        o = floor.step_floor(ctx(self.home))
        self.assertIs(o.status, Status.DONE)
        self.assertTrue((self.home.parent / 'solis' / 'python').exists())

    def test_pin_that_does_not_run_is_a_problem_and_not_written(self):
        for runner in (PyRunner(pinned_version='Python 3.8.0'), PyRunner(exe='python'), PyRunner(version='Python 3.8.0')):
            o = floor.step_floor(ctx(self.home, runner=runner))
            self.assertIs(o.status, Status.FAILED)
            self.assertIn('3.9', o.message)
            self.assertFalse((self.home.parent / 'solis' / 'python').exists())

    def test_write_json_atomic_leaves_no_temp_files(self):
        floor.write_json_atomic(self.home / 'sub' / 'x.json', {'a': 1})
        self.assertEqual([p.name for p in (self.home / 'sub').iterdir()], ['x.json'])

    def test_custom_folders_get_edit_rules(self):
        solis = Path(self._t.name) / 'my solis'
        c = ctx(self.home, env={'CLAUDE_CONFIG_DIR': str(self.home), 'SOLIS_HOME': str(solis)})
        floor.step_floor(c)
        deny = json.loads(self.f.read_text('utf-8'))['permissions']['deny']
        a, b = floor.abs_rule(self.home / 'settings*.json'), floor.abs_rule(solis / 'security.json')
        self.assertIn(a, deny); self.assertIn(b, deny)
        self.assertTrue(a.startswith('Edit(//') and b.startswith('Edit(//'))
        self.assertNotIn('\\', a + b)
        self.assertIs(floor.step_floor(c).status, Status.ALREADY)
        self.assertEqual(json.loads(self.f.read_text('utf-8'))['permissions']['deny'], deny)

    def test_default_folders_add_no_extra_rules(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {'USERPROFILE': home, 'HOME': home}):
            self.assertEqual(floor.custom_rules({}), [])
            self.assertEqual(floor.custom_rules({'SOLIS_HOME': str(Path(home) / '.solis')}), [])

    def test_abs_rule_windows_form(self):
        self.assertEqual(floor.abs_rule(PureWindowsPath(r'D:\x y\z') / 'security.json'), 'Edit(//d/x y/z/security.json)')
        self.assertEqual(floor.abs_rule(PurePosixPath('/home/a/.solis/security.json')), 'Edit(//home/a/.solis/security.json)')

    def test_step_registered_shape(self):
        self.assertEqual((floor.STEP.key, floor.STEP.mandatory), ('floor', True))


if __name__ == '__main__':
    unittest.main()
