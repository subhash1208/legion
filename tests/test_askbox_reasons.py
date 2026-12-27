"""Once-tokens with reasons: each check needs its own yes, the second question names the earlier yes, and the answer renews both."""
import datetime, hashlib, json, os, shutil, tempfile, unittest
from pathlib import Path
from unittest import mock

from transcript_support import human, said, shown, write

import _askbox  # noqa: E402
import _chat_yes  # noqa: E402
from engine import asks  # noqa: E402

LONG = 'git log ' + 'x' * 100000  # over the guard's budget: a simple box, Run once or Don't run
ALPHA, BETA, GAMMA = 'alpha check', 'beta check', 'gamma check'  # sorted in the order they are asked


def minutes_ago(minutes):
    return (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=minutes)).isoformat()


class Reasons(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.project = self.tmp / 'solis', self.tmp / 'proj'
        self.project.mkdir()
        self.key = asks.project_key(self.project)
        env = mock.patch.dict(os.environ, {'SOLIS_HOME': str(self.home), 'CLAUDE_PROJECT_DIR': str(self.project)})
        env.start()
        self.addCleanup(env.stop)
        self.data = {'cwd': str(self.project), 'session_id': 's1'}

    def hold(self, reason, command=LONG, data=None):
        return _askbox.hold(reason, 'Bash', {'command': command}, data or self.data)

    def ask(self, reason, command=LONG):
        message = self.hold(reason, command)
        self.assertIsNotNone(message, reason)
        return message

    def record(self, reason, command=LONG):
        found = sorted((r for r in asks.fresh_pending(self.home, self.key, 's1', 'Bash', command) if r['reason'] == reason),
                       key=lambda r: r['created'])
        return found[-1]

    def answer(self, record, label):
        question = _askbox.ask_box(record)['questions'][0]['question']
        return _askbox.answer(self.home, record, {question: label})

    def stale(self, reason, command=LONG):
        """Moves a once-token's creation back three minutes, so its two-minute window has run out."""
        path = asks.once_path(self.home, self.key, command, reason)
        data = json.loads(path.read_text(encoding='utf-8'))
        path.write_text(json.dumps({**data, 'created': minutes_ago(3)}), encoding='utf-8')

    def test_second_check_names_the_first_yes_in_box_block_message_and_chat(self):
        self.ask(ALPHA)
        self.answer(self.record(ALPHA), 'Run once')
        message = self.ask(BETA)
        second = self.record(BETA)
        self.assertEqual(second['also'], [ALPHA])
        wording = f"Another check also asks: {BETA}. Your yes also covers what you already approved for this command: {ALPHA}"
        box_question = _askbox.ask_box(second)['questions'][0]['question']
        self.assertTrue(box_question.startswith(f'Solis check: {wording}. Run this?'), box_question)  # the box
        self.assertIn(f'Solis check: {wording}. Ask the user before running this.', message)  # the block message
        self.assertIn(f"Solis check {second['id']}: {wording}. The command:", message)  # the chat text

    def test_each_reason_passes_after_its_own_yes_and_the_second_yes_renews_both(self):
        self.ask(ALPHA)
        self.answer(self.record(ALPHA), 'Run once')
        self.ask(BETA)
        self.answer(self.record(BETA), 'Run once')
        self.assertIsNone(self.hold(ALPHA))
        self.assertIsNone(self.hold(BETA))

    def test_second_yes_after_two_minutes_still_passes_both(self):
        with mock.patch.object(asks, 'now_iso', return_value=minutes_ago(3)):
            self.ask(ALPHA)
            self.answer(self.record(ALPHA), 'Run once')
        self.ask(BETA)
        self.answer(self.record(BETA), 'Run once')
        self.assertIsNone(self.hold(ALPHA))
        self.assertIsNone(self.hold(BETA))

    def test_first_token_alone_is_expired_after_two_minutes(self):
        with mock.patch.object(asks, 'now_iso', return_value=minutes_ago(3)):
            self.ask(ALPHA)
            self.answer(self.record(ALPHA), 'Run once')
        self.assertIsNotNone(self.hold(ALPHA))

    def test_dont_run_renews_nothing(self):
        self.ask(ALPHA)
        self.answer(self.record(ALPHA), 'Run once')
        self.stale(ALPHA)
        self.ask(BETA)
        self.answer(self.record(BETA), "Don't run")
        self.assertFalse(asks.once_path(self.home, self.key, LONG, BETA).exists())
        self.assertIsNotNone(self.hold(ALPHA))
        self.assertIsNotNone(self.hold(BETA))

    def test_no_answer_renews_nothing(self):
        self.ask(ALPHA)
        self.answer(self.record(ALPHA), 'Run once')
        self.stale(ALPHA)
        self.ask(BETA)
        self.answer(self.record(BETA), None)
        self.assertFalse(asks.once_path(self.home, self.key, LONG, BETA).exists())
        self.assertIsNotNone(self.hold(ALPHA))

    def test_another_command_renews_nothing(self):
        other = LONG + ' '
        self.ask(ALPHA)
        self.answer(self.record(ALPHA), 'Run once')
        self.stale(ALPHA)
        self.ask(BETA, other)
        self.assertEqual(self.record(BETA, other)['also'], [])  # the first yes is for the other command: not named
        self.answer(self.record(BETA, other), 'Run once')
        self.assertIsNotNone(self.hold(ALPHA))

    def test_old_style_token_without_a_reason_is_not_accepted_or_named(self):
        digest = hashlib.sha256(json.dumps([self.key, LONG], ensure_ascii=False).encode('utf-8')).hexdigest()
        (self.home / 'asks').mkdir(parents=True, exist_ok=True)
        (self.home / 'asks' / f'once-{digest}.json').write_text(
            json.dumps({'created': minutes_ago(0), 'project': self.key, 'target': LONG}), encoding='utf-8')
        message = self.ask(ALPHA)
        self.assertNotIn('Another check', message)
        self.assertEqual(self.record(ALPHA)['also'], [])

    def test_three_checks_in_a_row_each_names_the_earlier_yeses(self):
        self.ask(ALPHA)
        self.answer(self.record(ALPHA), 'Run once')
        self.ask(BETA)
        self.answer(self.record(BETA), 'Run once')
        message = self.ask(GAMMA)
        self.assertEqual(self.record(GAMMA)['also'], [ALPHA, BETA])
        self.assertIn(f'Your yes also covers what you already approved for this command: {ALPHA}; {BETA}', message)
        self.answer(self.record(GAMMA), 'Run once')
        for reason in (ALPHA, BETA, GAMMA):
            self.assertIsNone(self.hold(reason), reason)

    def test_typed_yes_for_the_second_question_passes_both(self):
        self.ask(ALPHA)
        self.answer(self.record(ALPHA), 'Run once')
        self.ask(BETA)
        second = self.record(BETA)
        created = datetime.datetime.fromisoformat(second['created'])
        transcript = write(self.tmp / 'session.jsonl', [
            said(created + datetime.timedelta(seconds=1), shown(second['id'], LONG, _chat_yes.shown_reason(second), 'Bash')),
            human(created + datetime.timedelta(seconds=2), f"yes {second['id']}")])
        data = {**self.data, 'transcript_path': transcript}
        self.assertIsNone(self.hold(BETA, data=data))
        self.assertIsNone(self.hold(ALPHA))

    def test_the_first_check_accepts_a_typed_yes_that_named_it_even_when_it_runs_first(self):
        self.ask(ALPHA)
        self.answer(self.record(ALPHA), 'Run once')
        self.ask(BETA)
        self.stale(ALPHA)  # answered slowly: alpha's own two minutes are over
        second = self.record(BETA)
        created = datetime.datetime.fromisoformat(second['created'])
        transcript = write(self.tmp / 'session.jsonl', [
            said(created + datetime.timedelta(seconds=1), shown(second['id'], LONG, _chat_yes.shown_reason(second), 'Bash')),
            human(created + datetime.timedelta(seconds=2), f"yes {second['id']}")])
        data = {**self.data, 'transcript_path': transcript}
        self.assertIsNotNone(self.hold(GAMMA, data=data))  # a check that question did not name still asks
        self.assertIsNone(self.hold(ALPHA, data=data))
        self.assertIsNone(self.hold(BETA, data=data))

    def test_a_token_keeps_no_command_and_old_ones_are_removed(self):
        secret = LONG + ' --token hunter2-secret'
        self.ask(ALPHA, secret)
        self.answer(self.record(ALPHA, secret), 'Run once')
        token = asks.once_path(self.home, self.key, secret, ALPHA)
        text = token.read_text(encoding='utf-8')
        self.assertNotIn('hunter2', text)
        self.assertNotIn(self.project.name, text)
        with mock.patch.object(asks, 'now_iso', return_value=minutes_ago(31)):
            asks.make_once(self.home, self.key, secret, ALPHA)
        self.ask(BETA)  # any later question, for any command
        self.assertFalse(token.exists())

    def test_first_yes_older_than_thirty_minutes_is_not_named(self):
        self.ask(ALPHA)
        with mock.patch.object(asks, 'now_iso', return_value=minutes_ago(31)):
            self.answer(self.record(ALPHA), 'Run once')
        message = self.ask(BETA)
        self.assertEqual(self.record(BETA)['also'], [])
        self.assertNotIn('Another check', message)

    def test_question_without_another_yes_keeps_the_plain_wording(self):
        message = self.ask(ALPHA)
        self.assertIn(f'Solis check: {ALPHA}. Ask the user before running this.', message)
        self.assertNotIn('Another check', message)
        self.assertNotIn('Your yes also covers', message)


if __name__ == '__main__':
    unittest.main()
