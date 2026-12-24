"""A project-thread reply as Claude Code 2.1.358 records it (no ownTypedPost key), rebuilt from the 24 December record."""
import unittest
from transcript_support import Chat, human, posted, shown, stamp

import _chat_yes

FLAGS = ('projectsUserTurn', 'textNotTyped', 'mayNotBeTyped', 'verifiedSlackHumanTurn', 'projectsSession')


def reply(at, typed, drop=(), **change):
    """The record as it was written; `change` overrides a field and `drop` removes one."""
    text = ('<wake reason="mention" current-time="2026-12-24T10:00:00Z"><project name="p" id="proj_x"><thread ts="1.0">'
            '<message trigger="true" from="human" trust="principal" author="A" author-id="user_x" id="cmsg_x" '
            f'sent-at="2026-12-24T10:00:00Z" surface="app" mention="true">{typed}</message></thread></project>'
            '<system-note>Reply in the thread.</system-note></wake>')
    entry = {'type': 'user', 'origin': {'kind': 'human'}, 'promptSource': 'sdk', 'timestamp': stamp(at),
             'message': {'role': 'user', 'content': text}, **{flag: True for flag in FLAGS}, **change}
    return {k: v for k, v in entry.items() if k not in drop}


class ThreadRecord(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()
        self.addCleanup(self.chat.cleanup)
        self.post = posted(self.chat.at(1), shown(self.chat.rid))
        self.yes = f'yes {self.chat.rid}'

    def approve(self, *after, post=None):
        return _chat_yes.approved(self.chat.file([*(self.post if post is None else post), *after]), [self.chat.record])

    def test_reply_without_own_typed_post_is_approved(self):
        entry = reply(self.chat.at(3), self.yes)
        self.assertNotIn('ownTypedPost', entry)
        self.assertEqual(self.approve(entry), self.chat.record)

    def test_reply_with_own_typed_post_true_needs_no_verified_flag(self):
        entry = reply(self.chat.at(3), self.yes, drop=('verifiedSlackHumanTurn',), ownTypedPost=True)
        self.assertEqual(self.approve(entry), self.chat.record)

    def test_absent_key_without_an_exact_verified_flag_is_refused(self):
        self.assertIsNone(self.approve(reply(self.chat.at(3), self.yes, drop=('verifiedSlackHumanTurn',))))
        for value in (False, None, 'true', 1, 'True', []):
            with self.subTest(value=value):
                self.assertIsNone(self.approve(reply(self.chat.at(3), self.yes, verifiedSlackHumanTurn=value)))

    def test_own_typed_post_present_but_not_true_is_refused(self):
        for value in (False, None, 'true', 1, 0, '', {}):
            with self.subTest(value=value):
                self.assertIsNone(self.approve(reply(self.chat.at(3), self.yes, ownTypedPost=value)))

    def test_turn_flag_that_is_not_exactly_true_takes_the_laptop_rules(self):
        for value in (False, 'true', 1, None):
            with self.subTest(value=value):
                self.assertIsNone(self.approve(reply(self.chat.at(3), self.yes, projectsUserTurn=value)))

    def test_wrong_id_is_refused(self):
        wrong = f'{(int(self.chat.rid, 16) + 1) % 65536:04x}'
        self.assertIsNone(self.approve(reply(self.chat.at(3), f'yes {wrong}')))

    def test_changed_posted_check_is_refused(self):
        post = posted(self.chat.at(1), shown(self.chat.rid, 'npm publish --access restricted'))
        self.assertIsNone(self.approve(reply(self.chat.at(3), self.yes), post=post))
        self.assertIsNone(self.approve(reply(self.chat.at(3), self.yes), post=[]))

    def test_reply_older_than_the_check_is_refused(self):
        self.assertIsNone(self.approve(reply(self.chat.at(-60), self.yes)))

    def test_later_message_cancels_the_yes(self):
        yes = reply(self.chat.at(3), self.yes)
        for later in (reply(self.chat.at(4), 'wait'), reply(self.chat.at(4), self.yes, ownTypedPost=False),
                      human(self.chat.at(4), 'no')):
            with self.subTest(later=later):
                self.assertIsNone(self.approve(yes, later))


if __name__ == '__main__':
    unittest.main()
