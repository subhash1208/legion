import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'hooks/research-write-guard.py'


class ResearchGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'proj'
        (self.root / 'docs/research').mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, payload):
        env = {**os.environ, 'CLAUDE_PROJECT_DIR': str(self.root)}
        text = payload if isinstance(payload, str) else json.dumps(payload)
        return subprocess.run([sys.executable, str(HOOK)], input=text, env=env, capture_output=True, text=True).returncode

    def call(self, tool, tool_input, agent='researcher'):
        payload = {'tool_name': tool, 'tool_input': tool_input}
        return self.run_hook(payload | ({'agent_type': agent} if agent else {}))

    def write(self, path, agent='researcher'):
        return self.call('Write', {'file_path': str(path)}, agent)

    def bash(self, command, agent='researcher'):
        return self.call('Bash', {'command': command}, agent)

    def ps(self, command, agent='researcher'):
        return self.call('PowerShell', {'command': command}, agent)

    def test_other_agents_and_the_main_session_are_not_limited(self):
        for agent in (None, 'implementer', 'tester', 'scribe', 'legion:implementer', 'myresearcher'):
            self.assertEqual(self.write(self.root / 'src/app.py', agent), 0, agent)

    def test_prefixed_researcher_limited(self):
        self.assertEqual(self.write(self.root / 'src/app.py', 'legion:researcher'), 2)
        self.assertEqual(self.write('docs/research/x/a.md', 'legion:researcher'), 0)

    def test_researcher_shell_write_blocked(self):
        for command in ('echo x > src/a.py', 'echo x>>src/a.py', 'git log 2>&1 > src/a.py', 'echo x | tee -a src/a.py',
                        'cp docs/research/n.md src/a.py', 'mv a b', 'cp -t src docs/research/n.md',
                        'echo "a > b" > ../out.md', 'ls\necho x > src/a.py', 'echo x &> src/a.py',
                        """python -c "open('src/a.py','w').write('x')" """, "python -c \"open(p, 'w')\"",
                        'echo "unclosed > src/a.py'):
            self.assertEqual(self.bash(command), 2, command)
        for command in (r'Set-Content src\a.py x', r'Add-Content -Value x -Path src\a.py', r'"x" | Out-File src\a.py',
                        r'Copy-Item docs\research\n.md -Destination src\a.py', r'Move-Item a src\b.md',
                        r'Get-Date *> src\a.py', r'"x" | Tee-Object -FilePath src\a.py', r'Set-Content -LiteralPath:src\a.py x'):
            self.assertEqual(self.ps(command), 2, command)

    def test_researcher_shell_write_into_research_allowed(self):
        for command in ('echo x > docs/research/n.md', 'git log 2>&1 | tee docs/research/t/n.md',
                        'cp src/a.md docs/research/n.md', 'ls 2>/dev/null > docs/research/n.md'):
            self.assertEqual(self.bash(command), 0, command)
        for command in (r'Set-Content docs\research\n.md x', r'Get-ChildItem 2>$null | Out-File -FilePath docs\research\n.md'):
            self.assertEqual(self.ps(command), 0, command)

    def test_researcher_read_only_shell_allowed(self):
        for command in ('git log', 'ls docs', 'grep -r "a > b" src', 'git log 2>&1 | head',
                        """python -c "print(open('src/a.py').read())" """):
            self.assertEqual(self.bash(command), 0, command)
        for command in ('Get-ChildItem docs', r'Get-Content src\a.py'):
            self.assertEqual(self.ps(command), 0, command)

    def test_other_agents_shell_not_limited(self):
        for agent in (None, 'implementer', 'legion:tester'):
            self.assertEqual(self.bash('echo x > src/a.py', agent), 0, agent)
            self.assertEqual(self.ps(r'Set-Content src\a.py x', agent), 0, agent)

    def test_registered_in_plugin_hooks(self):
        groups = json.loads((ROOT / 'hooks/hooks.json').read_text(encoding='utf-8-sig'))['hooks']['PreToolUse']
        matchers = [g['matcher'].split('|') for g in groups
                    if any('research-write-guard.py' in h['command'] for h in g['hooks'])]
        for tool in ('Write', 'Edit', 'Bash', 'PowerShell'):
            self.assertTrue([m for m in matchers if tool in m], tool)

    def test_researcher_agent_file_has_no_hooks(self):
        # an agent file's own hooks did not run in a live session, so the guard lives in hooks.json
        agent = ROOT / 'agents/researcher.md'
        if not agent.exists():
            self.skipTest('agents/researcher.md not created yet (Task 8)')
        frontmatter = agent.read_text(encoding='utf-8-sig').split('---')[1]
        self.assertNotRegex(frontmatter, r'(?m)^hooks\s*:')

    def test_notes_are_allowed(self):
        self.assertEqual(self.write(self.root / 'docs/research/2026-11-30-x/a.md'), 0)
        self.assertEqual(self.write('docs/research/2026-11-30-x/a.md'), 0)

    def test_everything_else_is_blocked(self):
        for path in (self.root / 'src/app.py', 'docs/research/../../.env', self.root / 'docs/research-old/a.md',
                     self.root.parent / 'other/docs/research/a.md', self.root / 'docs/research',
                     'docs/research/x/run.py'):
            self.assertEqual(self.write(path), 2, path)

    def test_unreadable_input_is_blocked(self):
        for payload in ('not json', {'agent_type': 'researcher', 'tool_input': {}},
                        {'agent_type': 'researcher', 'tool_name': 'Bash', 'tool_input': {}},
                        {'agent_type': 'legion:researcher', 'tool_name': 'NotebookEdit',
                         'tool_input': {'notebook_path': 'docs/research/a.md'}}):
            self.assertEqual(self.run_hook(payload), 2, payload)

    @unittest.skipUnless(os.name == 'nt', 'Windows paths')
    def test_windows_case_and_separators(self):
        self.assertEqual(self.write(str(self.root).upper() + '\\Docs\\Research\\t\\a.MD'), 0)


if __name__ == '__main__':
    unittest.main()
