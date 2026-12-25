"""The question shows a tool's path before its long code; the reason line never misreports a yes or a cut question."""
import datetime, unittest

from test_chat_yes_thread_record import reply
from test_clear_approvals_e2e import REFUSED, Temp
from transcript_support import posted, write

import _askbox
import _chat_yes
from engine import asks

TOOL = 'mcp__browser__run_code'


class PathBeforeCode(unittest.TestCase):
    def test_path_stays_visible_however_long_the_code_is(self):
        code = 'z();' * 5000
        for path_key in ('path', 'file_path', 'notebook_path', 'url'):
            for code_key in ('code', 'script', 'command', 'cmd'):
                with self.subTest(path_key=path_key, code_key=code_key):
                    target = _askbox.target_of(TOOL, {path_key: 'D:/p/page', code_key: code})
                    self.assertIn(code, target)
                    for text in (_askbox.box_text(target), _chat_yes.question('abcd', 'runs code', TOOL, target)):
                        self.assertLess(text.index('D:/p/page'), text.index('z();'))


class ReasonLine(Temp):
    def hold(self, command, chat):
        data = {'session_id': 's1', 'transcript_path': write(self.tmp / 's.jsonl', chat)}
        return _askbox.hold('publishes', 'Bash', {'command': command}, data)

    def ask(self, command):
        """(the check's code, the text to post, a time just after it was made)."""
        message = self.hold(command, [])
        record = max(asks.fresh_pending(self.home, asks.project_key(self.project), 's1', 'Bash', command),
                     key=lambda r: r['created'])
        made = datetime.datetime.fromisoformat(record['created'])
        return record['id'], 'Legion check ' + message.split('.\n\nLegion check ', 1)[1], \
            lambda seconds: made + datetime.timedelta(seconds=seconds)

    def two_checks_then_yes_to_the_first(self):
        one, first, _ = self.ask('npm publish one')
        _, second, at = self.ask('npm publish two')
        return [*posted(at(.1), first, 'p1'), *posted(at(.2), second, 'p2'), reply(at(.9), f'yes {one}')]

    def test_yes_for_one_open_check_is_not_refused_when_the_other_is_asked(self):
        chat = self.two_checks_then_yes_to_the_first()
        message = self.hold('npm publish two', chat)
        self.assertIsNotNone(message)
        self.assertNotIn(REFUSED, message)

    def test_nor_after_the_first_call_has_used_it(self):
        chat = self.two_checks_then_yes_to_the_first()
        self.assertIsNone(self.hold('npm publish one', chat))
        message = self.hold('npm publish two', chat)
        self.assertIsNotNone(message)
        self.assertNotIn(REFUSED, message)

    def test_cut_question_is_not_said_to_be_shown_in_full(self):
        command = 'npm publish ' + 'x' * (_chat_yes.CHAT_SHOWN + 100)
        rid, _, at = self.ask(command)
        message = self.hold(command, [*posted(at(.1), f'Reply yes {rid}', 'p1'), reply(at(.7), f'yes {rid}')])
        self.assertIn('The rest is not shown', message)
        self.assertNotIn('shown in full', message)


if __name__ == '__main__':
    unittest.main()
