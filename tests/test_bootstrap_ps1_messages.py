"""install.ps1 messages: the list of missing programs, the winget failure text, the plain-words lines and the download line.
Runs use a copy of the script with mise and winget replaced, so nothing is installed."""
import os, shutil, tempfile, unittest
from pathlib import Path

from ps1_support import PS, REG_STUBS, SCRIPT, copy_script, driver, ps

MISE_READY = "function Test-MiseTools { $true }\n"
WINGET_FAILS = "function winget { $global:LASTEXITCODE = 1 }\n"
GIT_WHY = 'Solis and Claude Code use Git to get plugins and to run safety checks.'
READY = ("Solis needs Node 26 and Python 3.14. A small tool called mise installs them, and its folder goes on your Path "
         "so Solis's safety checks can find them.")
DOWNLOAD = 'Downloading and installing Claude Code. This can take a few minutes, and nothing may show until it is done.'


@unittest.skipUnless(PS and os.name == 'nt', 'install.ps1 is the Windows installer')
class InstallScriptMessages(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {'SOLIS_HOME': str(self.tmp / 'solis'), 'CLAUDE_CONFIG_DIR': str(self.tmp / 'claude'),
                    'SOLIS_BIN': str(self.tmp / 'bin'), 'USERPROFILE': str(self.tmp)}

    def run_copy(self, args, missing, stubs=''):
        copy = copy_script(self.tmp, REG_STUBS + MISE_READY + stubs)
        return ps(['-File', str(copy), *args], {'SOLIS_FAKE_MISSING': missing, **self.env})

    def dry_run(self, missing):
        r = self.run_copy(['-DryRun'], missing)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_one_missing_program_is_named_in_the_singular(self):
        out = self.dry_run('claude')
        self.assertIn('Solis needs this program, and this computer does not have it:\n  - Claude Code\n', out)
        self.assertNotIn('winget', out)

    def test_two_missing_programs_name_only_those_and_give_the_winget_lines_for_git(self):
        out = self.dry_run('git,claude')
        self.assertIn('Solis needs these programs, and this computer does not have them:\n  - Git\n  - Claude Code\n'
                      "Git comes through winget, Microsoft's own installer. Installing it accepts its licence terms and "
                      "winget's terms.\nTo read about it first: winget show Git.Git\n"
                      'Windows may ask you to allow changes, for Git. Choose Yes.\n', out)
        self.assertNotIn('mise', out.split('Getting ready')[0])

    def test_three_missing_programs_give_both_winget_lines(self):
        out = self.dry_run('git,mise,claude')
        self.assertIn('Solis needs these programs, and this computer does not have them:\n  - Git\n'
                      '  - mise, a small tool that installs Node 26 and Python 3.14\n  - Claude Code\n'
                      "Git and mise come through winget, Microsoft's own installer. Installing them accepts their licence "
                      "terms and winget's terms.\nTo read about them first: winget show Git.Git, winget show jdx.mise\n"
                      'Windows may ask you to allow changes, for Git and for Microsoft Visual C++ (mise needs it). Choose Yes.\n',
                      out)

    def test_mise_alone_gets_its_own_winget_lines_in_the_singular(self):
        out = self.dry_run('mise')
        self.assertIn('Solis needs this program, and this computer does not have it:\n'
                      '  - mise, a small tool that installs Node 26 and Python 3.14\n'
                      "mise comes through winget, Microsoft's own installer. Installing it accepts its licence terms and "
                      "winget's terms.\nTo read about it first: winget show jdx.mise\n"
                      'Windows may ask you to allow changes, for Microsoft Visual C++ (mise needs it). Choose Yes.\n', out)

    def test_nothing_missing_prints_no_list(self):
        out = self.dry_run('none')
        self.assertNotIn('does not have', out)
        self.assertNotIn('winget show', out)

    def test_plain_words_lines_show_before_the_installs(self):
        out = self.dry_run('git,mise,claude')
        self.assertIn(GIT_WHY, out)
        self.assertIn(READY, out)
        self.assertLess(out.index(READY), out.index(GIT_WHY))
        self.assertIn("Would check that Git for Windows is ready for Solis's safety checks.", out)

    def test_claude_download_line_comes_before_the_fetch(self):
        out = self.dry_run('claude')
        self.assertLess(out.index(DOWNLOAD), out.index('Would run: Invoke-WebRequest https://claude.ai/install.ps1'))

    def test_missing_list_shows_before_the_cannot_ask_exit(self):
        r = self.run_copy(['-NonInteractive'], 'git,claude')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertLess(r.stdout.index('Solis needs these programs'), r.stdout.index('I cannot ask you here'))
        self.assertIn('-Yes', r.stdout)
        self.assertNotIn('Running:', r.stdout)

    def test_winget_failure_for_git_names_git_and_its_page(self):
        r = self.run_copy(['-Yes'], 'git', WINGET_FAILS)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('Problem: winget could not install Git (its message is above). If you chose No when Windows asked, '
                      'run this again and choose Yes. Or install Git yourself from https://git-scm.com/download/win, '
                      'then run this again.', r.stdout)

    def test_winget_failure_for_mise_names_mise_and_its_page(self):
        r = self.run_copy(['-Yes'], 'mise', WINGET_FAILS)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('Problem: winget could not install mise (its message is above). If you chose No when Windows asked, '
                      'run this again and choose Yes. Or install mise yourself from https://mise.jdx.dev/installing-mise.html, '
                      'then run this again.', r.stdout)

    def test_no_winget_names_only_the_missing_program_and_its_link(self):
        r = self.run_copy(['-DryRun'], 'git,winget')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertLess(r.stdout.index('  - Git'), r.stdout.index('I need winget (Windows Package Manager) to install Git, and it was not found.'))
        self.assertIn('  Git:  https://git-scm.com/download/win\n  Install it, then run this again.\n', r.stdout)
        self.assertNotIn('mise.jdx.dev', r.stdout)
        self.assertNotIn('winget show', r.stdout)
        self.assertNotIn('Windows may ask you to allow changes', r.stdout)

    def test_no_winget_for_both_names_both_and_their_links(self):
        r = self.run_copy(['-DryRun'], 'git,mise,winget')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('I need winget (Windows Package Manager) to install Git and mise, and it was not found.\n'
                      '  Git:  https://git-scm.com/download/win\n'
                      '  mise: https://mise.jdx.dev/installing-mise.html\n'
                      '  Install them, then run this again.\n', r.stdout)
        self.assertNotIn('winget show', r.stdout)

    def test_no_winget_with_only_claude_missing_does_not_stop(self):
        r = self.run_copy(['-DryRun'], 'claude,winget')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('I need winget', r.stdout)

    def test_git_for_windows_missing_says_safety_checks_need_it(self):
        env = {'ProgramFiles': str(self.tmp / 'nope'), 'ProgramFiles(x86)': str(self.tmp / 'nope')}
        body = ("$env:Path = 'C:\\Windows\\System32'\n${env:ProgramFiles(x86)} = '%s'\n"
                "$env:ProgramFiles = '%s'\n$env:LOCALAPPDATA = '%s'\n'found=' + (Test-HookSh)\n"
                % (self.tmp / 'nope', self.tmp / 'nope', self.tmp / 'nope'))
        r = driver(self.tmp, body, {'SOLIS_FAKE_MISSING': 'git,sh', **env})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('found=False', r.stdout)
        self.assertIn("Problem: Git for Windows was not found, and Solis's safety checks need it.", r.stdout)
        self.assertIn('  Fix: install Git from https://git-scm.com/download/win and run this again.', r.stdout)


if __name__ == '__main__':
    unittest.main()
