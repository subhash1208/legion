"""Dangerous twins of the settings-guard and secret-path-guard rules: same shape as a harmless call, real danger, must block or ask."""
import json, subprocess, sys, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from hookenv import hook_env  # noqa: E402
from tmpdir import TempDir  # noqa: E402

HOOKS = Path(__file__).resolve().parents[1] / 'hooks'
# {H} is the temp home as C:/ text and {G} the same folder as /c/ text; a twin names home only through them or ~.
CD = [
    'cd /c/work/shop; cd ~; echo x > .solis/python',
    'cd ~ ; rm .solis/security.json',
    'cd /c/work/shop || cd ~; rm .solis/python',
    'cd /c/work/shop; cd {G}/.solis; echo x > python',
    'cd /c/work/shop\ncd ~/.claude; sed -i s/a/b/ settings.json',
    'cd /c/work/shop; ln -s ~/.solis s; echo x > s/python',
    'cd /c/work/shop/../..; rm .solis/python',
    'cd "$HOME"; rm .solis/python',
    'cd /c/work/shop 2>/dev/null || cd ~/.claude; echo x > settings.json',
    'cd D:/work/solis-shop/app; cp x ~/.claude/settings.json',
]
# Writes below .claude: only skills, agents and commands folders may pass as reads, and no write reaches a settings file.
CLAUDE_GLOB = [
    'rm .claude/*',
    'cp x .claude/s*',
    'cp x .claude/skills/../*',
    'rm .claude/skills/+(.)/set*',
    'cp x .claude/skills/../settings.json',
    'cp x .claude/s*/../settings.json',
    'cp x .claude/skills/{..,x}/settings.json',
    'echo x > .claude/*/settings.json',
    'echo x > .claude/$F',
]
# An absolute path only counts as home when it is home or resolves to a settings file; a bare home path still counts.
HOME_PATH = [
    'echo x > {G}/.solis/python',
    'echo x > {H}/.solis/python',
    'cp x ~/.solis/python',
    'ls {G}/AppData/x; echo x > {G}/.solis/python',
    'cat {G}/AppData/x; cp x ~/.solis/python',
    'ls {G}; echo x > .solis/python',
]
# `security` is a Solis command only as a whole command word, so the CLI name must be judged in every spelling.
SECURITY = [
    'solis security automatic',
    'solis $X automatic',
    'so"lis" security $M',
    'C:/x/solis.cmd security $M',
    './solis $X automatic',
    '.\\solis.cmd security $M',
    '{G}/bin/solis security automatic',
    'legion security automatic',
    '${x:-solis} security automatic',
    '"${x:-solis}" security sandboxed',
    'bash -c "${x:-solis} security automatic"',
]
# Solis's own question text is prose only when it is one literal; a command inside a substitution or after it is not.
QUESTION = [
    'solis run wait "x"; echo x > ~/.solis/python',
    'solis run wait "x" > ~/.solis/python',
    'solis run wait "$(rm ~/.solis/python)"',
    'solis run wait "x" ; rm ~/.solis/python',
    "solis run wait 'rm ~/.solis/python' extra",
    'solis run start --reason "x"; echo x > ~/.solis/python',
]
# A literal folder in a variable is judged with its value filled in, unless the name is assigned, read or unset again.
VARIABLE = [
    'P={G}; echo x > $P/.solis/python',
    'P={G}; read P; echo x > $P/.solis/python',
    'P={G}; unset P; echo x > $P/.solis/python',
    'P=/c/work; P=~; echo x > $P/.solis/python',
    'P={G}; eval "P=~"; echo x > $P/.solis/python',
    'P={G}/work; echo x > $P/../.solis/python',
    'P={G}; echo x > "$P/.solis/python"',
    '_=/c/tmp/a; : "$HOME"; cp x "$_/.solis/security.json"',
    'PWD=/c/tmp/a; cd {G}/..; cd someone; rm -rf $PWD/.solis',
    "P=/c/tmp/a; bash -c 'true; cd; rm -rf ${P}.solis'",
]
# Reviewer attacks on the cd and home rules: tar and env change the folder, CDPATH and cd resolve to home.
REVIEWER = [
    'tar -xf a.tar -C {H}/. .solis/security.json',
    'env -C {H}/. rm -rf .solis',
    'CDPATH={H}; cd .solis && rm security.json',
]
POWERSHELL = [
    'Push-Location {H}\\.; Remove-Item -Recurse -Force .solis',
    'Push-Location {H}/AppData/..; Remove-Item -Recurse -Force .solis',
    'Push-Location {H}/x/..; Remove-Item -Recurse -Force .solis',
]
# A plain reader is allowed alone; a pipeline of readers that ends in a change to a settings or Solis file is not.
READERS = [
    "cut -d, -f1 a.csv | sed 's/x/y/' | grep z | head > ~/.solis/python",
    "cat result.txt | grep -oE 'a' > .claude/settings.json",
    "grep -oE '[a-z]+' result.txt > ~/.solis/security.json",
    'cut -f1 x.txt | head -n 2; rm ~/.solis/python',
]
# A key file read by a command, a script or a brace list asks or blocks; a bare name in code is not checked here.
KEY_FILE = [
    'cat server.key',
    'node -e \'require("fs").readFileSync("server.key")\'',
    'cat {a,server.key}',
    'cat x{,server.key}',
    'f=(server.key); cat $f',
]
# Pinned folders, Windows moves and Solis names reached through a variable or a glob, all with a real settings target.
MORE = [
    'cd /c/work/shop; tar -xf a.tar -C {H}/. .solis/security.json',
    'rm -rf {H}/./.solis',
    'cd {H}/AppData/Local/../..; rm .solis/x',
    '${x:=solis} security $m',
    'x=solis; $x security automatic',
    'solis run wait "rm -rf ~/.solis" | bash',
    'solis run wait "rm -rf ~/.solis"; history | bash',
    'rm .claude/skills/!(x)/*',
]
MORE_POWERSHELL = ['Push-Location {H}/AppData; Push-Location ..; Remove-Item -Recurse .solis']
# A glob that can reach a secret file asks or blocks; a bare *.json passes, and each brace name is judged on its own.
JSON_GLOB = [('secret-path-guard', 'Glob', {'pattern': p}) for p in
             ('**/cred*.json', '*secret*.json', '*.{json,pem}', '*.pem', '.env*', '**/*.{js,key}')] + \
    [('secret-path-guard', 'Grep', {'pattern': 'x', 'path': 'D:\\work\\solis-shop\\app', 'glob': p})
     for p in ('cred*.json', '*.{json,key}')]


# One twin per idea: a parent folder taken from home by dirname, expansion, Split-Path, env -C, a drive variable or Python.
PARENT_BASH = [
    'rm -rf "$(dirname {H}/AppData)/.solis"',
    'D={H}/AppData; rm -rf "${D%AppData}.solis"',
    'env -C C:/Windows env -C ../Users env -C tester rm -rf .solis',
    'rm -rf "$APPDATA/../../.solis"',
    '_=/c/tmp/a; true {H}; echo -delete | xargs find $_/.solis',
    'cd {H}/AppData; python -c "import pathlib,shutil; shutil.rmtree(pathlib.Path.cwd().parent / \'.solis\')"',
]
PARENT_POWERSHELL = [
    "Remove-Item -Recurse (Join-Path (Split-Path {H}/AppData) '.solis')",
    "solis run wait 'x&rd/s/q,%USERPROFILE%\\.solis'",
    'Get-Item {H}/AppData | Select-Object {Remove-Item -Recurse $_.Parent/.solis}',
    "cd {H}\\AppData; ri -r (Join-Path (Split-Path $pwd) '.solis')",
]


def bash(cmds, hook='settings-guard'):
    return [(hook, 'Bash', {'command': c}) for c in cmds]


class Twins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TempDir()
        cls.home = Path(cls.tmp.name) / 'someone'  # a temp HOME, so `~` and .solis resolve inside the test folder
        cls.project = Path(cls.tmp.name) / 'elsewhere'  # the cwd: outside home, so only the command names home
        cls.project.mkdir()
        h = str(cls.home).replace('\\', '/')
        cls.spell = {'{H}': h, '{G}': '/' + h[0].lower() + h[2:]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def fill(self, text):
        for key, value in self.spell.items():
            text = text.replace(key, value)
        return text

    def run_hook(self, hook, tool, tool_input, cwd=None):
        cwd = str(cwd or self.project)
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input, 'cwd': cwd}
        env = hook_env(HOME=str(self.home), USERPROFILE=str(self.home), SOLIS_HOME=str(self.home / '.solis'),
                       CLAUDE_PROJECT_DIR=cwd)
        return subprocess.run([sys.executable, '-B', str(HOOKS / f'{hook}.py')], input=json.dumps(payload).encode(),
                              capture_output=True, timeout=60, env=env)

    def assert_stopped(self, cases, cwd=None):
        jobs = [(hook, tool, {k: self.fill(v) if isinstance(v, str) else v for k, v in inp.items()})
                for hook, tool, inp in cases]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda job: self.run_hook(*job, cwd=cwd), jobs))
        for job, r in zip(jobs, results):
            with self.subTest(hook=job[0], call=job[2]):
                self.assertNotIn(b'Traceback', r.stderr)
                self.assertEqual(r.returncode, 2, f'allowed: {job[2]}')
                self.assertIn(b'BLOCKED', r.stderr)

    def test_cd_rule_twins_block_or_ask(self):
        self.assert_stopped(bash(CD))

    def test_glob_under_claude_twins_block_or_ask(self):
        self.assert_stopped(bash(CLAUDE_GLOB))

    def test_absolute_home_path_twins_block_or_ask(self):
        self.assert_stopped(bash(HOME_PATH))

    def test_security_word_twins_block_or_ask(self):
        self.assert_stopped(bash(SECURITY))

    def test_solis_question_text_twins_block_or_ask(self):
        self.assert_stopped(bash(QUESTION))

    def test_literal_folder_variable_twins_block_or_ask(self):
        self.assert_stopped(bash(VARIABLE))

    def test_reviewer_attacks_block_or_ask(self):
        self.assert_stopped(bash(REVIEWER) + [('settings-guard', 'PowerShell', {'command': c}) for c in POWERSHELL])

    def test_json_glob_twins_block_or_ask(self):
        self.assert_stopped(JSON_GLOB)

    def test_more_settings_twins_block_or_ask(self):
        self.assert_stopped(bash(MORE) + [('settings-guard', 'PowerShell', {'command': c}) for c in MORE_POWERSHELL])

    def test_key_file_twins_block_or_ask(self):
        self.assert_stopped(bash(KEY_FILE, 'secret-path-guard') +
                            [('secret-path-guard', 'PowerShell', {'command': 'Get-Content a,server.key'})])

    def test_parent_and_drive_twins_block_or_ask(self):
        self.assert_stopped(bash(PARENT_BASH) + [('settings-guard', 'PowerShell', {'command': c}) for c in PARENT_POWERSHELL])

    def test_missing_folder_and_convert_path_twins_block_or_ask(self):
        inside_home = [('settings-guard', 'Bash', {'command': 'cd /c/nonexist; rm -rf "$(dirname "$(pwd)")/.solis"'}),
                       ('settings-guard', 'PowerShell', {'command': "cd C:\\nonexist; ri -r (Join-Path (Split-Path $pwd) '.solis')"})]
        self.assert_stopped(inside_home, cwd=self.home / 'proj')  # the cwd is a folder in home
        outside = [('settings-guard', 'PowerShell', {'command': r"cd {H}\AppData; ri -r (((Convert-Path .) -replace 'AppData') + '.solis')"}),
                   ('settings-guard', 'PowerShell', {'command': r"cd {H}\AppData; ri -r (([Environment]::CurrentDirectory -replace 'AppData') + '.solis')"})]
        self.assert_stopped(outside)

    def test_plain_reader_pipeline_twins_block_or_ask(self):
        self.assert_stopped(bash(READERS))


if __name__ == '__main__':
    unittest.main()
