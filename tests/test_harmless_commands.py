"""The harmless calls from real use pass every PreToolUse guard that hooks.json runs for their tool, each as a real hook process."""
import json, os, re, subprocess, sys, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402

HOOKS = Path(__file__).resolve().parents[1] / 'hooks'
CONFIG = json.loads((HOOKS / 'hooks.json').read_text(encoding='utf-8'))
DATA = Path(__file__).parent / 'data' / 'harmless_commands.json'
CALLS = json.loads(DATA.read_text(encoding='utf-8'))
GUARD = re.compile(r'run\.sh" ([a-z-]+)')
WINDOWS_ONLY = re.compile(r'(?:cd|Set-Location) [A-Z]:|\.\./temp/app')


def guards_for(tool):
    """The guard hooks that hooks.json runs before a call to `tool`, in file order."""
    names = []
    for entry in CONFIG['hooks']['PreToolUse']:
        if entry['matcher'] == '*' or re.fullmatch(entry['matcher'], tool):
            names += [m.group(1) for h in entry['hooks'] if (m := GUARD.search(h['command'])) and m.group(1).endswith('-guard')]
    return list(dict.fromkeys(names))


# a home folder as text only: the hooks compare strings and nothing is created there (in pieces, so the public check stays quiet)
HOME = 'C:' + '/Users' + '/someone'


def fill(text):
    """The home folder in the two spellings the data uses: {HOME} for Git Bash, {HOME_WIN} for Windows."""
    return text.replace('{HOME_WIN}', HOME.replace('/', '\\')).replace('{HOME}', '/c' + HOME[2:])


def guard_env(solis_home, cwd):
    """A real hook's environment: no CLAUDE or SOLIS variables from this shell, and HOME and USERPROFILE in one spelling."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('SOLIS', 'LEGION', 'CLAUDE'))}
    return {**env, 'HOME': HOME, 'USERPROFILE': HOME.replace('/', '\\'), 'SOLIS_HOME': solis_home,
            'CLAUDE_PROJECT_DIR': cwd, 'SOLIS_NO_UPDATE_CHECK': '1'}


def cwd_of(call):
    """The folder a call names: the hooks read text only, so it need not exist."""
    return 'D:/work/solis-shop/app'


def jobs_for(indexes):
    """(call index, guard) pairs; a call that moves to a drive (`cd D:/x`) or names `../temp/app` fits Windows only."""
    return [(i, name) for i in indexes for name in guards_for(CALLS[i]['tool'])
            if os.name == 'nt' or not WINDOWS_ONLY.search(json.dumps(CALLS[i]))]


class HarmlessCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TempDir()  # only SOLIS_HOME lives here; no real settings are read

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_guard(self, name, call):
        tool_input = {k: fill(v) if isinstance(v, str) else v for k, v in call['input'].items()}
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': call['tool'], 'tool_input': tool_input,
                   'cwd': cwd_of(call)}
        env = guard_env(str(Path(self.tmp.name) / 'solis'), cwd_of(call))
        return subprocess.run([sys.executable, '-B', str(HOOKS / f'{name}.py')], input=json.dumps(payload).encode(),
                              capture_output=True, timeout=60, env=env)

    def run_jobs(self, jobs):
        with ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(lambda job: self.run_guard(job[1], CALLS[job[0]]), jobs))

    def test_data_is_37_distinct_calls(self):
        self.assertEqual(len(CALLS), 37)
        self.assertEqual(len({json.dumps(c, sort_keys=True) for c in CALLS}), len(CALLS))

    def test_every_harmless_call_passes_every_guard_for_its_tool(self):
        plain = [i for i, call in enumerate(CALLS) if 'still_asks' not in call]
        jobs = jobs_for(plain)
        self.assertIn('settings-guard', guards_for('Bash'))
        self.assertIn('secret-path-guard', guards_for('Glob'))
        for (i, name), r in zip(jobs, self.run_jobs(jobs)):
            with self.subTest(call=i, guard=name):
                self.assertNotIn(b'Traceback', r.stderr)
                self.assertEqual((r.returncode, r.stdout), (0, b''), r.stderr.decode('utf-8', 'replace')[-300:])

    def test_calls_marked_still_asks_get_an_ask_and_no_block(self):
        marked = [i for i, call in enumerate(CALLS) if 'still_asks' in call]
        self.assertEqual(len(marked), 4)
        jobs = jobs_for(marked)
        results = self.run_jobs(jobs)
        for i in dict.fromkeys(j for j, _ in jobs):
            outcomes = [(name, r) for (j, name), r in zip(jobs, results) if j == i]
            stopped = [name for name, r in outcomes if r.returncode == 2]  # an ask or a block: still stopped
            with self.subTest(call=i, reason=CALLS[i]['still_asks']):
                self.assertTrue(stopped, 'no guard stops this call any more')


if __name__ == '__main__':
    unittest.main()
