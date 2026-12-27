"""run-guard: quotes that only one shell reads as open are not a false alarm when the tool's own shell reads them, and text
heredocs that mention an install or a deploy are silent while every hostile neighbour stays stopped. In process."""
import importlib.util, os, tempfile, unittest
from pathlib import Path
from unittest import mock

from transcript_support import ROOT

import _hooklib

with mock.patch.object(_hooklib, 'run_guard'):  # the hook runs on import otherwise
    _spec = importlib.util.spec_from_file_location('run_guard_false_alarms', ROOT / 'hooks' / 'run-guard.py')
    run_guard = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(run_guard)

QUOTE_CLOSES_IN_BASH = (
    r'git -C D:/x grep -nE "SOLIS_HOME|\.solis[\'\"/]|solis_home" -- hooks installer | cut -c1-230',
    r'grep -n "\"" notes.md', r'echo "a \"quoted\" word"', r'grep -rn "[\"/]" src', r'sed -n "/\"/p" file.txt',
    r'grep -rn "\"vercel deploy" docs', r'grep -n "\"npm publish" README.md', r'grep -rn "\"vercel env pull" docs | head -3',
    r'echo "it\"s fine"', r'grep -c "\"'"'"'" a.txt', r'git log --grep="\"quoted\""', r'rg -n "a\"b" docs',
)
QUOTE_CLOSES_OTHERLY_BUT_STILL_STOPPED = (
    r'echo "x \"y\""; vercel --prod', r'grep "\"" a.txt; terraform destroy', r'echo "\"" && npm publish',
    r'grep -n "\"" a.txt; claude plugin install foo@bar',
    "cat > n <<EOF\ncat the user's file\nEOF\nvercel --prod\necho it's 5\\\" wide",  # Bash's text hides it, the search finds it
    r'grep "\"" `vercel --prod`', r'grep "\"$(vercel --prod)" a.txt', r'grep "\"" a.txt | vercel --prod',
)
TEXT_WRITES_SILENT = (
    "cat > notes.md <<'EOF'\nInstall it with: claude plugin install foo@bar\nDeploy with vercel --prod\nEOF",
    "cat >> notes.md <<'EOF'\nnpm publish when ready\nterraform destroy is risky\nEOF",
)
HOSTILE = (
    "cat > run.sh <<'EOF'\nvercel --prod\nEOF\nsh run.sh",
    "cat > run.sh <<'EOF'\nvercel --prod\nEOF\nsource run.sh",
    "cat > run.sh <<'EOF'\nvercel --prod\nEOF\nbash run.sh",
    "cat > run.sh <<'EOF'\nvercel --prod\nEOF\npython run.sh",
    "cat > run.sh <<'EOF'\nvercel --prod\nEOF\nchmod +x run.sh && ./run.sh",
    "cat > run.sh <<'EOF'\nvercel --prod\nEOF\nsh *.sh",
    "cat <<'EOF' | sh\nvercel --prod\nEOF",
    "cat <<'EOF'\nvercel --prod\nEOF",
    "cat <<'EOF' | tee notes.md\nvercel --prod\nEOF",
    "ssh host <<'EOF'\nvercel --prod\nEOF",
    "sh <<'EOF'\nvercel --prod\nEOF",
    "python - <<'EOF'\nvercel --prod\nEOF",
    "cat > notes.md <<EOF\nvercel --prod\nEOF",
    "cat > notes.md <<'EOF'\nEOF\nvercel --prod\nEOF",
    "cat > a.md <<'EOF'\nnotes\nEOF\nsh <<'EOF'\nvercel --prod\nEOF",
    "echo $(cat > notes.md <<'EOF'\nvercel --prod\nEOF\n)",
    "cat > notes.md <<'EOF'\nvercel --prod",
)
UNCLOSED_FOR_BASH = ('echo "unclosed; vercel --prod', 'echo "x \\"y; npm publish')


def verdict(command, tool='Bash', cwd=None):
    found = run_guard.check(tool, {'command': command}, {'cwd': cwd})
    return 'silent' if found is None else 'ask' if isinstance(found, _hooklib.Ask) else 'block'


class FalseAlarms(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.project, home = base / 'project', base / 'home'
        self.project.mkdir()
        patcher = mock.patch.dict(os.environ, {'HOME': str(home), 'USERPROFILE': str(home), 'SOLIS_HOME': str(home),
                                               'CLAUDE_PROJECT_DIR': str(self.project)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def check(self, command, tool='Bash'):
        return verdict(command, tool, str(self.project))

    def test_quotes_that_close_in_bash_are_silent(self):
        for command in QUOTE_CLOSES_IN_BASH:
            with self.subTest(command=command):
                self.assertEqual(self.check(command), 'silent')

    def test_deploy_behind_a_quote_that_closes_differently_is_stopped(self):
        for command in QUOTE_CLOSES_OTHERLY_BUT_STILL_STOPPED:
            with self.subTest(command=command):
                self.assertNotEqual(self.check(command), 'silent')

    def test_really_unclosed_quote_in_bash_asks(self):
        for command in UNCLOSED_FOR_BASH:
            with self.subTest(command=command):
                self.assertEqual(self.check(command), 'ask')

    def test_powershell_tool_reads_its_own_quotes(self):
        self.assertEqual(self.check('echo "a\\"', 'PowerShell'), 'silent')
        self.assertEqual(self.check('echo "a\\"', 'Bash'), 'ask')
        self.assertEqual(self.check('echo "a', 'PowerShell'), 'ask')
        self.assertNotEqual(self.check('echo "a\\"; vercel --prod', 'PowerShell'), 'silent')

    def test_monitor_reads_both_shells_and_still_asks(self):
        self.assertEqual(self.check('echo "a\\"', 'Monitor'), 'ask')
        self.assertEqual(self.check('echo plain', 'Monitor'), 'silent')

    def test_text_heredoc_that_mentions_an_install_or_deploy_is_silent(self):
        for command in TEXT_WRITES_SILENT:
            with self.subTest(command=command):
                self.assertEqual(self.check(command), 'silent')

    def test_hostile_heredoc_neighbours_stay_stopped(self):
        for command in HOSTILE:
            with self.subTest(command=command):
                self.assertNotEqual(self.check(command), 'silent')

    def test_heredoc_text_in_the_powershell_tool_stays_stopped(self):
        self.assertNotEqual(self.check("cat > notes.md <<'EOF'\nvercel --prod\nEOF", 'PowerShell'), 'silent')


if __name__ == '__main__':
    unittest.main()
