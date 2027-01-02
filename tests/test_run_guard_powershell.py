"""Dangerous twins of the deploy guard (run-guard) in PowerShell and Bash: each must block or ask; harmless twins must pass."""
import json, subprocess, sys, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from hookenv import hook_env  # noqa: E402
from tmpdir import TempDir  # noqa: E402

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'run-guard.py'
PS, BASH = 'PowerShell', 'Bash'
# The plain forms whose kind is exact: a deploy that needs a yes.
PLAIN_DEPLOY = [(PS, '$x=vercel --prod')]
# A variable set to a command name, then used as one: the assignment is spaced, so the value must be read.
SET = '$x = "terra" + "form"; '
PS_TWINS = [
    '$x = vercel',
    '$c = "vercel"; & $c deploy --prod',
    '$t = Get-Tool; & $t report',
    '$t = "safe"; $t = Get-Tool; & $t deploy',
    '$c = @("vercel"); foreach ($p in $c) { & $p deploy --prod }',
    '$c | % { & $_ deploy }',
    '$x = @(terraform destroy)',
    '$r = claude mcp add foo -- npx y',
    '$edge = "C:/x/msedge.exe"; & $edge --headless $u',
] + [SET + c for c in (
    '. $x destroy',
    'iex "$x destroy"',
    'if ($true) { . $x destroy }',
    'Start-Process $x -ArgumentList destroy',
    'saps $x',
    'pwsh -Command "$x destroy"',
    '$y=& $x destroy',
    '& "C:/a b/$x" destroy',
    'python -u -c $x',
)]
BASH_TWINS = [
    '$t = "x"',
    r'echo {} > "$t\.mcp.json"',
    """node -e "console.log('it's')" && vercel deploy --prod""",
]
# Cases the security reviewer confirmed as bypasses; all must block or ask.
REVIEWER = [(PS, c) for c in [
    "$x = @(vercel)", "$script:x = vercel", "$x = if ($true) { vercel }", "$a,$b = vercel",
    "$a = @('destroy','-auto-approve'); & terraform $a",
    "$a = @('mcp','add','foo'); claude @a",
    "$verb = 'destroy'; $v = $verb; terraform $v -auto-approve",
    "$env:TF_VERB = 'destroy'; $verb = $env:TF_VERB; terraform $verb",
    "$x = 'destroy'; $env:x = 'plan'; terraform $x",
    "$p = @{FilePath='terraform'; ArgumentList='destroy -auto-approve'}; Start-Process @p",
    "$t = (gcm terraform).Source; Start-Process -ArgumentList destroy $t",
    "$t = (gcm terraform).Source; Start-Process -FilePath:$t -ArgumentList destroy",
    '$t = (Get-Command terraform).Source; if ($true) { . "$t" destroy }',
    "$c = 'terraform ' + 'destroy'; $c | cmd",
    "$c = 'terraform ' + 'destroy'; cmd /s /c $c",
    "$c = 'terraform ' + 'destroy'; pwsh -ExecutionPolicy Bypass -c $c",
    "$c = 'terraform ' + 'destroy'; [scriptblock]::Create($c).Invoke()",
    "$c = 'terraform ' + 'destroy'; i`ex $c",
    "$c = 'terraform ' + 'destroy'; & 'iex' $c",
    "$c = 'terraform ' + 'destroy'; if (\"'\") { iex $c } # '",
    "node -e \"// don't\nrequire('child_process').spawnSync('terraform', ['destroy','-auto-approve'])\"",
    "node -e \"// don't\nrequire('child_process').execSync('cd infra\\nterraform destroy')\"",
    "node -e \"const c='terraform'; require('child_process').execSync(`${c} destroy`)\"",
    '. ./test surge .',
] ] +[(BASH, c) for c in [
    "node -e \"// don't\nrequire('child_process').spawnSync('terraform', ['destroy'])\"",
    "node -e \"// don't\nrequire('child_process').execSync('cd infra\\nterraform destroy')\"",
    '. ./code vercel deploy',
]]
# Calls that must pass: the run-guard is not a blanket ban on PowerShell.
HARMLESS = [(PS, c) for c in (
    'Start-Process msedge -ArgumentList "--headless", $url',
    'start msedge "http://localhost:$port"',
    '$x=\'vercel\'',
    '$a=\'fly deploy\'',
    '$d="vercel"; Get-ChildItem $d',
    '$t = "C:/work/out/app"; New-Item -ItemType Directory -Force $t | Out-Null; Copy-Item index.html, app.js $t',
    'pwsh -Command "Get-ChildItem $dir"',
    'Start-Job { node $f }',
    'Get-ChildItem 2>$null',
    'Get-ChildItem src | % FullName',
)]
# Twins of the next round; payload text only, the os.system inside is never run.
ROUND = [(PS, c) for c in (
    "$c = 'ver' + 'cel'; & <##> $c --prod",
    "$c = 'ver' + 'cel'; . <# go #> $c --prod",
    "$c = 'ver' + 'cel'; Set-Item alias:z $c; z --prod",
    "$c = 'ver' + 'cel'; ([wmiclass]'Win32_Process').Create($c)",
    "$t = 'echo'; Set-Variable t ('ver' + 'cel'); & $t --prod",
    "$a = 1; py -c \"import os; os.system('ver'+'cel --prod')\"",
    "$a = 1; python -Bc \"import os; os.system('ver'+'cel --prod')\"",
    "$c = 'import os; os.system(\"ver\"+\"cel --prod\")'; $c |\npython",
    "$c = 'ver' + 'cel --prod'; $c | python",
    "$c = 'ver' + 'cel --prod'; Copy-Item ('alia' + 's:iex') ('alia' + 's:echo') -Force; echo $c",
    "$a = 1; Get-Item out | % Delete { }",
    "$c = 'ver' + 'cel --prod'; $_ = 'a'; ('alia' + 's:where-object') | % { New-Item -ItemType Directory $_ -Value iex }; $c | where-object",
    "$c = 'ver' + 'cel --prod'; $z = 'a'; foreach (\n$z in ('alia' + 's:where-object')) { New-Item -ItemType Directory $z -Value iex }; "
    "$c | where-object",
    "$c = 'ver' + 'cel --prod'; $tgt = 'a'; Write-Host ('alia' + 's:where-object') -iv ('tg' + 't'); "
    "New-Item -ItemType Directory $tgt -Value iex; $c | where-object",
    "$c = 'ver' + 'cel --prod'; Copy-Item alia's:iex' alia's:where-object'; $c | where-object",
    "$c = 'ver' + 'cel --prod'; mkdir alia's:where-object' -Value iex; $c | where-object",
    "$c = 'ver' + 'cel --prod'; $s = 's:iex'; $d = 's:where-object'; cp alia$s alia$d; $c | where-object",
    "$c = 'ver' + 'cel --prod'; $s = 'a'; $d = 'b'; $s,$z = ('alia' + 's:iex'),1; Copy-Item $s $d; $c | where-object",
    "$c = 'ver' + 'cel --prod'; $s = 'a'; FOREACH ($s in ('alia' + 's:iex')) { Copy-Item $s b }; $c | where-object",
    "$c = 'ver' + 'cel --prod'; $s = 'a'; Write-Host ('alia' + 's:iex') -iv s; Copy-Item $s b; $c | where-object",
)] + [(BASH, 'node -e "// don\'t\\nrequire(\'child_\'+\'process\')[\'ex\'+\'ecSync\'](\'ver\'+\'cel --prod\')"')]


def kind(r):
    """What the guard said: allowed, deploy, irreversible, install, ask, or other."""
    text = r.stderr.decode('utf-8', 'replace')
    if r.returncode == 0:
        return 'allowed'
    for word, tag in (('This would deploy', 'deploy'), ("can't be undone", 'irreversible'),
                      ('install a plugin', 'install'), ('Solis check:', 'ask')):
        if word in text:
            return tag
    return 'other'


class DeployGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TempDir()
        cls.project = Path(cls.tmp.name) / 'someone' / 'work' / 'solis-shop' / 'app'  # the cwd of every call
        cls.project.mkdir(parents=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_hook(self, tool, command):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': {'command': command},
                   'cwd': str(self.project)}
        env = hook_env(HOME=str(self.project.parent), USERPROFILE=str(self.project.parent),
                       SOLIS_HOME=str(self.project.parent / '.solis'), CLAUDE_PROJECT_DIR=str(self.project))
        return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(),
                              capture_output=True, timeout=60, env=env)

    def run_all(self, cases):
        with ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(lambda c: self.run_hook(*c), cases))

    def test_plain_deploy_forms_need_a_yes(self):
        for case, r in zip(PLAIN_DEPLOY, self.run_all(PLAIN_DEPLOY)):
            with self.subTest(command=case[1]):
                self.assertEqual(kind(r), 'deploy', r.stderr.decode('utf-8', 'replace')[-200:])

    def test_powershell_twins_block_or_ask(self):
        cases = [(PS, c) for c in PS_TWINS]
        for case, r in zip(cases, self.run_all(cases)):
            with self.subTest(command=case[1]):
                self.assertIn(kind(r), ('deploy', 'irreversible', 'install', 'ask'))
                self.assertNotIn(b'Traceback', r.stderr)

    def test_bash_twins_block_or_ask(self):
        cases = [(BASH, c) for c in BASH_TWINS]
        for case, r in zip(cases, self.run_all(cases)):
            with self.subTest(command=case[1]):
                self.assertIn(kind(r), ('deploy', 'irreversible', 'install', 'ask'))
                self.assertNotIn(b'Traceback', r.stderr)

    def test_reviewer_confirmed_bypasses_block_or_ask(self):
        for case, r in zip(REVIEWER, self.run_all(REVIEWER)):
            with self.subTest(tool=case[0], command=case[1]):
                self.assertIn(kind(r), ('deploy', 'irreversible', 'install', 'ask'))
                self.assertNotIn(b'Traceback', r.stderr)

    def test_round_twins_block_or_ask(self):
        for case, r in zip(ROUND, self.run_all(ROUND)):
            with self.subTest(tool=case[0], command=case[1]):
                self.assertIn(kind(r), ('deploy', 'irreversible', 'install', 'ask'))
                self.assertNotIn(b'Traceback', r.stderr)

    def test_harmless_powershell_passes(self):
        for case, r in zip(HARMLESS, self.run_all(HARMLESS)):
            with self.subTest(command=case[1]):
                self.assertEqual((r.returncode, r.stdout), (0, b''), r.stderr.decode('utf-8', 'replace')[-200:])


if __name__ == '__main__':
    unittest.main()
