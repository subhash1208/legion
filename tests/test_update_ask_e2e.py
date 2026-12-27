"""A2/A3 through the real hook scripts: ask, answer (box or typed yes), pass, ask again. Temp home and SOLIS_HOME only."""
import datetime, json, os, tempfile, unittest
from pathlib import Path
from unittest import mock

from test_askbox import bash, hook
from test_chat_yes_thread_record import reply
from transcript_support import posted, write

import _askbox
import _chat_yes
from engine import asks

UPDATE = 'solis update'


class UpdateAsk(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home, self.project, user = self.tmp / 'solis', self.tmp / 'proj', self.tmp / 'user'
        self.project.mkdir()
        user.mkdir()
        patcher = mock.patch.dict(os.environ, {'HOME': str(user), 'USERPROFILE': str(user)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.key = asks.project_key(self.project)

    def guard(self, command=UPDATE, transcript=None):
        payload = {**bash(command, self.project), **({'transcript_path': transcript} if transcript else {})}
        return hook('settings-guard', payload, self.home, self.project)

    def records(self):
        files = (self.home / 'asks').glob('*.json')
        return [json.loads(p.read_text(encoding='utf-8')) for p in files if not p.name.startswith('once-')]

    def ask_first(self, command=UPDATE):
        result = self.guard(command)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'This updates Solis on this computer', result.stderr)
        record, = self.records()
        return record

    def answer(self, record, choice):
        box = _askbox.ask_box(record)
        payload = {'hook_event_name': 'PostToolUse', 'tool_name': 'AskUserQuestion', 'tool_input': box,
                   'tool_response': {'answers': {box['questions'][0]['question']: choice}},
                   'cwd': str(self.project), 'session_id': 's1'}
        self.assertEqual(hook('ask-box', payload, self.home, self.project).returncode, 0)

    def expire_token(self, reason):
        old = (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=3)).isoformat()
        with mock.patch.object(asks, 'now_iso', return_value=old):
            asks.make_once(self.home, self.key, UPDATE, reason)

    def test_question_offers_only_run_once_and_dont_run(self):
        record = self.ask_first()
        self.assertIs(record['once'], True)
        question, = _askbox.ask_box(record)['questions']
        self.assertEqual([o['label'] for o in question['options']], ['Run once', "Don't run"])

    def test_saved_rules_do_not_skip_the_question(self):
        asks.save(self.home, 'all', '', '', exact=[UPDATE], patterns=['solis *', 'solis update *'])
        asks.save(self.home, 'project', self.key, '', exact=[UPDATE], patterns=['solis *'])
        self.ask_first()

    def test_run_once_passes_and_asks_again_after_the_token_expires(self):
        record = self.ask_first()
        self.answer(record, 'Run once')
        result = self.guard()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b'"permissionDecision": "allow"', result.stdout)
        self.assertEqual(self.guard('solis update --force').returncode, 2)  # the token is for this call only
        self.expire_token(record['reason'])
        self.assertEqual(self.guard().returncode, 2)

    def test_dont_run_and_a_forged_always_allow_save_nothing(self):
        for choice in ("Don't run", 'Always allow'):
            with self.subTest(choice=choice):
                record = self.records()[0] if self.records() else self.ask_first()
                self.answer(record, choice)
                self.assertEqual(self.guard().returncode, 2)
                self.assertEqual(asks.rule_list(self.home, self.key), [])

    def test_typed_yes_in_a_project_thread_passes_once(self):
        record = self.ask_first()
        at = datetime.datetime.fromisoformat(record['created'])
        check = _chat_yes.question(record['id'], record['reason'], 'Bash', UPDATE)
        entries = [*posted(at + datetime.timedelta(seconds=1), check),
                   reply(at + datetime.timedelta(seconds=3), f"yes {record['id']}")]
        transcript = write(self.tmp / 'session.jsonl', entries)
        result = self.guard(transcript=transcript)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.expire_token(record['reason'])
        self.assertEqual(self.guard(transcript=transcript).returncode, 2)  # that yes is spent

    def test_an_approved_update_opens_nothing_else(self):
        self.answer(self.ask_first(), 'Run once')
        for command in ('solis security automatic', f'{UPDATE}; solis security automatic', 'solis uninstall',
                        f'{UPDATE} && solis uninstall', f'{UPDATE} && rm ~/.solis/python'):
            with self.subTest(command=command):
                result = self.guard(command)
                self.assertNotIn(b'"permissionDecision": "allow"', result.stdout)
                if not command.endswith('solis uninstall'):  # the uninstall command refuses inside Claude itself
                    self.assertEqual(result.returncode, 2, result.stderr)

    def test_a_block_wins_over_the_update_question(self):
        result = self.guard(f'{UPDATE} && rm ~/.solis/python')
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(b'This updates Solis', result.stderr)
        self.assertEqual(self.records(), [])


if __name__ == '__main__':
    unittest.main()
