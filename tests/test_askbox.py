import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))
sys.path.insert(0, str(ROOT))
import _askbox  # noqa: E402
from engine import asks  # noqa: E402
from installer import legion_cli  # noqa: E402

LONG = 'git log ' + 'x' * 100000  # longer than the guard checks: run-guard asks for it, whatever it says


def hook(name, payload, home, project):
    env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_PLUGIN_ROOT', 'LEGION_HOME', 'CLAUDE_PROJECT_DIR')}
    env.update(LEGION_HOME=str(home), CLAUDE_PROJECT_DIR=str(project))
    return subprocess.run([sys.executable, '-B', str(ROOT / 'hooks' / f'{name}.py')], input=json.dumps(payload).encode(),
                          capture_output=True, timeout=120, env=env)


def bash(command, project, session='s1'):
    return {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': command},
            'cwd': str(project), 'session_id': session}


class Tiers(unittest.TestCase):
    def test_subcommand_and_base(self):
        sub = _askbox.subcommands('git log --oneline -5')[0]
        self.assertEqual((sub['text'], sub['subcommand'], sub['base']), ('git log --oneline -5', 'git log *', 'git *'))

    def test_option_before_subcommand_has_no_subcommand_tier(self):
        sub = _askbox.subcommands('git -C x log')[0]
        self.assertIsNone(sub['subcommand'])
        self.assertEqual(sub['base'], 'git *')

    def test_assignment_is_exact_only(self):
        sub = _askbox.subcommands('FOO=1 npm test')[0]
        self.assertIsNone(sub['subcommand'])
        self.assertIsNone(sub['base'])

    def test_pipeline_splits(self):
        subs = _askbox.subcommands('git log | grep x')
        self.assertEqual([s['subcommand'] for s in subs], ['git log *', 'grep x *'])
        self.assertEqual([s['base'] for s in subs], ['git *', 'grep *'])

    def test_path_is_cut_and_exe_removed(self):
        self.assertEqual(_askbox.subcommands('/usr/bin/git status')[0]['base'], 'git *')
        self.assertEqual(_askbox.subcommands('C:\\tools\\GIT.exe status')[0]['base'], 'git *')

    def test_substitution_and_sudo_are_exact_only(self):
        self.assertIsNone(_askbox.subcommands('echo $(whoami)')[0]['base'])
        self.assertIsNone(_askbox.subcommands('sudo rm x')[0]['base'])

    def test_quotes_keep_separators(self):
        self.assertEqual(len(_askbox.subcommands('echo "a; b"')), 1)


class Box(unittest.TestCase):
    def record(self, tool, target, n=1):
        return {'id': 'ab12', 'reason': 'test', 'tool': tool, 'target': target}

    def labels(self, box, q):
        return [o['label'] for o in box['questions'][q]['options']]

    def test_single_command_shape(self):
        box = _askbox.ask_box(self.record('Bash', 'git log --oneline'))
        self.assertEqual([q['header'] for q in box['questions']], ['Legion ab12', 'Rule', 'Where'])
        self.assertEqual(self.labels(box, 0), ['Run once', 'Always allow', "Don't run"])
        self.assertEqual(self.labels(box, 1), ['This exact command', 'Subcommand', 'Base command'])
        self.assertEqual(self.labels(box, 2), ['This project', 'All projects', 'This session'])
        self.assertTrue(box['questions'][0]['question'].startswith('Legion check: test. Run this? git log'))
        self.assertNotIn('answers', box)

    def test_two_parts_get_one_question_each(self):
        box = _askbox.ask_box(self.record('Bash', 'git log | grep x'))
        self.assertEqual([q['header'] for q in box['questions']], ['Legion ab12', 'Part 1', 'Part 2', 'Where'])
        self.assertEqual(self.labels(box, 1), ['Exact', 'Subcommand', 'Base command'])
        self.assertEqual(box['questions'][1]['question'], 'Which rule for: git log?')
        self.assertEqual(self.labels(box, 2), ['Exact', 'Subcommand', 'Base command'])

    def test_part_with_only_exact_gets_dont_save(self):
        box = _askbox.ask_box(self.record('Bash', 'git status; FOO=1 npm test'))
        self.assertEqual(self.labels(box, 1), ['Exact', 'Subcommand', 'Base command'])
        self.assertEqual(self.labels(box, 2), ['Exact', "Don't save"])

    def test_exact_only_single_command_gets_run_once_instead(self):
        box = _askbox.ask_box(self.record('Bash', 'echo $(whoami)'))
        self.assertEqual(self.labels(box, 1), ['This exact command', 'Run once instead'])

    def test_file_tool_offers_exact_call(self):
        box = _askbox.ask_box(self.record('Write', 'Write notes.md'))
        self.assertEqual(self.labels(box, 1), ['This exact call', 'Run once instead'])


class Asks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / 'home'
        self.project = Path(self.tmp.name) / 'proj'
        self.project.mkdir()
        self.key = asks.project_key(self.project)

    def tearDown(self):
        self.tmp.cleanup()

    def guard(self, command=LONG, session='s1', project=None):
        return hook('run-guard', bash(command, project or self.project, session), self.home, project or self.project)

    def pending(self):
        found = [p for p in (self.home / 'asks').glob('*.json') if not p.name.startswith('once-')]
        self.assertEqual(len(found), 1)
        return json.loads(found[0].read_text(encoding='utf-8'))

    def answer(self, record, answers, session='s1', project=None, extra=None):
        box = _askbox.ask_box(record)
        payload = {'hook_event_name': 'PostToolUse', 'tool_name': 'AskUserQuestion', 'tool_input': box,
                   'tool_response': {'answers': answers} if extra is None else extra,
                   'cwd': str(project or self.project), 'session_id': session}
        return hook('ask-box', payload, self.home, project or self.project)

    def questions(self, record):
        box = _askbox.ask_box(record)['questions']
        return [q['question'] for q in box]

    def ask_first(self):
        result = self.guard()
        self.assertEqual(result.returncode, 2, result.stderr)
        return self.pending()

    def test_ask_denies_with_canonical_box(self):
        result = self.guard()
        self.assertEqual(result.returncode, 2, result.stderr)
        record = self.pending()  # the pending record of this very call
        canonical = json.dumps(_askbox.ask_box(record), separators=(',', ':'), ensure_ascii=False)
        self.assertIn(b'Legion check: Legion cannot check this command', result.stderr)
        self.assertIn(canonical.encode(), result.stderr)

    def test_pre_rejects_changed_question_and_answers(self):
        record = self.ask_first()
        box = _askbox.ask_box(record)
        pre = {'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion', 'cwd': str(self.project)}
        ok = hook('ask-box', {**pre, 'tool_input': box}, self.home, self.project)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        changed = json.loads(json.dumps(box))
        changed['questions'][0]['question'] = 'something else'
        self.assertEqual(hook('ask-box', {**pre, 'tool_input': changed}, self.home, self.project).returncode, 2)
        filled = {**box, 'answers': {'x': 'y'}}
        self.assertEqual(hook('ask-box', {**pre, 'tool_input': filled}, self.home, self.project).returncode, 2)

    def test_run_once_allows_exactly_once(self):
        record = self.ask_first()
        self.assertEqual(self.answer(record, {self.questions(record)[0]: 'Run once'}).returncode, 0)
        self.assertEqual(self.guard().returncode, 0)
        self.assertEqual(self.guard().returncode, 2)

    def test_always_this_exact_then_remembered(self):
        record = self.ask_first()
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'This exact command', q[2]: 'This project'})
        self.assertEqual(self.guard().returncode, 0)
        self.assertEqual(self.guard(LONG + ' ').returncode, 2)

    def test_base_command_covers_other_commands_of_the_same_base(self):
        record = self.ask_first()
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Base command', q[2]: 'All projects'})
        other = Path(self.tmp.name) / 'other'
        other.mkdir()
        self.assertEqual(self.guard('git status' + 'x' * 100000, project=other).returncode, 0)
        self.assertEqual(self.guard('git log x; npm test' + 'x' * 100000).returncode, 2)

    def test_subcommand_rule_needs_the_same_subcommand(self):
        record = self.ask_first()
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Subcommand', q[2]: 'This project'})
        self.assertEqual(self.guard('git log --oneline ' + 'x' * 100000).returncode, 0)
        self.assertEqual(self.guard('git status ' + 'x' * 100000).returncode, 2)

    def test_two_parts_saved_at_different_tiers(self):
        pair = 'git log ' + 'x' * 100000 + '; grep foo'
        record = self.ask_first_command(pair)
        q = self.questions(record)
        self.assertEqual(len(q), 4)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Subcommand', q[2]: 'Base command', q[3]: 'This project'})
        self.assertEqual(self.guard(pair).returncode, 0)
        self.assertEqual(self.guard('git log ' + 'y' * 100000 + '; grep bar').returncode, 0)
        self.assertEqual(self.guard('git log ' + 'y' * 100000 + '; npm test').returncode, 2)

    def test_two_parts_one_dont_save_runs_once_then_asks_again(self):
        pair = 'git log ' + 'x' * 100000 + '; FOO=1 npm test'  # FOO=1 npm test has only the exact tier, so it offers Don't save
        record = self.ask_first_command(pair)
        q = self.questions(record)
        self.assertEqual(self.labels_of(record, 2), ['Exact', "Don't save"])
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Exact', q[2]: "Don't save", q[3]: 'This project'})
        self.assertEqual(self.guard(pair).returncode, 0)
        self.assertEqual(self.guard(pair).returncode, 2)

    def labels_of(self, record, index):
        return [o['label'] for o in _askbox.ask_box(record)['questions'][index]['options']]

    def ask_first_command(self, command):
        result = self.guard(command)
        self.assertEqual(result.returncode, 2, result.stderr)
        return self.pending()

    def test_session_scope_only_for_its_session(self):
        record = self.ask_first()
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'This exact command', q[2]: 'This session'})
        self.assertEqual(self.guard(session='s1').returncode, 0)
        self.assertEqual(self.guard(session='s2').returncode, 2)

    def test_afk_or_no_answer_records_nothing_and_drops_the_question(self):
        record = self.ask_first()
        q = self.questions(record)
        self.answer(record, None, extra={'afkTimeoutMs': 1000, 'answers': {q[0]: 'Run once'}})
        self.assertEqual(self.guard().returncode, 2)
        self.assertFalse((self.home / 'asks' / f"{record['id']}.json").exists())

    def test_three_parts_need_two_boxes_and_save_all_three(self):
        trio = 'git log ' + 'x' * 100000 + '; grep foo; ls -l'
        record = self.ask_first_command(trio)
        q = self.questions(record)
        self.assertEqual(len(q), 4)  # run question, Part 1, Part 2, Where
        result = self.answer(record, {q[0]: 'Always allow', q[1]: 'Subcommand', q[2]: 'Base command', q[3]: 'This project'})
        self.assertIn(b'Legion check: more parts to choose. Call AskUserQuestion with exactly this input, unchanged:', result.stdout)
        progress = self.pending()  # kept for the second box, nothing saved yet
        box2 = _askbox.ask_box(progress)['questions']
        self.assertEqual([x['question'] for x in box2], ['Which rule for: ls -l?'])
        self.assertEqual(box2[0]['header'], f"Legion {progress['id']}")
        self.answer(progress, {box2[0]['question']: 'Base command'})
        self.assertEqual(self.guard(trio).returncode, 0)
        self.assertEqual(self.guard('git log ' + 'y' * 100000 + '; grep bar; ls -a').returncode, 0)
        self.assertEqual(self.guard('git log ' + 'y' * 100000 + '; grep bar; npm test').returncode, 2)

    def test_five_parts_use_a_second_box_of_three(self):
        penta = 'git log ' + 'x' * 100000 + '; grep foo; ls -l; cat a.txt; echo hi'
        record = self.ask_first_command(penta)
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Base command', q[2]: 'Base command', q[3]: 'This project'})
        progress = self.pending()
        box2 = _askbox.ask_box(progress)['questions']
        self.assertEqual([x['header'] for x in box2], [f"Legion {progress['id']}", 'Part 4', 'Part 5'])
        self.answer(progress, {x['question']: 'Base command' for x in box2})
        self.assertEqual(self.guard(penta).returncode, 0)
        self.assertEqual(self.guard('git status ' + 'z' * 100000 + '; cat b.txt; echo yo; ls -a; grep q').returncode, 0)

    def test_second_box_timing_out_saves_nothing(self):
        trio = 'git log ' + 'x' * 100000 + '; grep foo; ls -l'
        record = self.ask_first_command(trio)
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Base command', q[2]: 'Base command', q[3]: 'This project'})
        progress = self.pending()
        self.answer(progress, None, extra={'afkTimeoutMs': 1000})
        self.assertFalse((self.home / 'asks' / f"{progress['id']}.json").exists())
        self.assertEqual(self.guard(trio).returncode, 2)
        self.assertFalse((self.home / 'approvals-asks.json').exists())

    def test_block_is_never_skipped(self):
        command = 'echo x > .claude/settings.json'
        asks.save(self.home, 'project', self.key, 's1', exact=[command])
        result = hook('settings-guard', bash(command, self.project), self.home, self.project)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b'BLOCKED', result.stderr)

    def test_forget_clears_this_project(self):
        asks.save(self.home, 'project', self.key, '', exact=[LONG], patterns=['git *'])
        out = io.StringIO()
        env = {'LEGION_HOME': str(self.home), 'CLAUDE_PROJECT_DIR': str(self.project)}
        with contextlib.redirect_stdout(out):
            code = legion_cli.main(['security', 'forget'], env=env, stdin=io.StringIO(''))
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), 'Forgot 2 remembered approvals for this project.')
        self.assertEqual(self.guard().returncode, 2)


if __name__ == '__main__':
    unittest.main()
