"""hooks/_chat_yes.py approves a check only for the user's typed "yes <id>" after Claude showed that check in the chat."""
import html, json, os, random, unittest
from transcript_support import Chat, human, posted, said, shown, wrapped

import _chat_yes


class ChatYesApproves(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()
        self.addCleanup(self.chat.cleanup)

    def approve(self, entries, chat=None):
        chat = chat or self.chat
        return _chat_yes.approved(chat.file(entries), [chat.record])

    def test_laptop_yes_after_the_check_is_approved(self):
        rid = self.chat.rid
        self.assertEqual(self.approve([said(self.chat.at(1), shown(rid)), human(self.chat.at(2), f'Yes, {rid}.')]),
                         self.chat.record)

    def test_laptop_yes_queued_while_claude_worked_is_approved(self):
        rid = self.chat.rid
        entries = [said(self.chat.at(1), shown(rid)), human(self.chat.at(2), f'yes {rid}', promptSource='queued')]
        self.assertEqual(self.approve(entries), self.chat.record)

    def test_an_attached_note_is_not_part_of_the_reply(self):
        rid = self.chat.rid
        note = '\n<system-reminder>\nMessage sent at 12:09.\n</system-reminder>'
        laptop, thread = [said(self.chat.at(1), shown(rid))], posted(self.chat.at(1), shown(rid))
        for entries in ([*laptop, human(self.chat.at(3), f'yes {rid}' + note)],
                        [*thread, wrapped(self.chat.at(3), f'yes {rid}' + html.escape(note))]):
            with self.subTest(reply=entries[-1]):
                self.assertEqual(self.approve(entries), self.chat.record)
        inside = note.replace('Message sent at 12:09.', f'yes {rid}')
        self.assertIsNone(self.approve([*laptop, human(self.chat.at(3), inside)]))

    def test_text_after_the_question_is_approved(self):
        rid = self.chat.rid
        entries = [said(self.chat.at(1), shown(rid) + '\nThanks, that is all.'), human(self.chat.at(2), f'yes {rid}')]
        self.assertEqual(self.approve(entries), self.chat.record)

    def test_blank_lines_before_the_question_are_approved(self):
        rid = self.chat.rid
        self.assertEqual(self.approve([said(self.chat.at(1), '\n\n' + shown(rid)), human(self.chat.at(2), f'yes {rid}')]),
                         self.chat.record)

    def test_project_thread_post_with_a_good_result_is_approved(self):
        rid = self.chat.rid
        entries = [*posted(self.chat.at(1), shown(rid)), wrapped(self.chat.at(3), html.escape(f'Yes, {rid}.'))]
        self.assertEqual(self.approve(entries), self.chat.record)

    def test_entity_encoded_space_in_the_wrapper_is_decoded_once(self):
        rid = self.chat.rid
        entries = [*posted(self.chat.at(1), shown(rid)), wrapped(self.chat.at(3), f'yes&#32;{rid}')]
        self.assertEqual(self.approve(entries), self.chat.record)

    def test_separator_without_a_space_before_the_id_is_approved(self):
        for form in ('yes,{}', 'yes:{}', 'Yes,{}.'):
            chat = Chat()
            self.addCleanup(chat.cleanup)
            typed = form.format(chat.rid)
            with self.subTest(typed=typed):
                entries = [said(chat.at(1), shown(chat.rid)), human(chat.at(2), typed)]
                self.assertEqual(_chat_yes.approved(chat.file(entries), [chat.record]), chat.record, typed)

    def test_check_shown_with_crlf_and_trailing_spaces_still_matches(self):
        rid = self.chat.rid
        text = shown(rid).replace('\n', '   \r\n')
        self.assertEqual(self.approve([said(self.chat.at(1), text), human(self.chat.at(2), f'yes {rid}')]), self.chat.record)

    def test_check_shown_with_indented_lines_still_matches(self):
        rid = self.chat.rid
        text = '\n'.join('    ' + ln for ln in shown(rid).split('\n'))
        self.assertEqual(self.approve([said(self.chat.at(1), text), human(self.chat.at(2), f'yes {rid}')]), self.chat.record)

    def test_command_with_backticks_is_approved(self):
        target = 'echo `date` ```x``` $(id)'
        chat = Chat(target=target)
        self.addCleanup(chat.cleanup)
        entries = [said(chat.at(1), shown(chat.rid, target)), human(chat.at(2), f'yes {chat.rid}')]
        self.assertEqual(_chat_yes.approved(chat.file(entries), [chat.record]), chat.record)

    def test_command_over_1500_characters_is_approved_with_its_cut_note(self):
        target = 'git log ' + 'x' * 2000
        chat = Chat(target=target)
        self.addCleanup(chat.cleanup)
        text = shown(chat.rid, target)
        self.assertIn('(This is the first 1500 of 2008 characters. The rest is not shown.)', text)
        entries = [said(chat.at(1), text), human(chat.at(2), f'yes {chat.rid}')]
        self.assertEqual(_chat_yes.approved(chat.file(entries), [chat.record]), chat.record)

    def test_yes_past_the_last_4_mb_is_approved(self):
        rid = self.chat.rid
        filler = ['x' * 1000] * 4500  # over TAIL_BYTES of lines that do not parse, before the check
        entries = [said(self.chat.at(1), shown(rid)), human(self.chat.at(2), f'yes {rid}')]
        lines = filler + [json.dumps(e) for e in entries]
        self.chat.path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        self.assertGreater(os.path.getsize(self.chat.path), _chat_yes.TAIL_BYTES)
        self.assertEqual(_chat_yes.approved(str(self.chat.path), [self.chat.record]), self.chat.record)


class TriggerBody(unittest.TestCase):
    def test_body_is_the_unescaped_text_of_the_single_trigger_tag(self):
        text = '<wake><message trigger="true" from="human" trust="principal">a &lt;b&gt; &amp; c</message></wake>'
        self.assertEqual(_chat_yes.trigger_body(text), 'a <b> & c')

    def test_round_trip_of_random_bodies(self):  # a property: escaping, then reading the wrapper, gives back the typed words
        rng = random.Random(20261222)
        alphabet = 'abcXYZ019 <>&"\'/=;#:.,!?\n\t'
        for case in range(300):
            body = ''.join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
            text = f'<message trigger="true" from="human" trust="principal">{html.escape(body)}</message>'
            with self.subTest(case=case, body=body):
                self.assertEqual(_chat_yes.trigger_body(text), body)


class YesWords(unittest.TestCase):
    def test_every_case_and_spacing_variant_of_yes_id_is_approved(self):  # a property over the variants of one yes
        rng = random.Random(20261223)
        for case in range(40):
            chat = Chat()
            try:
                lead = rng.choice(['yes', 'YES', 'Yes', 'yEs'])
                sep = rng.choice([' ', ', ', ': ', '  ', ' , '])
                tail = rng.choice(['', '.', '!', '?', '...', '!!'])
                typed = f'{lead}{sep}{chat.rid.upper() if case % 2 else chat.rid}{tail}'
                entries = [said(chat.at(1), shown(chat.rid)), human(chat.at(2), typed)]
                with self.subTest(case=case, typed=typed):
                    self.assertEqual(_chat_yes.approved(chat.file(entries), [chat.record]), chat.record)
            finally:
                chat.cleanup()


if __name__ == '__main__':
    unittest.main()
