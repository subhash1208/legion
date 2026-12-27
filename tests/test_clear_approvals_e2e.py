"""0.8.1 through the real hook: the three real tries of 25 December, the block text, and code tools asked by their code."""
import datetime, os, tempfile, unittest
from pathlib import Path
from unittest import mock

from test_askbox import bash, hook
from test_chat_yes_reason import NOT_SHOWN, RELAYED, relay
from test_chat_yes_thread_record import reply
from transcript_support import posted, write

import _askbox
import _chat_yes
from engine import asks

REFUSED = 'Your last yes did not count: '


class Temp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home, self.project = self.tmp / 'solis', self.tmp / 'proj'
        self.project.mkdir()
        patcher = mock.patch.dict(os.environ, {'HOME': str(self.tmp), 'USERPROFILE': str(self.tmp),
                                               'SOLIS_HOME': str(self.home), 'CLAUDE_PROJECT_DIR': str(self.project)})
        patcher.start()
        self.addCleanup(patcher.stop)


class ThreeTries(Temp):
    def ask(self, chat):
        """Run the call; (result code, the text to post, its check's code)."""
        path = write(self.tmp / 's.jsonl', chat)
        result = hook('settings-guard', {**bash('solis update', self.project), 'transcript_path': path},
                      self.home, self.project)
        if result.returncode != 2:
            return result.returncode, '', ''
        message = result.stderr.decode('utf-8').replace('\r\n', '\n').rstrip('\n')
        head, text = message.split('.\n\nSolis check ', 1)
        return 2, 'Solis check ' + text, head[-4:]

    def at(self, pid, seconds):
        created = asks.read_pending(self.home, pid)['created']
        return datetime.datetime.fromisoformat(created) + datetime.timedelta(seconds=seconds)

    def test_relay_then_code_only_then_the_right_way(self):
        code, first, one = self.ask([])
        self.assertEqual(code, 2)
        self.assertNotIn(REFUSED, first)

        chat = [*posted(self.at(one, .1), first, 'p1'), relay(self.at(one, .7), f'yes {one}')]
        code, second, two = self.ask(chat)  # typed in the project chat
        self.assertEqual(code, 2)
        self.assertTrue(second.endswith(f'\n{REFUSED}{RELAYED}'), second)

        chat += [*posted(self.at(two, .1), f'Reply yes {two}', 'p2'), reply(self.at(two, .7), f'yes {two}')]
        code, third, three = self.ask(chat)  # typed in the thread, only the code shown
        self.assertEqual(code, 2)
        self.assertTrue(third.endswith(f'\n{REFUSED}{NOT_SHOWN}'), third)

        chat += [*posted(self.at(three, .1), third, 'p3'), reply(self.at(three, .7), f'yes {three}')]
        self.assertEqual(self.ask(chat)[0], 0)  # the whole text, reason line included, was posted

    def test_block_text_says_post_all_of_it_and_ends_with_the_reason(self):
        _, first, one = self.ask([])
        record = asks.read_pending(self.home, one)
        check = _chat_yes.question(one, record['reason'], 'Bash', 'solis update')
        self.assertEqual(first, check)
        chat = [*posted(self.at(one, .1), f'yes {one}?'), reply(self.at(one, .7), f'yes {one}')]
        message = _askbox.hold('This is a test.', 'Bash', {'command': 'solis update'},
                               {'session_id': 's1', 'transcript_path': write(self.tmp / 's.jsonl', chat)})
        for said in ('Call AskUserQuestion with exactly this input', 'post ALL of the text below as one message',
                     'word for word, starting with "Solis check", with nothing before it',
                     'also after a yes that did not count', 'without the whole check is refused', 'Then end your turn'):
            self.assertIn(said, message)
        self.assertLess(message.index('AskUserQuestion with exactly'), message.index('post ALL'))
        text = message.split('.\n\n', 1)[1]
        new = max(asks.fresh_pending(self.home, asks.project_key(self.project), 's1', 'Bash', 'solis update'),
                  key=lambda r: r['id'] != one)
        self.assertEqual(text, _chat_yes.question(new['id'], 'This is a test', 'Bash', 'solis update')
                         + f'\n{REFUSED}{NOT_SHOWN}')


class CodeTarget(Temp):
    TOOL = 'mcp__browser__run_code'

    def args(self, code, key='code'):
        return {'path': 'D:/p/page', key: code}

    def test_path_with_code_keeps_both_for_every_code_key(self):
        for key in ('code', 'script', 'command', 'cmd'):
            target = _askbox.target_of(self.TOOL, self.args('drop_all()', key))
            self.assertIn('drop_all()', target, key)
            self.assertIn('D:/p/page', target, key)
            for path_key in ('file_path', 'url', 'notebook_path'):
                self.assertIn('x()', _askbox.target_of(self.TOOL, {path_key: 'a', key: 'x()'}))

    def test_without_code_and_for_file_tools_the_target_is_the_path(self):
        for empty in ('', None):
            self.assertEqual(_askbox.target_of(self.TOOL, self.args(empty)), f'{self.TOOL} D:/p/page')
        for tool in ('Read', 'Write', 'Edit', 'NotebookEdit'):
            args = {'file_path': '/f', 'code': 'x', 'script': 'x', 'command': 'x', 'cmd': 'x'}
            self.assertEqual(_askbox.target_of(tool, args), f'{tool} /f')

    def hold(self, code):
        return _askbox.hold('runs code', self.TOOL, self.args(code), {'session_id': 's1'})

    def test_the_question_shows_the_code_and_a_saved_path_rule_does_not_approve_it(self):
        asks.save(self.home, 'all', '', '', exact=[f'{self.TOOL} D:/p/page'])
        message = self.hold('first()')
        self.assertIsNotNone(message)
        self.assertIn('first()', message.split('.\n\n', 1)[1])

    def test_run_once_fits_only_that_code(self):
        project, target = asks.project_key(self.project), _askbox.target_of(self.TOOL, self.args('first()'))
        self.hold('first()')  # the check's pending record, which the Run once answer belongs to
        [record] = asks.fresh_pending(self.home, project, 's1', self.TOOL, target)
        asks.make_once(self.home, project, target, record['reason'])
        self.assertIsNotNone(self.hold('second()'))
        self.assertIsNone(self.hold('first()'))


if __name__ == '__main__':
    unittest.main()
