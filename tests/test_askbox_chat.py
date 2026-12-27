"""A guard's ask, end to end: blocked with the chat text, approved once by the user's typed "yes <id>", never saved as a rule."""
import datetime, json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

from transcript_support import human, posted, said, shown, wrapped, write

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))
sys.path.insert(0, str(ROOT))
from engine import asks  # noqa: E402
import _chat_yes  # noqa: E402

LONG = 'git log ' + 'x' * 100000  # over run-guard's budget, so it asks; the question shows the first 300 characters
BOTH = 'tee ~/.claude/projects/s/a.jsonl ' + 'x' * 100000  # run-guard asks for its length; settings-guard asks for the record
RID = re.compile(r'Reply yes ([0-9a-f]{4}) to run')


class HoldEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.project = self.tmp / 'solis', self.tmp / 'proj'
        self.project.mkdir()
        self.transcript = self.tmp / 'session.jsonl'

    def guard(self, name, command, session='s1', transcript=True):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_PLUGIN_ROOT', 'SOLIS_HOME', 'CLAUDE_PROJECT_DIR')}
        env.update(SOLIS_HOME=str(self.home), CLAUDE_PROJECT_DIR=str(self.project), SOLIS_NO_UPDATE_CHECK='1',
                   HOME=str(self.tmp / 'userhome'), USERPROFILE=str(self.tmp / 'userhome'))
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': command},
                   'cwd': str(self.project), 'session_id': session}
        if transcript:
            payload['transcript_path'] = str(self.transcript)
        return subprocess.run([sys.executable, '-B', str(ROOT / 'hooks' / f'{name}.py')], input=json.dumps(payload).encode(),
                              capture_output=True, timeout=120, env=env)

    def pending(self):
        return sorted((p for p in (self.home / 'asks').glob('*.json') if not p.name.startswith('once-')), key=str)

    def record(self, pid):
        return json.loads((self.home / 'asks' / f'{pid}.json').read_text(encoding='utf-8'))

    def asked(self, name, command, **kw):
        r = self.guard(name, command, **kw)
        self.assertEqual(r.returncode, 2, r.stderr)
        return RID.search(r.stderr.decode('utf-8')).group(1)

    def say(self, pids, typed=None, seconds=2):
        """The transcript: Claude showed each check, then the user typed `typed` (default yes <first id>)."""
        created = datetime.datetime.fromisoformat(self.record(pids[0])['created'])
        questions = [shown(p, self.record(p)['target'], _chat_yes.shown_reason(self.record(p))) for p in pids]
        entries = [said(created + datetime.timedelta(seconds=1), *questions)]
        entries.append(human(created + datetime.timedelta(seconds=seconds), typed or f'yes {pids[0]}'))
        write(self.transcript, entries)

    def key(self):
        return asks.project_key(self.project)

    def test_blocked_then_approved_once_by_a_typed_yes(self):
        pid = self.asked('run-guard', LONG)
        self.say([pid])
        r = self.guard('run-guard', LONG)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(b'"permissionDecision": "allow"', r.stdout)
        self.assertFalse((self.home / 'asks' / f'{pid}.json').exists())  # the pending record is gone
        self.assertEqual(asks.read_store(self.home), {'projects': {}, 'all': {}, 'sessions': {}})  # no rule saved

    def test_identical_call_inside_the_once_window_passes_then_asks_again_after_it(self):
        pid = self.asked('run-guard', LONG)
        reason = self.record(pid)['reason']  # read before the yes spends the record
        self.say([pid])
        self.assertEqual(self.guard('run-guard', LONG).returncode, 0)
        self.assertEqual(self.guard('run-guard', LONG).returncode, 0)  # the window covers the same check's repeat, as Run once does
        token = asks.once_path(self.home, self.key(), LONG, reason)
        old = (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=asks.ONCE_MINUTES + 1)).isoformat()
        token.write_text(json.dumps({'created': old}), encoding='utf-8')
        r = self.guard('run-guard', LONG)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotEqual(RID.search(r.stderr.decode()).group(1), pid)

    def test_two_guards_of_the_same_call_each_need_their_own_yes(self):
        first = self.asked('run-guard', BOTH)
        second = self.asked('settings-guard', BOTH)
        self.assertNotEqual(first, second)
        self.say([first])
        self.assertEqual(self.guard('run-guard', BOTH).returncode, 0)
        third = self.asked('settings-guard', BOTH)  # the first yes is no answer to this check
        self.assertNotEqual(third, second)
        self.say([third])
        self.assertEqual(self.guard('settings-guard', BOTH).returncode, 0)

    def test_hard_block_is_never_approved_by_a_chat_yes(self):
        command = 'echo x > .claude/settings.json'
        pending = asks.new_pending(self.home, {'project': self.key(), 'session': 's1', 'tool': 'Bash', 'target': command,
                                               'reason': 'settings', 'created': asks.now_iso(), 'stage': 0})
        self.say([pending['id']])
        r = self.guard('settings-guard', command)
        self.assertEqual(r.returncode, 2)
        self.assertIn(b'BLOCKED', r.stderr)
        self.assertNotIn(b'"permissionDecision"', r.stdout)

    def test_yes_from_another_session_does_not_approve(self):
        pid = self.asked('run-guard', LONG, session='s1')
        self.say([pid])
        self.assertEqual(self.guard('run-guard', LONG, session='s2').returncode, 2)

    def test_yes_for_another_command_does_not_approve(self):
        pid = self.asked('run-guard', LONG)
        self.say([pid])
        self.assertEqual(self.guard('run-guard', LONG + ' ').returncode, 2)

    def test_pending_older_than_its_window_does_not_approve(self):
        pid = self.asked('run-guard', LONG)
        path = self.home / 'asks' / f'{pid}.json'
        old = {**self.record(pid), 'created': (datetime.datetime.now().astimezone() - datetime.timedelta(days=2)).isoformat()}
        path.write_text(json.dumps(old), encoding='utf-8')
        self.say([pid])
        self.assertEqual(self.guard('run-guard', LONG).returncode, 2)

    def test_no_transcript_path_blocks_again(self):
        pid = self.asked('run-guard', LONG)
        self.say([pid])
        self.assertEqual(self.guard('run-guard', LONG, transcript=False).returncode, 2)

    def test_block_text_names_the_chat_reply_and_keeps_the_question(self):
        r = self.guard('run-guard', LONG)
        text = r.stderr.decode('utf-8')
        pid = RID.search(text).group(1)
        self.assertIn('AskUserQuestion tool', text)  # the fallback for a session without the tool, said to Claude
        self.assertIn(f'Run the same call again only after they reply yes {pid}.', text)
        self.assertIn(f'Solis check {pid}:', text)
        self.assertTrue(text.rstrip().endswith(f'Reply yes {pid} to run it once, or no to skip it.'))  # the question is last

    def copied_question(self, text, pid):
        """The question as the block message prints it: from its own line to the end, nothing added."""
        return text[text.index(f'Solis check {pid}:'):].rstrip()

    def test_question_copied_from_the_block_message_in_the_chat_approves_the_call(self):
        r = self.guard('run-guard', LONG)
        self.assertEqual(r.returncode, 2, r.stderr)
        pid = RID.search(r.stderr.decode('utf-8')).group(1)
        created = datetime.datetime.fromisoformat(self.record(pid)['created'])
        write(self.transcript, [said(created + datetime.timedelta(seconds=1), self.copied_question(r.stderr.decode('utf-8'), pid)),
                                human(created + datetime.timedelta(seconds=2), f'yes {pid}')])
        again = self.guard('run-guard', LONG)
        self.assertEqual(again.returncode, 0, again.stderr)

    def test_question_copied_from_the_block_message_in_a_thread_approves_the_call(self):
        r = self.guard('run-guard', LONG)
        self.assertEqual(r.returncode, 2, r.stderr)
        pid = RID.search(r.stderr.decode('utf-8')).group(1)
        created = datetime.datetime.fromisoformat(self.record(pid)['created'])
        post = posted(created + datetime.timedelta(seconds=1), self.copied_question(r.stderr.decode('utf-8'), pid))
        write(self.transcript, [*post, wrapped(created + datetime.timedelta(seconds=2), f'yes {pid}')])
        again = self.guard('run-guard', LONG)
        self.assertEqual(again.returncode, 0, again.stderr)

    def test_reason_full_stop_is_not_doubled_in_the_block_message(self):
        import _askbox
        env = {'SOLIS_HOME': str(self.home), 'CLAUDE_PROJECT_DIR': str(self.project)}
        data = {'cwd': str(self.project), 'session_id': 's1'}
        with mock.patch.dict(os.environ, env):
            message = _askbox.hold('Name the files explicitly.', 'Bash', {'command': 'npm publish'}, data)
        self.assertIn('Solis check: Name the files explicitly. Ask the user', message)
        self.assertNotIn('..', message)


if __name__ == '__main__':
    unittest.main()
