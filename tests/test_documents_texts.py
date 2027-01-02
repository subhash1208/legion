"""The words Solis says and writes about documents that match the code: the exact lines, the answer format, and where the stamps are."""
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE_INIT = ROOT / 'lifecycle' / 'stages' / 'initialization' / 'state-init.md'
RUN_SKILL = ROOT / 'skills' / 'run' / 'SKILL.md'
REVERSE = ROOT / 'lifecycle' / 'stages' / 'inception' / 'reverse-engineering.md'
REQUIREMENTS = ROOT / 'lifecycle' / 'stages' / 'inception' / 'requirements-analysis.md'
README = ROOT / 'README.md'
INSTALL = ROOT / 'docs' / 'install.md'
EXACT_LINES = [
    'The code changed since I last wrote about it, so I updated ',
    ' of my notes; the rest still fit.',
    'The code changed since I last wrote about it; my notes still fit.',
    'I checked my older notes against the code.',
    ' of them.',
]


def read(path):
    return path.read_text(encoding='utf-8')


def section(text, pattern):
    """The text from the first match of pattern to the next markdown heading."""
    start = re.search(pattern, text).start()
    nxt = re.search(r'\n#{1,3} ', text[start + 1:])
    return text[start:start + 1 + (nxt.start() if nxt else len(text))]


class StateInitTexts(unittest.TestCase):
    def setUp(self):
        self.text = read(STATE_INIT)

    def test_exact_lines_for_the_user_are_in_the_engine_now(self):
        engine = ''.join(read(p) for p in (ROOT / 'engine').glob('*.py'))
        for line in EXACT_LINES:
            with self.subTest(line=line):
                self.assertIn(line, engine)
                self.assertNotIn(line, self.text)

    def test_the_check_is_a_step_and_names_its_parts(self):
        steps = self.text.index('## Steps')
        for word in ('outdated_documents', 'written_again_by', 'still fits', 'asked the user', 'solis run wait',
                     'documents-check.md', 'updated', 'describes', 'asked', 'check'):
            with self.subTest(word=word):
                self.assertGreater(self.text.find(word, steps), steps)

    def test_asked_documents_are_never_changed(self):
        self.assertIn('never change', self.text)

    def test_the_user_answer_is_written_under_its_line(self):
        self.assertIn('  answer: <their words>', self.text)
        self.assertIn('documents-check.md', self.text)

    def test_every_entry_written_again_says_nothing_and_reads_nothing(self):
        self.assertRegex(self.text, r'written_again_by[^\n]*(every|all)|(every|all)[^\n]*written_again_by')
        self.assertIn('say nothing', self.text)

    def test_code_is_right_without_a_requirements_stage_changes_the_line_and_asks_the_user(self):
        bullet = section(self.text, r'asked`: never change it')
        after = bullet[bullet.index('code is right'):]
        self.assertRegex(after[:500], r'requirements-analysis')
        self.assertRegex(after[:500], r'no (requirements-analysis )?stage|not in (this|the) run|has no')
        self.assertIn('asked the user', after[:500])

    def test_a_failed_check_is_said_nothing_about(self):
        self.assertIn('"failed"', self.text)

    def test_files_changed_by_solis_own_last_run_are_normal_and_every_changed_file_is_opened_first(self):
        self.assertIn('normal', self.text)
        self.assertNotIn('quick look', self.text)
        self.assertRegex(self.text, r'[Oo]pen every file in `changed` of each entry')

    def test_a_broken_asked_document_is_asked_about_before_any_other_stage_starts(self):
        self.assertRegex(self.text, r'before any other stage starts')

    def test_other_documents_follow_requirements_for_a_conflict_it_already_settles(self):
        self.assertRegex(self.text, r'requirements\.md[^\n]*still fits|still fits[^\n]*requirements\.md')


class RunSkillTexts(unittest.TestCase):
    def test_section_two_names_changed_since_changed_count_and_outdated_outputs(self):
        sec = section(read(RUN_SKILL), r'## 2\b')
        for word in ('changed_since', 'changed_count', 'outdated_outputs', 'outdated_documents', 'still fits'):
            with self.subTest(word=word):
                self.assertIn(word, sec)

    def test_section_two_says_bring_parts_up_to_date_and_never_change_asked(self):
        sec = section(read(RUN_SKILL), r'## 2\b')
        self.assertRegex(sec, r'before (you )?use')
        self.assertRegex(sec, r'[Nn]ever change an `asked` document')
        self.assertIn('ask the user', sec)

    def test_section_two_says_a_count_above_the_paths_shown_is_a_full_rescan(self):
        self.assertIn('full rescan', section(read(RUN_SKILL), r'## 2\b'))


class OtherTexts(unittest.TestCase):
    def test_reverse_engineering_step_one_uses_the_engine_list(self):
        step = section(read(REVERSE), r'Step 1\b')
        self.assertIn('changed_since', step)
        self.assertNotIn('git log', step)

    def test_reverse_engineering_rescans_what_a_send_back_names(self):
        text = read(REVERSE)
        self.assertRegex(text, r'(sent back|reopen)[^\n]*(whatever|regardless|always)')

    def test_requirements_step_one_carries_over_without_dropping(self):
        step = section(read(REQUIREMENTS), r'Step 1\b')
        self.assertIn('carry over', step)
        self.assertIn('never drop a line silently', step)

    def test_requirements_step_one_reads_the_answer_in_the_check_and_does_not_ask_again(self):
        step = section(read(REQUIREMENTS), r'Step 1\b')
        self.assertIn('documents-check.md', step)
        self.assertRegex(step, r'(does not|do not) ask (it )?again')

    def test_readme_how_a_run_works_has_the_agreed_sentence_and_names_no_stamp_file(self):
        text = read(README)
        how = section(text, r'## How a run works')
        self.assertIn('If the code changed since Solis last wrote about it, the next run checks its notes first and updates only the ones the change touches.', how)
        self.assertNotIn('documents.json', text)
        self.assertNotIn('code-versions', text)

    def test_install_names_the_stamp_files_outside_the_legion_move_list(self):
        text = read(INSTALL)
        self.assertIn('.solis/documents.json', text)
        for line in text.splitlines():
            if '.legion' in line:
                self.assertNotIn('documents.json', line)
                self.assertNotIn('code-versions', line)


if __name__ == '__main__':
    unittest.main()
