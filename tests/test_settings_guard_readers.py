"""A5: the harmless reads are silent; writes, wildcard paths and non-literal patterns still are not. Temp home only."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

from hookenv import hook_env

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'settings-guard.py'
SILENT = (
    'git ls-tree -r --name-only origin/main | grep -E "(^|/)legion(\\.cmd)?$"',
    'B=$(command -v claude); ls -laL "$B"; grep -aoE ".{0,260}word.{0,260}" "$B" | tr -cd \'[:print:]\\n\' | sort -u | head -12',
    'cat ~/.claude/projects/p/s.jsonl | tr a b', 'cat ~/.claude/projects/p/s.jsonl | cut -c1-9 | sort -u',
    'sort -rn -k2 ~/.claude/projects/p/s.jsonl', 'rg -o "a.{0,9}b" notes.txt', 'grep -e "x*y" notes.txt',
)
STOPPED = (
    "grep -o '~/.legion/x' f | xargs rm", 'sort -o ~/.legion/security.json x', 'cp x ~/*/python',
    'sort -ro ~/.legion/security.json x', 'sort --output=~/.legion/security.json x', 'sort -T ~/.legion x',
    'sort --compress-program=sh ~/.legion/security.json', 'sort "$O" ~/.legion/security.json',
    'sort /o ~/.legion/security.json x', 'grep x ~/*/python | xargs rm', "grep -e x ~/*/python | xargs rm",
    'grep -f ~/*/python x | xargs rm', "grep 'a*' x > ~/*/python", "tr a b < x > ~/.legion/python",
    'cut -c1 x > ~/.legion/security.json', "cd ~ && grep -e a -- */python | xargs rm",
    "grep '*' x | tee ~/*/python",
)


class Readers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.project = root / 'user' / 'work' / 'proj'
        self.project.mkdir(parents=True)
        self.env = hook_env(HOME=str(root / 'user'), USERPROFILE=str(root / 'user'), LEGION_HOME=str(root / 'user' / '.legion'))

    def guard(self, command):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': command},
                   'cwd': str(self.project)}
        return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(), capture_output=True,
                              timeout=60, env=self.env)

    def test_plain_reads_are_silent(self):
        for command in SILENT:
            with self.subTest(command=command):
                result = self.guard(command)
                self.assertEqual((result.returncode, result.stdout), (0, b''), result.stderr)

    def test_writes_and_wildcard_paths_are_still_stopped(self):
        for command in STOPPED:
            with self.subTest(command=command):
                result = self.guard(command)
                self.assertEqual((result.returncode, result.stdout), (2, b''), result.stderr)


if __name__ == '__main__':
    unittest.main()
