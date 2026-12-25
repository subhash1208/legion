"""0.8.0 review regressions: functions, parentheses, PowerShell backslashes and script blocks against saved rules."""
import re, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))
sys.path.insert(0, str(ROOT))
import _askbox  # noqa: E402
from engine import asks  # noqa: E402

SAVED = ['ls *', 'echo *', 'try *']


def approves(tool, command, patterns=SAVED):
    store = {'projects': {}, 'all': {'patterns': patterns}, 'sessions': {}}
    return _askbox.approved(store, 'p', 's', tool, command)


class Review(unittest.TestCase):
    def test_commands_hiding_another_program_are_not_approved(self):
        for tool, command in (('Bash', 'ls () { rm -rf build; }; ls'), ('Bash', 'ls () ( rm -rf build ); ls'),
                              ('PowerShell', 'echo (Remove-Item -Recurse build)'),
                              ('PowerShell', 'ls C:\\; Remove-Item -Recurse build'), ('PowerShell', 'ls C:\\& Remove-Item x'),
                              ('PowerShell', 'try { rm -r x } catch {}')):
            with self.subTest(tool=tool, command=command):
                self.assertFalse(approves(tool, command))

    def test_harmless_quotes_and_backslashes_stay_approved(self):
        for tool, command in (('Bash', 'echo "a (b) c"'), ('PowerShell', 'echo "a (b) c"'), ('PowerShell', 'ls C:\\x\\'),
                              ('Bash', 'ls a\\;b'), ('Bash', 'echo a\\&b')):
            with self.subTest(tool=tool, command=command):
                self.assertTrue(approves(tool, command))

    def test_long_powershell_chain_boxes_stay_in_step_and_then_approve(self):
        parts = ['ls C:\\a\\', 'echo C:\\b\\', 'ls C:\\c\\', 'echo C:\\d\\', 'ls C:\\e\\', 'echo C:\\f\\', 'ls C:\\g\\', 'echo h']
        command = '; '.join(parts)
        with tempfile.TemporaryDirectory() as tmp:
            home, project = Path(tmp) / 'legion', asks.project_key(tmp)
            record = asks.new_pending(home, {'project': project, 'session': 's', 'tool': 'PowerShell', 'target': command,
                                             'reason': 'r', 'created': asks.now_iso(), 'stage': 0})
            box, asked = _askbox.ask_box(record), []
            for _ in parts:  # never more boxes than parts
                answers = {}
                for q in box['questions']:
                    part = re.fullmatch(r'Which rule for part (\d+): (.*)\?', q['question'])
                    if part:
                        asked.append((int(part[1]), part[2]))
                        answers[q['question']] = 'Base command'
                    else:
                        answers[q['question']] = 'This project' if q['header'] == 'Where' else 'Always allow'
                box = _askbox.answer(home, record, answers)
                if box is None:
                    break
                record, = asks.fresh_pending(home, project, 's', 'PowerShell', command)  # the progress ask-box would read
            self.assertIsNone(box)
            self.assertEqual(asked, list(enumerate(parts, 1)))
            self.assertTrue(_askbox.approved(asks.read_store(home), project, 's', 'PowerShell', command))


if __name__ == '__main__':
    unittest.main()
