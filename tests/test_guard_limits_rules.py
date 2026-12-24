"""The size limits must not open anything: saved rules, padding and odd quoting. Temp home and LEGION_HOME only."""
import importlib.util, os, random, tempfile, time, unittest
from pathlib import Path
from unittest import mock

from test_askbox import bash, hook
import test_guard_limits as base
from test_guard_limits import LIMITS, padded

import _askbox
import _hooklib
from engine import asks

RULES = ['git *', 'cat *', 'ls *', 'echo *', 'gh *']
BRACKETS = '"' + '(' * 101 + '"'
BLOCKED = (
    'git push origin --delete main', 'git push origin "+main"', 'git push --force origin main', 'git push -f', 'git push origin :old',
    'git push --mirror', 'git reset --hard HEAD~1', 'git clean -fd', 'git checkout -- .', 'git restore .', 'git commit --no-verify -m x',
    'sudo ls', 'npm publish', 'rm -rf /', 'cat .env', 'cat prod.env', 'cat ~/.ssh/id_rsa', 'cat server.pem',
    'echo x > ~/.claude/settings.json', 'rm ~/.claude/settings.json', 'cp x ~/.legion/python', 'echo x > ~/.legion/python',
    'claude --dangerously-skip-permissions', 'legion security automatic', 'legion update',
)


def load(name):
    with mock.patch.object(_hooklib, 'run_guard'):
        spec = importlib.util.spec_from_file_location(name.replace('-', '_') + '_limits', Path(_askbox.__file__).parent / f'{name}.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module.check_call if name == 'safety-guard' else module.check


class Rules(unittest.TestCase):
    run_hook, assert_asks, assert_blocks = base.Limits.run_hook, base.Limits.assert_asks, base.Limits.assert_blocks

    def setUp(self):
        base.Limits.setUp(self)
        asks.save(self.home, 'all', '', '', patterns=RULES)

    def test_short_commands_with_many_quoted_brackets_still_block(self):
        for name, command in (('safety-guard', f'git push origin --delete main {BRACKETS}'),
                              ('safety-guard', f'git commit --no-verify -m {BRACKETS}'),
                              ('secret-path-guard', f'cat prod.env {BRACKETS}')):
            with self.subTest(command=command[:40]):
                self.assert_blocks(name, command)

    def test_over_limit_command_is_asked_every_time(self):
        for name, limit in LIMITS.items():
            command = padded('echo b', limit + 1)
            asks.save(self.home, 'all', '', '', exact=[command])
            with self.subTest(name):
                self.assert_asks(name, command)
                self.assert_asks(name, command)
                record = asks.fresh_pending(self.home, asks.project_key(self.project), 's1', 'Bash', command)[0]
                question, = _askbox.ask_box(record)['questions']
                self.assertEqual([o['label'] for o in question['options']], ['Run once', "Don't run"])

    def test_padded_dangerous_commands_block(self):
        legion = Path(os.environ['HOME']) / '.legion'
        self.home = legion  # the hooks' LEGION_HOME, so the Git Bash spelling below names the protected folder
        spelled = (legion / 'python').as_posix()
        if spelled[1:2] == ':':
            spelled = f'/{spelled[0].lower()}{spelled[2:]}'
        for name, tail in (('settings-guard', f'cp x {spelled}'), ('secret-path-guard', 'cat prod.env'),
                           ('safety-guard', 'git push origin "+main"'), ('safety-guard', 'git push origin --delete main'),
                           ('safety-guard', 'git commit --no-verify')):
            with self.subTest(tail=tail):
                self.assert_blocks(name, padded(tail, 60000))

    def test_padded_copy_from_inside_the_legion_folder_blocks(self):
        self.home.mkdir(exist_ok=True)
        payload = bash(padded('cp x python', 60000), self.home)  # the working folder is the temp Legion home
        result = hook('settings-guard', payload, self.home, self.project)
        self.assertEqual(result.returncode, 2, result.stderr[:500])
        self.assertNotIn(b'AskUserQuestion', result.stderr)

    def test_ansi_c_quotes_do_not_hide_a_program_from_saved_rules(self):
        command = "ls $'\\'' ; rm -rf x ; echo $'\\''"
        self.assertFalse(_askbox.approved(asks.read_store(self.home), 'p', 's1', 'Bash', command))

    def test_huge_mcp_code_answers_in_time_and_does_not_pass(self):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': 'mcp__ide__executeCode', 'tool_input': {'code': 'x = 1;\n' * 30000},
                   'cwd': str(self.project), 'session_id': 's1'}
        codes = []
        for name in ('secret-path-guard', 'run-guard'):
            start = time.perf_counter()
            codes.append(hook(name, payload, self.home, self.project).returncode)
            self.assertLess(time.perf_counter() - start, 10, name)
        self.assertIn(2, codes)
        self.assertLessEqual(set(codes), {0, 2})


def pad(rng, command):
    """The command with harmless noise around it, sometimes enough to pass every size limit."""
    noise = (f'echo {BRACKETS}', 'echo a;' * rng.randint(1, 30) + 'echo a', ' ' * rng.randint(1, 500) + 'ls',
             "# a note: don't (stop\nls", "cat <<'EOF'\nsome ( text\nEOF", 'echo ' + 'a' * rng.choice((16000, 21000, 41000)))
    before = [rng.choice(noise) for _ in range(rng.randint(0, 2))]
    after = [rng.choice(noise) for _ in range(rng.randint(0, 2))]
    return '\n'.join([*before, command, *after])


class NeverAllowed(unittest.TestCase):
    def test_padding_never_lets_a_blocked_command_through(self):
        checks = [load(name) for name in LIMITS]
        rng = random.Random(20261229)
        with tempfile.TemporaryDirectory() as tmp:
            project = str(Path(tmp) / 'proj')
            env = {'HOME': tmp, 'USERPROFILE': tmp, 'LEGION_HOME': str(Path(tmp) / '.legion'), 'CLAUDE_PROJECT_DIR': project}
            with mock.patch.dict(os.environ, env):
                asks.save(asks.legion_home(), 'all', '', '', patterns=RULES)
                for command in BLOCKED:
                    for case in range(5):
                        text = command if case == 0 else pad(rng, command)
                        args, data = {'command': text}, {'cwd': project, 'session_id': 's1'}
                        refused = False
                        for check in checks:
                            reason = check('Bash', args, data)
                            if isinstance(reason, _hooklib.Ask):
                                reason = _askbox.hold(reason, 'Bash', args, data)
                            refused = refused or bool(reason)
                        with self.subTest(command=command, case=case, length=len(text)):
                            self.assertTrue(refused, repr(text[:200]))


if __name__ == '__main__':
    unittest.main()
