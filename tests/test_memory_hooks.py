import json, os, socket, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402
from hookenv import hook_env  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from installer import receipt  # noqa: E402
HOOKS = ROOT / 'hooks'
OTHERS = ['validate-memory', 'memory-guard']
PUBLIC_CHECK = ROOT / '.public-check.local'


class Base(unittest.TestCase):
    def setUp(self):
        tmp = TempDir(prefix='_memhooks_')
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_hook(self, hook, stdin, **env):
        if not isinstance(stdin, str):
            stdin = json.dumps(stdin)
        return subprocess.run([sys.executable, '-B', str(HOOKS / f'{hook}.py')], input=stdin.encode(),
                              capture_output=True, timeout=60,
                              env=hook_env(CLAUDE_PROJECT_DIR=str(self.dir), **env))

    def context(self, hook, event, **env):
        result = self.run_hook(hook, {'hook_event_name': event}, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(output['hookEventName'], event)
        return output['additionalContext']


class BadInput(Base):
    BAD = ['', '   ', 'not json', '[1]', '"x"', '{}']

    def test_context_hooks_exit_0(self):
        for hook in OTHERS:
            for stdin in self.BAD:
                with self.subTest(hook=hook, stdin=stdin):
                    result = self.run_hook(hook, stdin, MEMORY_FILE_PATH=str(self.dir / 'none'))
                    self.assertEqual(result.returncode, 0, result.stderr)


class MemoryGuard(Base):
    def legion_home(self, mcp=('memory',)):
        """A LEGION_HOME whose installed.json lists the memory server (as the installer writes it)."""
        home = self.dir / 'legion'
        home.mkdir(exist_ok=True)
        (home / receipt.FILE).write_text(json.dumps({'version': receipt.VERSION, 'mcp': list(mcp)}), encoding='utf-8')
        return str(home)

    def test_memory_guard(self):
        text = self.context('memory-guard', 'SessionStart', LEGION_HOME=self.legion_home())
        self.assertIn('mcp__memory__search_nodes', text)
        self.assertIn('NEVER dump the whole knowledge graph', text)
        self.assertIn('legion-memory-updater', text)

    def test_memory_guard_text_is_a_few_lines(self):
        self.assertLess(len(self.context('memory-guard', 'SessionStart', LEGION_HOME=self.legion_home())), 700)

    def test_memory_guard_silent_without_memory_server(self):
        for env in ({'LEGION_HOME': str(self.dir / 'none')}, {'LEGION_HOME': self.legion_home(mcp=())}):
            with self.subTest(env=env):
                result = self.run_hook('memory-guard', {'hook_event_name': 'SessionStart'}, **env)
                self.assertEqual((result.returncode, result.stdout), (0, b''), result.stderr)

    def test_memory_guard_text_has_no_personal_content(self):
        if not PUBLIC_CHECK.is_file():
            self.skipTest('.public-check.local not present: no personal terms to check against')
        text = self.context('memory-guard', 'SessionStart', LEGION_HOME=self.legion_home()).lower()
        terms = [t.strip().lower() for t in PUBLIC_CHECK.read_text(encoding='utf-8').splitlines() if t.strip()]
        hits = sum(term in text for term in terms)
        self.assertEqual(hits, 0, f'{hits} personal term(s) from .public-check.local found')  # never echo the terms


class ValidateMemory(Base):
    def test_validate_memory(self):
        memory = self.dir / 'memory.jsonl'
        run = lambda: self.run_hook('validate-memory', {'hook_event_name': 'PostToolUse'},
                                    MEMORY_FILE_PATH=str(memory))
        clean = '{"type":"entity","name":"a"}'
        memory.write_text(clean, encoding='utf-8')
        run()
        self.assertEqual(memory.read_text(encoding='utf-8'), clean)
        relation = '{"type":"relation","from":"a","to":"b","relationType":"r"}'
        broken = f'{clean}{relation}\n{relation}\n'
        memory.write_text(broken, encoding='utf-8')
        lock = Path(f'{memory}.lock')
        lock.write_text(json.dumps({'pid': os.getpid(), 'hostname': socket.gethostname()}))
        run()  # lock held by someone else: leave the file alone
        self.assertEqual(memory.read_text(encoding='utf-8'), broken)
        self.assertTrue(lock.exists())
        lock.unlink()
        self.assertEqual(run().returncode, 0)
        self.assertEqual([json.loads(x)['type'] for x in memory.read_text(encoding='utf-8').splitlines()],
                         ['entity', 'relation'])
        self.assertFalse(lock.exists())
        self.assertTrue(list(self.dir.glob('memory.jsonl.corrupt-bak-*')))

    def test_validate_memory_default_file_is_in_legion_home(self):
        home = self.dir / 'legion'
        home.mkdir()
        memory = home / 'memory.jsonl'
        relation = '{"type":"relation","from":"a","to":"b","relationType":"r"}'
        memory.write_text('{"type":"entity","name":"a"}' + relation + '\n' + relation + '\n', encoding='utf-8')
        result = self.run_hook('validate-memory', {'hook_event_name': 'PostToolUse'}, MEMORY_FILE_PATH='', LEGION_HOME=str(home))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([json.loads(x)['type'] for x in memory.read_text(encoding='utf-8').splitlines()], ['entity', 'relation'])
        self.assertTrue(list(home.glob('memory.jsonl.corrupt-bak-*')))


if __name__ == '__main__':
    unittest.main()
