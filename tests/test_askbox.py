import contextlib, datetime, io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import _askbox  # noqa: E402
from hookenv import TEST_SOLIS_HOME, hook_env  # noqa: E402
from engine import asks  # noqa: E402
from installer import solis_cli  # noqa: E402

LONG = 'git log ' + 'x' * 100000  # longer than the guard checks: run-guard asks for it, whatever it says


def hook(name, payload, home, project):
    env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_PLUGIN_ROOT', 'SOLIS_HOME', 'CLAUDE_PROJECT_DIR')}
    env.update(SOLIS_HOME=str(home), CLAUDE_PROJECT_DIR=str(project))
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

    def test_heredoc_body_is_not_split(self):
        subs = _askbox.split_commands("cat > a.md <<'EOF'\n# T\n- x\nEOF\necho done")
        self.assertEqual(len(subs), 2)
        self.assertIn('# T', subs[0])
        self.assertIn('- x', subs[0])
        self.assertEqual(subs[1], 'echo done')

    def test_unterminated_heredoc_keeps_rest(self):
        self.assertEqual(len(_askbox.split_commands('cat <<EOF\nline\nmore')), 1)

    def test_here_string_still_splits(self):
        self.assertEqual(len(_askbox.split_commands("grep x <<< 'a'; ls")), 2)

    def test_redirect_part_is_exact_only(self):
        sub = _askbox.subcommands('cat x > out.txt')[0]
        self.assertIsNone(sub['subcommand'])
        self.assertIsNone(sub['base'])

    def test_safe_redirect_keeps_base(self):
        self.assertEqual(_askbox.subcommands('ls 2>&1')[0]['base'], 'ls *')


class Box(unittest.TestCase):
    def record(self, tool, target, n=1):
        return {'id': 'ab12', 'reason': 'test', 'tool': tool, 'target': target}

    def labels(self, box, q):
        return [o['label'] for o in box['questions'][q]['options']]

    def test_single_command_shape(self):
        box = _askbox.ask_box(self.record('Bash', 'git log --oneline'))
        self.assertEqual([q['header'] for q in box['questions']], ['Solis ab12', 'Rule', 'Where'])
        self.assertEqual(self.labels(box, 0), ['Run once', 'Always allow', "Don't run"])
        self.assertEqual(self.labels(box, 1), ['This exact command', 'Subcommand', 'Base command'])
        self.assertEqual(self.labels(box, 2), ['This project', 'All projects', 'This session'])
        self.assertTrue(box['questions'][0]['question'].startswith('Solis check: test. Run this? git log'))
        self.assertNotIn('answers', box)

    def test_two_parts_get_one_question_each(self):
        box = _askbox.ask_box(self.record('Bash', 'git log | grep x'))
        self.assertEqual([q['header'] for q in box['questions']], ['Solis ab12', 'Part 1', 'Part 2', 'Where'])
        self.assertEqual(self.labels(box, 1), ['Exact', 'Subcommand', 'Base command'])
        self.assertEqual(box['questions'][1]['question'], 'Which rule for part 1: git log?')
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

    def test_heredoc_command_gets_run_once_only(self):
        box = _askbox.ask_box(self.record('Bash', "cat > a.md <<'EOF'\n# T\nEOF"))
        self.assertEqual(len(box['questions']), 1)
        self.assertEqual({o['label'] for o in box['questions'][0]['options']}, {'Run once', "Don't run"})

    def test_long_command_gets_run_once_only(self):
        box = _askbox.ask_box(self.record('Bash', 'git log ' + 'x' * 293))
        self.assertEqual(len(box['questions']), 1)
        self.assertEqual({o['label'] for o in box['questions'][0]['options']}, {'Run once', "Don't run"})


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
        self.assertIn(b'Solis check: Solis cannot check this command', result.stderr)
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

    def records(self):
        return [json.loads(p.read_text(encoding='utf-8')) for p in (self.home / 'asks').glob('*.json') if not p.name.startswith('once-')]

    def test_run_once_covers_only_its_own_reason_each_needs_its_own_yes(self):
        xargs = 'ls | xargs rm -rf ' + 'x' * 100000  # run-guard and safety-guard both ask about this one
        first = self.ask_first_command(xargs)
        self.assertEqual(self.answer(first, {self.questions(first)[0]: 'Run once'}).returncode, 0)
        self.assertEqual(self.guard(xargs).returncode, 0)
        self.assertEqual(self.guard(xargs).returncode, 0)  # the token is not used up by the first pass
        self.assertEqual(hook('safety-guard', bash(xargs, self.project), self.home, self.project).returncode, 2)
        second = next(r for r in self.records() if r['reason'] != first['reason'])
        self.assertEqual(self.answer(second, {self.questions(second)[0]: 'Run once'}).returncode, 0)
        self.assertEqual(hook('safety-guard', bash(xargs, self.project), self.home, self.project).returncode, 0)

    def test_run_once_asks_again_after_two_minutes(self):
        record = self.ask_first()
        reason = record['reason']
        stale = (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=3)).isoformat()
        with mock.patch.object(asks, 'now_iso', return_value=stale):
            asks.make_once(self.home, self.key, LONG, reason)
        self.assertEqual(self.guard().returncode, 2)
        self.assertFalse(asks.once_path(self.home, self.key, LONG, reason).exists())  # expired and cleaned up
        with mock.patch.object(asks, 'now_iso', return_value=(datetime.datetime.now().astimezone() - datetime.timedelta(minutes=1)).isoformat()):
            asks.make_once(self.home, self.key, LONG, reason)
        self.assertEqual(self.guard().returncode, 0)

    def test_approved_call_says_allow_so_claude_does_not_ask_again(self):
        record = self.ask_first()
        self.answer(record, {self.questions(record)[0]: 'Run once'})
        result = self.guard()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'hookSpecificOutput': {
            'hookEventName': 'PreToolUse', 'permissionDecision': 'allow',
            'permissionDecisionReason': "[run-guard] approved by the user"}})

    def test_always_this_exact_then_remembered(self):
        record = self.short_ask('git log -5')
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'This exact command', q[2]: 'This project'})
        self.assertTrue(self.allowed('git log -5'))
        self.assertFalse(self.allowed('git log -5 '))

    def test_base_command_covers_other_commands_of_the_same_base(self):
        record = self.short_ask('git log -5')
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Base command', q[2]: 'All projects'})
        other = Path(self.tmp.name) / 'other'
        other.mkdir()
        self.assertTrue(self.allowed('git status', project=asks.project_key(other)))
        self.assertFalse(self.allowed('git log x; npm test', project=asks.project_key(other)))

    def test_subcommand_rule_needs_the_same_subcommand(self):
        record = self.short_ask('git log -5')
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Subcommand', q[2]: 'This project'})
        self.assertTrue(self.allowed('git log --oneline -9'))
        self.assertFalse(self.allowed('git status'))

    def test_two_parts_saved_at_different_tiers(self):
        pair = 'git log -5; grep foo'
        record = self.short_ask(pair)
        q = self.questions(record)
        self.assertEqual(len(q), 4)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Subcommand', q[2]: 'Base command', q[3]: 'This project'})
        self.assertTrue(self.allowed(pair))
        self.assertTrue(self.allowed('git log -3; grep bar'))
        self.assertFalse(self.allowed('git log -3; npm test'))

    def test_two_parts_one_dont_save_runs_once_for_two_minutes(self):
        pair = 'git log -5; FOO=1 npm test'  # FOO=1 npm test has only the exact tier, so it offers Don't save
        record = self.short_ask(pair)
        q = self.questions(record)
        self.assertEqual(self.labels_of(record, 2), ['Exact', "Don't save"])
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Exact', q[2]: "Don't save", q[3]: 'This project'})
        self.assertTrue(self.allowed(pair))
        self.assertTrue(self.allowed(pair))  # the once-token of the skipped part lasts two minutes

    def labels_of(self, record, index):
        return [o['label'] for o in _askbox.ask_box(record)['questions'][index]['options']]

    def short_ask(self, command, session='s1'):
        """A pending ask for a command short enough to show whole. The guard asks only about commands over its length
        limit, so these pending records are written directly, the way the guard writes them."""
        return asks.new_pending(self.home, {'project': self.key, 'session': session, 'tool': 'Bash', 'target': command,
                                            'reason': 'test', 'created': asks.now_iso(), 'stage': 0})

    def allowed(self, command, session='s1', project=None):
        """What the guard checks: True when a saved rule or a once-token lets the command run."""
        key = project or self.key
        return (_askbox.approved(asks.read_store(self.home), key, session, 'Bash', command)
                or asks.take_once(self.home, key, command, 'test'))  # the reason short_ask writes

    def test_session_scope_only_for_its_session(self):
        record = self.short_ask('git log -5')
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'This exact command', q[2]: 'This session'})
        self.assertTrue(self.allowed('git log -5', session='s1'))
        self.assertFalse(self.allowed('git log -5', session='s2'))

    def test_afk_or_no_answer_records_nothing_and_drops_the_question(self):
        record = self.ask_first()
        q = self.questions(record)
        self.answer(record, None, extra={'afkTimeoutMs': 1000, 'answers': {q[0]: 'Run once'}})
        self.assertEqual(self.guard().returncode, 2)
        self.assertFalse((self.home / 'asks' / f"{record['id']}.json").exists())

    def test_three_parts_need_two_boxes_and_save_all_three(self):
        trio = 'git log -5; grep foo; ls -l'
        record = self.short_ask(trio)
        q = self.questions(record)
        self.assertEqual(len(q), 4)  # run question, Part 1, Part 2, Where
        result = self.answer(record, {q[0]: 'Always allow', q[1]: 'Subcommand', q[2]: 'Base command', q[3]: 'This project'})
        self.assertIn(b'Solis check: more parts to choose. Call AskUserQuestion with exactly this input, unchanged:', result.stdout)
        progress = self.pending()  # kept for the second box, nothing saved yet
        box2 = _askbox.ask_box(progress)['questions']
        self.assertEqual([x['question'] for x in box2], ['Which rule for part 3: ls -l?'])
        self.assertEqual(box2[0]['header'], f"Solis {progress['id']}")
        self.answer(progress, {box2[0]['question']: 'Base command'})
        self.assertTrue(self.allowed(trio))
        self.assertTrue(self.allowed('git log -5; grep bar; ls -a'))
        self.assertFalse(self.allowed('git log -5; grep bar; npm test'))

    def test_five_parts_use_a_second_box_of_three(self):
        penta = 'git log -5; grep foo; ls -l; cat a.txt; echo hi'
        record = self.short_ask(penta)
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Base command', q[2]: 'Base command', q[3]: 'This project'})
        progress = self.pending()
        box2 = _askbox.ask_box(progress)['questions']
        self.assertEqual([x['header'] for x in box2], [f"Solis {progress['id']}", 'Part 4', 'Part 5'])
        self.answer(progress, {x['question']: 'Base command' for x in box2})
        self.assertTrue(self.allowed(penta))
        self.assertTrue(self.allowed('git status; cat b.txt; echo yo; ls -a; grep q'))

    def test_repeated_parts_get_unique_questions_in_every_box_and_save_all(self):
        chain = 'ls a; ls b; ls c; echo ---; ls d; echo ---'
        record = self.short_ask(chain)
        first = self.questions(record)
        self.assertEqual(len(set(first)), len(first))
        self.answer(record, {first[0]: 'Always allow', first[-1]: 'This project',
                             **{q: 'Base command' for q in first[1:-1]}})
        progress = self.pending()
        second = [x['question'] for x in _askbox.ask_box(progress)['questions']]
        self.assertEqual(len(second), 4)
        self.assertEqual(len(set(second)), len(second))
        self.answer(progress, {q: 'Base command' for q in second})
        self.assertTrue(self.allowed(chain))
        self.assertTrue(self.allowed('ls z; echo ---; ls y'))
        self.assertFalse(self.allowed('ls z; npm test'))

    def test_second_box_timing_out_saves_nothing(self):
        trio = 'git log -5; grep foo; ls -l'
        record = self.short_ask(trio)
        q = self.questions(record)
        self.answer(record, {q[0]: 'Always allow', q[1]: 'Base command', q[2]: 'Base command', q[3]: 'This project'})
        progress = self.pending()
        self.answer(progress, None, extra={'afkTimeoutMs': 1000})
        self.assertFalse((self.home / 'asks' / f"{progress['id']}.json").exists())
        self.assertFalse(self.allowed(trio))
        self.assertFalse((self.home / 'approvals-asks.json').exists())

    def ask_first_command(self, command):
        result = self.guard(command)
        self.assertEqual(result.returncode, 2, result.stderr)
        return self.pending()

    def test_simple_box_run_once_allows_then_asks_again_after_window(self):
        record = self.ask_first()
        q = self.questions(record)
        self.assertEqual(len(q), 1)
        self.answer(record, {q[0]: 'Run once'})
        self.assertEqual(self.guard().returncode, 0)
        once = asks.once_path(self.home, self.key, LONG, record['reason'])
        stale = {'created': (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=3)).isoformat()}
        once.write_text(json.dumps(stale), encoding='utf-8')
        self.assertEqual(self.guard().returncode, 2)

    def test_pattern_never_approves_heredoc_target(self):
        asks.save(self.home, 'all', '', '', patterns=['cat *'])
        store = asks.read_store(self.home)
        self.assertFalse(_askbox.approved(store, self.key, 's1', 'Bash', 'cat > a <<EOF\nx\nEOF'))
        self.assertTrue(_askbox.approved(store, self.key, 's1', 'Bash', 'cat a.txt'))

    def test_block_is_never_skipped(self):
        command = 'echo x > .claude/settings.json'
        asks.save(self.home, 'project', self.key, 's1', exact=[command])
        result = hook('settings-guard', bash(command, self.project), self.home, self.project)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b'BLOCKED', result.stderr)

    def test_forget_clears_this_project(self):
        asks.save(self.home, 'project', self.key, '', exact=[LONG], patterns=['git *'])
        out = io.StringIO()
        env = {'SOLIS_HOME': str(self.home), 'CLAUDE_PROJECT_DIR': str(self.project)}
        with contextlib.redirect_stdout(out):
            code = solis_cli.main(['security', 'forget'], env=env, stdin=io.StringIO(''))
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), 'Forgot 2 remembered approvals for this project.')
        self.assertEqual(self.guard().returncode, 2)

    def rules(self):
        out = io.StringIO()
        env = {'SOLIS_HOME': str(self.home), 'CLAUDE_PROJECT_DIR': str(self.project)}
        with contextlib.redirect_stdout(out):
            code = solis_cli.main(['security', 'rules'], env=env, stdin=io.StringIO(''))
        self.assertEqual(code, 0)
        return out.getvalue().strip()

    def test_security_rules_lists_saved(self):
        asks.save(self.home, 'project', self.key, '', exact=['git log -5'], patterns=['git *', 'part:grep foo'])
        lines = self.rules().splitlines()
        self.assertEqual(lines[0], f'This project ({self.project}):')
        self.assertEqual(lines[1:4], ['  1. exact: git log -5', '  2. rule: git *', '  3. exact part: grep foo'])
        self.assertIn('All projects:', lines)
        self.assertIn('Sessions: 0 with saved rules', lines)
        self.assertEqual(lines[-1], "To clear one: solis security forget <number or rule>. All of this project's: "
                                    "solis security forget. Everything: solis security forget --all.")

    def test_security_rules_empty_says_none_saved(self):
        self.assertEqual(self.rules(), 'None saved.')


class Isolation(unittest.TestCase):
    def test_hook_env_points_asks_at_a_test_folder(self):
        self.assertNotEqual(Path(hook_env()['SOLIS_HOME']).resolve(), (Path.home() / '.solis').resolve())

    def test_guard_ask_with_the_default_env_never_writes_the_real_folder(self):
        real = Path.home() / '.solis' / 'asks'
        before = sorted(os.listdir(real)) if real.is_dir() else []
        with tempfile.TemporaryDirectory() as tmp:
            env = hook_env()  # the shared default: no SOLIS_HOME passed by the test
            env.pop('CLAUDE_PROJECT_DIR', None)
            result = subprocess.run([sys.executable, '-B', str(ROOT / 'hooks' / 'run-guard.py')],
                                    input=json.dumps(bash(LONG, Path(tmp))).encode(), capture_output=True, timeout=120, env=env)
        self.assertEqual(result.returncode, 2, result.stderr)  # it asked, so a pending file was written somewhere
        self.assertTrue(any(TEST_SOLIS_HOME.joinpath('asks').glob('*.json')))
        self.assertEqual(sorted(os.listdir(real)) if real.is_dir() else [], before)


if __name__ == '__main__':
    unittest.main()
