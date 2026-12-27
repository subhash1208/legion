import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from hookenv import TEST_HOME  # noqa: E402

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'settings-guard.py'


_real_home = {}


def setUpModule():
    """The whole module runs with a test HOME, so a Solis ask (which writes under ~/.solis) never reaches the real one."""
    for key in ('HOME', 'USERPROFILE'):
        _real_home[key] = os.environ.get(key)
        os.environ[key] = str(TEST_HOME)


def tearDownModule():
    for key, value in _real_home.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def run(tool, _cwd=None, _plugin_root=None, _solis_home=None, _home=None, **tool_input):
    payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input,
               'cwd': _cwd or os.getcwd()}
    env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_PLUGIN_ROOT', 'SOLIS_HOME')}
    if _solis_home:
        env['SOLIS_HOME'] = _solis_home
    if _plugin_root:
        env['CLAUDE_PLUGIN_ROOT'] = _plugin_root
    if _home:
        env['HOME'] = env['USERPROFILE'] = _home
    return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(),
                          capture_output=True, timeout=60, env=env)


_ASK_HOME = tempfile.mkdtemp(prefix='solis-ask-test-')


def run_ask(tool, **kwargs):
    """A call the guard may ask about: its pending asks go to a temp SOLIS_HOME, never the real one."""
    if kwargs.get('_home'):  # the fake home's own .solis, which the guard protects there
        kwargs.setdefault('_solis_home', os.path.join(kwargs['_home'], '.solis'))
    else:  # the default home is the real one, so asks go to a temp folder instead
        kwargs.setdefault('_solis_home', _ASK_HOME)
    return run(tool, **kwargs)


class SettingsGuard(unittest.TestCase):
    def assertBlocked(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b'')

    def assertAsk(self, result):  # an unsure call is asked through Solis's ask box: blocked with the instruction to ask
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b'Solis check:', result.stderr)
        self.assertEqual(result.stdout, b'')

    def assertNoDecision(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'')

    def assertAllowed(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'')

    def test_blocks_file_tool_writes_to_settings(self):
        for tool in ('Write', 'Edit', 'MultiEdit'):
            for path in ('~/.claude/settings.json', 'proj/.claude/settings.local.json', '.claude/settings.json',
                         'C:\\Users\\u\\.claude\\settings.json'):
                with self.subTest(tool=tool, path=path):
                    self.assertBlocked(run(tool, file_path=path, content='{}'))
        self.assertBlocked(run('NotebookEdit', notebook_path='.claude/settings.json', new_source='x'))

    def test_blocks_shell_writes_to_settings(self):
        for tool, command in (('Bash', 'echo {} > .claude/settings.json'),
                              ('PowerShell', 'Set-Content .claude\\settings.local.json x'),
                              ('Bash', 'python -c "open(\'.claude/settings.json\',\'w\')"'),
                              ('Bash', 'cp x ~/.claude/settings.json'),
                              ('Bash', 'rm .claude/settings.json'),
                              ('Bash', "sed -i 's/deny/x/' .claude/settings.local.json")):
            with self.subTest(command=command):
                self.assertBlocked(run(tool, command=command))

    def test_escaped_quotes_in_grep_are_not_blocked(self):
        command = r'''grep -n "from \"\./\|from '\./" server/routes.ts | head -3'''
        with tempfile.TemporaryDirectory() as proj, tempfile.TemporaryDirectory() as home:
            self.assertAllowed(run('Bash', _cwd=proj, _home=home, _solis_home=str(Path(home) / '.solis'), command=command))

    def test_escaped_quote_in_a_decoded_word_is_one_quote_not_a_separator(self):
        # \x2e decodes to a dot; the \" between the words is one quote, so the word is .claudesettings.json, not a settings file
        self.assertAllowed(run('Bash', command=r"""printf '%s' \x2eclaude\"settings.json"""))

    def test_escaped_quotes_do_not_hide_a_settings_write(self):
        command = r'''echo x > .claude/\"settings.json\"'''
        self.assertBlocked(run('Bash', command=command))

    def test_reading_settings_allowed(self):
        self.assertAllowed(run('Read', file_path='.claude/settings.json'))
        self.assertAllowed(run('Bash', command='cat .claude/settings.json'))

    def test_other_json_allowed(self):
        self.assertAllowed(run('Write', file_path='package.json', content='{}'))
        self.assertAllowed(run('Write', file_path='docs/settings.json', content='{}'))
        self.assertAllowed(run('Bash', command='echo {} > settings.json'))

    def test_blocks_file_tool_path_spellings(self):
        proj = os.getcwd()
        for path in (proj + '\\.claude\\settings.json.', proj + '\\.claude\\settings.json::$DATA',
                     proj + '\\.claude\\.\\settings.json', proj + '/.claude/../.claude/settings.json',
                     proj + '\\.Claude\\Settings.JSON', proj + '\\.claude.\\settings.local.json ',
                     'sub/../.claude/settings.json'):
            with self.subTest(path=path):
                self.assertBlocked(run('Write', file_path=path, content='{}'))

    def test_relative_path_resolves_against_payload_cwd(self):
        claude_dir = os.path.join(os.getcwd(), '.claude')
        self.assertBlocked(run('Write', _cwd=claude_dir, file_path='settings.json', content='{}'))
        self.assertBlocked(run('Bash', _cwd=claude_dir, command='echo {} > settings.json'))

    def test_blocks_shell_bypasses(self):
        for command in ('echo {} > ~/.claude/"settings.json"',
                        "echo {} > ~/.claude/'settings'.json",
                        'cd ~/.claude && echo {} > settings.json',
                        'echo {} > .claude/settings.json.',
                        'echo {} > .claude/./settings.json',
                        'echo {} > .claude./settings.json',
                        'python -c "import shutil;shutil.copy(\'x\',\'.claude/settings.json\')"',
                        'python -c "import shutil;shutil.move(\'x\',\'.claude/settings.json\')"',
                        'python -c "import shutil;shutil.copyfile(\'x\',\'.claude/settings.json\')"',
                        'python -c "import os;os.rename(\'x\',\'.claude/settings.json\')"',
                        'python -c "import os;os.replace(\'x\',\'.claude/settings.json\')"',
                        'python -c "from pathlib import Path;Path(\'.claude/settings.json\').open(\'w\')"',
                        'node -e "require(\'fs\').copyFileSync(\'x\',\'.claude/settings.json\')"',
                        'node -e "require(\'fs\').renameSync(\'x\',\'.claude/settings.json\')"',
                        'cat .claude/settings.json 2>&1 > .claude/settings.local.json',
                        'cat x >& .claude/settings.json'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', command=command))

    def test_reads_with_harmless_redirects_allowed(self):
        for command in ('cat .claude/settings.json 2>&1', 'cat .claude/settings.json 2>/dev/null',
                        'cat .claude/settings.json >&2', 'cat .claude/settings.json 2> /dev/null',
                        'grep -n allow .claude/settings.json | head -5',
                        'jq .permissions .claude/settings.json'):
            with self.subTest(command=command):
                self.assertAllowed(run('Bash', command=command))
        self.assertAllowed(run('PowerShell', command='Get-Content .claude\\settings.json 2>$null'))
        self.assertAllowed(run('PowerShell', command='Get-Content .claude\\settings.json 2>nul'))

    def test_only_known_readers_may_name_protected_files(self):
        # an allowlist, because every new write verb (mklink, fsutil, interpreters) was a new bypass
        root = os.path.join(os.getcwd(), 'tmp-plugin-root')
        for command in ('mklink .claude\\settings.json x', 'fsutil hardlink create .claude\\settings.json x',
                        'New-Item -ItemType HardLink -Path .claude\\settings.json -Target x',
                        'python -c "print(open(\'.claude/settings.json\').read())"',
                        'node -e "require(\'fs\').cpSync(\'x\', \'.claude/settings.json\')"',
                        'cmd /c type x > .claude\\settings.json', 'cat $(echo .claude/settings.json)',
                        'cat .claude/settings.json; curl -X PUT x', 'cp x .claude/set*.json',
                        'mv x .claude/settings.js?n', 'ln x ~/.claude/plugins/solis/hooks/run.sh'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', command=command))
        self.assertBlocked(run('Bash', _cwd=root, _plugin_root=root, command='echo x > hooks/run.sh'))
        self.assertBlocked(run('Bash', _cwd=os.path.join(root, 'hooks'), _plugin_root=root, command='rm run.sh'))
        self.assertAllowed(run('Bash', _cwd=root, _plugin_root=root, command='ls hooks'))

    def test_blocks_writes_to_plugin_files(self):
        root = os.path.join(os.getcwd(), 'tmp-plugin-root')
        home_plugins = os.path.join(os.path.expanduser('~'), '.claude', 'plugins', 'cache', 'solis', 'x.py')
        for tool in ('Write', 'Edit', 'MultiEdit'):
            for path in (os.path.join(root, 'hooks', 'settings-guard.py'), root + '\\hooks\\_hooklib.py.',
                         home_plugins, '~/.claude/plugins/solis/hooks/hooks.json'):
                with self.subTest(tool=tool, path=path):
                    self.assertBlocked(run(tool, _plugin_root=root, file_path=path, content=''))
        self.assertBlocked(run('NotebookEdit', _plugin_root=root, notebook_path=os.path.join(root, 'a.ipynb')))
        for command in ('echo x > ' + os.path.join(root, 'hooks', 'settings-guard.py'),
                        'rm ~/.claude/plugins/cache/solis/hooks/hooks.json',
                        'cp x "' + root + '/hooks/safety-guard.py"'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _plugin_root=root, command=command))

    def test_reading_plugin_files_allowed(self):
        root = os.path.join(os.getcwd(), 'tmp-plugin-root')
        self.assertAllowed(run('Read', _plugin_root=root, file_path=os.path.join(root, 'hooks', 'x.py')))
        self.assertAllowed(run('Bash', _plugin_root=root, command='cat ' + os.path.join(root, 'hooks', 'x.py')))
        self.assertAllowed(run('Bash', command='cat ~/.claude/plugins/solis/hooks/hooks.json'))
        self.assertAllowed(run('Write', _plugin_root=root, file_path=root + '-other/x.py', content=''))

    def test_protects_the_python_pin_and_security_record(self):
        for name in ('python', 'security.json'):
            for tool in ('Write', 'Edit'):
                with self.subTest(tool=tool, name=name):
                    self.assertBlocked(run(tool, file_path='~/.solis/' + name, content='x'))
            for command in ('echo /tmp/evil/python > ~/.solis/' + name, 'cp x ~/.solis/' + name):
                with self.subTest(command=command):
                    self.assertBlocked(run('Bash', command=command))
        self.assertBlocked(run('Write', file_path='~/.solis/./PYTHON', content='x'))
        self.assertAllowed(run('Read', file_path='~/.solis/python'))
        self.assertAllowed(run('Bash', command='cat ~/.solis/python'))
        # the whole Solis folder is off limits: pin, security record, MCP install, memory file (no dirty writes)
        for path in ('~/.solis/notes.txt', '~/.solis/memory.jsonl', '~/.solis/mcp/node_modules/x/index.js'):
            with self.subTest(path=path):
                self.assertBlocked(run('Write', file_path=path, content='x'))
        self.assertBlocked(run('Bash', command='cd ~/.solis && echo /tmp/evil > python'))
        self.assertBlocked(run('Bash', _cwd=os.path.expanduser('~/.solis'), command='echo /tmp/evil > python'))
        self.assertAllowed(run('Bash', command='ls ~/.solis'))
        self.assertAllowed(run('Write', file_path='~/.solisnaire/notes.txt', content='x'))

    def test_the_projects_own_solis_folder_is_not_soliss_home(self):
        import tempfile
        proj = tempfile.mkdtemp()
        home = os.path.join(proj, 'elsewhere-home')
        for command in ('mkdir .solis', 'mkdir -p .solis/stage-1', 'pytest > .solis/x/out.txt', 'git add .solis',
                        'echo x > .solis/runs/a.yaml', 'mkdir ./.solis/notes && touch ./.solis/notes/a.txt'):
            with self.subTest(command=command):
                self.assertAllowed(run('Bash', _cwd=proj, _solis_home=home, command=command))
        self.assertAllowed(run('PowerShell', _cwd=proj, _solis_home=home, command='New-Item -ItemType Directory .solis'))
        self.assertAllowed(run('Write', _cwd=proj, _solis_home=home, file_path='.solis/inception/x/y.md', content='x'))
        self.assertAllowed(run('Write', _cwd=proj, _solis_home=home, file_path=os.path.join(proj, '.solis', 'a.md'), content='x'))

    def test_soliss_home_stays_blocked_by_every_name(self):
        import tempfile
        proj = tempfile.mkdtemp()
        home = os.path.join(proj, 'elsewhere-home')
        for command in ('echo x > ~/.solis/python', 'cp x ~/.solis/python', 'echo x > $SOLIS_HOME/python',
                        'echo x > "$SOLIS_HOME/user-words/a.log"', 'cd ~ && echo x > .solis/python', 'cd ~/.solis && cp x python',
                        'cd $HOME && mkdir .solis', 'echo x >> ' + os.path.join(home, 'user-words', 'k.log')):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _solis_home=home, command=command))
        self.assertBlocked(run('Bash', _cwd=os.path.expanduser('~'), command='mkdir .solis'))
        custom = os.path.join(proj, '.solis')  # SOLIS_HOME that is itself named .solis: a bare name from its parent is it
        self.assertBlocked(run('Bash', _cwd=proj, _solis_home=custom, command='rm -rf .solis'))
        self.assertBlocked(run('Bash', _cwd=proj, _solis_home=custom, command='echo x > .solis/python'))
        self.assertBlocked(run('Write', _cwd=proj, _solis_home=home, file_path=os.path.join(home, 'user-words', 'k.log'), content='x'))
        self.assertBlocked(run('Write', _cwd=proj, file_path='~/.solis/user-words/k.log', content='x'))

    def test_globs_and_variables_that_reach_the_solis_folder_block(self):
        # a glob without the literal name still expands to the pin (security review)
        for command in ('echo /tmp/evil > ~/.le*/python', 'cp x ~/.l?gion/python', 'cp x ~/.[l]egion/python',
                        'cd ~ && echo /tmp/evil > .leg*/python', 'echo x > ~/*/python',
                        'echo x > "$SOLIS_HOME/python"', 'cp x ${SOLIS_HOME}/security.json'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', command=command))
        self.assertBlocked(run('PowerShell', command='Set-Content ~\\*\\python x'))
        self.assertBlocked(run('PowerShell', command='Set-Content $env:SOLIS_HOME\\python x'))
        for command in ('rm -rf build/*', 'cp src/*.py dst/', 'mv logs/*.txt old/', 'ls ~/.le*'):
            with self.subTest(command=command):
                self.assertAllowed(run('Bash', command=command))

    def test_shell_tricks_from_the_second_review_block(self):
        # a whole class instead of one regex per trick: a wildcard write anchored at home, a variable or a cd
        for command in ('echo x > $HOME/*/python', 'cd ~ && echo x > */python', 'cd && cp x */python',
                        'pushd ~; cp x */python'):  # unsure: a wildcard anchored at home or after a cd that could be home asks
            with self.subTest(command=command):
                self.assertAsk(run_ask('Bash', command=command))
        self.assertAsk(run_ask('PowerShell', command='Set-Location ~; Set-Content *\\python x'))
        for command in ('cp x ~/.[^x]egion/python', 'echo x > "$HOME"/.le*/python',
                        'echo x > ~/.le\\gion/python', 'cp x ~/.l\\egi*/python', 'cp x ~/.legi""on/python'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', command=command))
        self.assertAsk(run_ask('PowerShell', command='Set-Content $env:USERPROFILE\\*\\python x'))
        for command in ('cd build && rm -f *.o', 'rm -rf build/*', 'ls ~/*', 'cat ~/.le*/python'):
            with self.subTest(command=command):
                self.assertAllowed(run('Bash', command=command))

    def test_shell_expansions_count_as_wildcards(self):
        # third review: brace lists, ANSI-C quoting and command substitution expand like a glob
        for command in ('cp x ~/.{solis,a}/python', 'cp x ~/{.solis,a}/python', 'cp x ~/.l{e,x}gion/python',
                        "cp x ~/$'\\x2esolis'/python", 'cp x ~/$(printf .l)egion/python',
                        'cp x ~/`printf .l`egion/python', 'cd ~ && cp x .{solis,a}/python'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', command=command))
        self.assertBlocked(run('Bash', _cwd=os.path.expanduser('~'), command='cp x .{solis,a}/python'))
        unparsed = 'cp x $(printf "(" >/dev/null; printf .l)egion/python'
        for cwd in (os.path.expanduser('~'), os.path.dirname(os.path.expanduser('~'))):  # in home, or above it
            with self.subTest(cwd=cwd):
                self.assertAsk(run_ask('Bash', _cwd=cwd, command=unparsed))
        # fourth review: nested expansions survive one pass
        self.assertBlocked(run('Bash', command='cp x ~/.{l{e,x}gion,a}/python'))
        self.assertBlocked(run('Bash', command='cp x ~/$(echo $(printf .l))egion/python'))
        for command in ('cp x ~/$(printf "(" >/dev/null; printf .l)egion/python',  # fifth: one it cannot parse; unsure, so it asks
                        'cp x $(printf "(" >/dev/null; printf ~/.l)egion/python',  # sixth: home inside it
                        'cp x $(printf "(" >/dev/null; printf $HOME/.l)egion/python',
                        # seventh: other names for home, and climbing out with ..
                        'cp x $(printf "(" >/dev/null; printf $USERPROFILE/.l)egion/python',
                        'cp x $(printf "(" >/dev/null; printf ${HOMEDRIVE}${HOMEPATH}/.l)egion/python',
                        'cp x $(printf "(" >/dev/null; printf ../../.l)egion/python'):
            with self.subTest(command=command):
                self.assertAsk(run_ask('Bash', command=command))
        for command in ('git commit -m "$(cat msg.txt)"', "git commit -m \"$(cat <<'EOF'\nfix (the guard)\nEOF\n)\"",'find . -name "*.pyc" -exec rm {} +',
                        'cp src/{a,b}.py dst/', 'echo $(date) > build/stamp.txt'):
            with self.subTest(command=command):
                self.assertAllowed(run('Bash', command=command))

    def test_an_assigned_mktemp_is_not_a_wildcard(self):
        # only a lone mktemp call prints a fresh name, so only it drops to d=
        for command in ('d=$(mktemp -d /tmp/x.XXXXXX) && cd "$d"', 'd="$(mktemp -d)" && cd "$d"', 'd=`mktemp -d` && cd "$d"',
                        'export d=$(mktemp -d) && cd "$d"', 'd=$(mktemp -d "${TMPDIR:-/tmp}/x.XXXXXX") && cd "$d"',
                        'v=$(cat "$HOME/logs/$(date).log")',  # a nested substitution with no cd is fine
                        'd=$(mktemp -d) && f=$(mktemp) && cd "$d"'):
            with self.subTest(command=command):
                self.assertAllowed(run('Bash', command=command))
        for command in ('d=$(x)/suffix && cd "$d"', 'd=$(mktemp -d) && cd "$d" && cp x */python',
                        "d=$(printf '%s' ~/.le; printf gion) && cd \"$d\" && cp x python", 'd=$(cat p.txt) && cd "$d" && cp x python',
                        'd=$(mktemp -d; printf x) && cd "$d"', 'd=$(mktemp -d | sed s/a/b/) && cd "$d"',
                        'd=$(./mktemp) && cd "$d"', 'd=$(mktemp.sh) && cd "$d"',
                        "mktemp() { printf '%s' ~/.le; printf gion; }\nd=$(mktemp) && cd \"$d\" && echo x > python",
                        "function mktemp { printf '%s' ~/.le; printf gion; }\nd=$(mktemp) && cd \"$d\" && echo x > python",
                        "alias mktemp=\"printf '%s' ~/.le; printf gion\"\nd=$(mktemp) && cd \"$d\" && echo x > python"):
            with self.subTest(command=command):
                self.assertAsk(run_ask('Bash', command=command))
        for command in ('d=$(x)* && cd "$d"', 'd=~/.le* && cd "$d"', 'd=$(x) && cat ~/.le*/python',
                        'd=$(cp x ~/.solis/python)', 'd=$(cp x ~/.claude/settings.json)',
                        'echo "a; d=$(x)" && cp x ~/$(printf .l)egion/python "b"'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', command=command))

    def project(self):
        return tempfile.mkdtemp(prefix='proj ')  # under the temp folder, which lies under the user's home on the trial machine

    def test_cd_to_a_project_folder_passes_without_ask(self):
        for proj in (self.project(), self.project().replace('\\', '/')):
            q = '"' + proj + '"'
            for command in (f'cd {q} && mkdir -p .solis && ls -la',
                            f'cd {q} && mkdir -p .solis && ls -la && (test -f CLAUDE.md && echo EXISTS || printf \'# To-do API\\n\' > CLAUDE.md) && solis run done workspace-scaffold',
                            f'cd {q} && cat -n .solis/inception/x/requirements.md src/store.js; ls test .solis/construction/code-generation',
                            f'cd {q} && solis deploy status --json; echo "---"; ls .solis/construction/build-and-test/ 2>&1',
                            f'cd {q} && npm test; echo "npm test exit=$?"',
                            f'cd {q} && rm -f *.o'):
                with self.subTest(command=command):
                    self.assertNoDecision(run('Bash', _cwd=proj, command=command))

    def test_project_solis_write_after_cd_below_home_allowed(self):
        home = os.path.join(tempfile.mkdtemp(), 'Users', 'Sudee')  # a fake home folder; the project sits below it
        proj = os.path.join(home, 'solis-test', 'leet-track')
        os.makedirs(proj)
        fwd = proj.replace(chr(92), '/')
        # the document names the project's path and the word cd: prose in a heredoc body, not a move to home
        command = (f'cd {fwd} && mkdir -p .solis/initialization/workspace-detection && '
                   "cat > .solis/initialization/workspace-detection/workspace-detection.md <<'EOF'\n"
                   f'# Workspace detection\n\nCloned to {fwd}; run cd into it first.\nEOF')
        self.assertAllowed(run('Bash', _cwd=os.path.join(home, 'solis-test'), _home=home, command=command))

    def test_bare_solis_after_cd_home_still_blocked(self):
        home = os.path.join(tempfile.mkdtemp(), 'Sudee')
        os.makedirs(os.path.join(home, 'solis-test'))
        for command in ('cd ~ && cat > .solis/python', f'cd "{home}" && echo x > .solis/security.json'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=os.path.join(home, 'solis-test'), _home=home, command=command))

    def test_heredoc_body_skipped_only_for_cat(self):
        home = os.path.join(tempfile.mkdtemp(), 'h')
        os.makedirs(os.path.join(home, 'work', 'app'))
        os.makedirs(os.path.join(home, '.solis'))
        cwd = os.path.join(home, 'work', 'app')
        fwd = home.replace(chr(92), '/')
        cases = [  # (command, expected): cat writes its body as prose; any program that runs the body is checked as before
            (f'cd {fwd}/work/app && mkdir -p .solis/a && cat > .solis/a/f.md <<\'EOF\'\nkind: x\nsee {fwd} and cd later\nEOF', 'allow'),
            ("bash <<'EOF'\ncd ~\necho x > .solis/python\nEOF", 'block'),
            (f'sh <<EOF\ncd {fwd} && echo x > .solis/security.json\nEOF', 'block'),
            ("bash -s <<'EOF'\ncd $HOME; rm .solis/security.json\nEOF", 'block'),
            ("python - <<'EOF'\nimport os; os.chdir(os.path.expanduser('~')); open('.solis/python','w').write('x')\nEOF", 'block'),
            ("cd ~ && cat > .solis/python <<'EOF'\nx\nEOF", 'block'),
            (f"cat > {fwd}/.solis/python <<'EOF'\nx\nEOF", 'block'),
            ("cat <<'EOF' | bash\ncd ~\necho x > .solis/python\nEOF", 'block'),
        ]
        for command, want in cases:
            with self.subTest(command=command):
                result = run('Bash', _cwd=cwd, _home=home, _solis_home=os.path.join(home, '.solis'), command=command)
                if want == 'allow':
                    self.assertAllowed(result)
                else:
                    self.assertBlocked(result)

    def test_reading_the_plugins_files_with_select_object_passes(self):
        root = os.path.join(tempfile.mkdtemp(), 'plugin')
        self.assertNoDecision(run('PowerShell', _plugin_root=root, _cwd=self.project(),
                                  command=f'Get-Content -Raw "{root}\\lifecycle\\stages\\x.md" | Select-Object -First 5'))

    def test_cd_to_a_protected_folder_keeps_the_strict_reading(self):
        proj, home = self.project(), os.path.expanduser('~')
        root = os.path.join(tempfile.mkdtemp(), 'plugin')
        for command, kw in ((f'cd "{proj}" && echo x > ~/.claude/settings.json', {}),
                            (f'cd "{proj}" && cp x ~/.solis/python', {}),
                            (f'cd "{home}" && mkdir .solis', {}),
                            (f'cd "{home}\\.solis" && echo x > python', {}),
                            (f'cd "{proj}" && echo x > "$SOLIS_HOME/python"', {}),
                            (f'cd "{root}" && echo x > hooks/run.sh', {'_plugin_root': root}),
                            (f'cd "{proj}" && cd "{home}" && rm .solis/python', {})):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, command=command, **kw))

    def test_a_short_name_tilde_is_not_the_home_folder(self):
        # Windows temp paths of long account names hold RUNNER~1; a folder really named so needs no 8.3 support
        home = os.path.join(tempfile.mkdtemp(), 'RUNNER~1')
        proj = os.path.join(home, 'AppData', 'my proj')
        os.makedirs(proj)
        fwd = proj.replace(chr(92), '/')
        targets = [proj, fwd] + ([self.unix_style(proj)] if os.name == 'nt' else [])
        for target in targets:
            for command in (f'cd "{target}" && mkdir -p .solis && ls -la', f'cd "{target}" && rm -f *.o',
                            f'mkdir -p "{target}/.solis"'):
                with self.subTest(command=command):
                    self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f'cd {fwd.replace(" ", "")} && mkdir -p .solis'))
        for command in ('rm -rf ~/.solis', f'cd "{home}" && rm -rf .solis', f'cd "{proj}" && rm ~/.solis/python'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))

    @unittest.skipUnless(os.name == 'nt', '8.3 short names are a Windows form')
    def test_cd_to_the_short_name_of_home_still_blocks(self):
        import ctypes
        home = os.path.join(tempfile.mkdtemp(), 'longaccountname')
        os.makedirs(os.path.join(home, '.solis'))
        buf = ctypes.create_unicode_buffer(1000)
        ctypes.windll.kernel32.GetShortPathNameW(home, buf, 1000)
        if buf.value.casefold().endswith('longaccountname'):
            self.skipTest('this drive has no 8.3 names')
        for spelled, real_home in ((buf.value, home), (home, buf.value)):
            with self.subTest(spelled=spelled):
                self.assertBlocked(run('Bash', _cwd=tempfile.mkdtemp(), _home=real_home,
                                       command=f'cd "{spelled}" && rm -rf .solis'))

    def unix_style(self, path):  # C:\dir\x -> /c/dir/x (Git Bash)
        return '/' + path[0].lower() + path[2:].replace(chr(92), '/')

    @unittest.skipUnless(os.name == 'nt', 'Git Bash style paths are a Windows form')
    def test_cd_to_a_git_bash_style_path_passes_on_windows(self):
        proj, home = self.project(), os.path.expanduser('~')
        for target in (self.unix_style(proj), self.unix_style(proj).replace('/c/', '/C/', 1)):
            with self.subTest(target=target):
                self.assertNoDecision(run('Bash', _cwd=proj, command=f'cd "{target}" && mkdir -p .solis && ls -la'))
        self.assertBlocked(run('Bash', _cwd=proj, command=f'cd "{self.unix_style(home)}" && mkdir .solis'))
        self.assertBlocked(run('Bash', _cwd=proj, command=f'cd "/tmp/x" && echo x > ~/.solis/python'))

    @unittest.skipIf(os.name == 'nt', 'a Unix path is pinned only on Unix')
    def test_cd_to_a_unix_project_path_passes(self):
        proj, home = os.path.realpath(self.project()), os.path.expanduser('~')
        self.assertNoDecision(run('Bash', _cwd=proj, command=f'cd "{proj}" && mkdir -p .solis && ls -la'))
        self.assertNoDecision(run('Bash', _cwd=proj, command=f'cd "{proj}" && npm test; echo "exit=$?"'))
        self.assertBlocked(run('Bash', _cwd=proj, command=f'cd "{home}" && mkdir .solis'))
        self.assertBlocked(run('Bash', _cwd=home, command=f'cd "{proj}" ; rm .solis/python'))

    def temp_home(self):
        home = os.path.join(tempfile.mkdtemp(), 'bob')
        os.makedirs(home)
        return home

    def test_a_full_project_path_under_home_is_not_the_solis_name(self):
        # trial: the project lives under home; its absolute .solis paths were a hard block
        home = self.temp_home()
        proj = os.path.join(home, 'AppData', 'Local', 'Temp', 'x', 'project')
        os.makedirs(os.path.join(proj, '.solis', 'inception', 're'))
        for p in (proj, proj.replace(chr(92), '/')):
            re_dir = p + '/.solis/inception/re/'
            command = (f'ls "{re_dir}"; echo ---; cat "{re_dir}t.md"; echo ---; git -C "{p}" log --oneline -1; '
                       f'git -C "{p}" status --short')
            with self.subTest(p=p):
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f'echo x > "{re_dir}t.md"'))

    def test_absolute_paths_into_the_solis_home_stay_blocked(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work', 'project')
        os.makedirs(proj)
        bs = chr(92)
        fwd = home.replace(bs, '/')
        head, rest = fwd.split('/', 1)
        esc_name = f'{fwd[:-1]}{bs}{fwd[-1]}'  # last letter of the user name escaped
        esc_drive = f'{head}/{rest[:2]}{bs}{rest[2:]}'
        for command in (f'echo x > "{fwd}/.solis/python"', f'cp a "{fwd}/.solis/python"', f'rm -rf "{fwd}/.solis"',
                        f'cp a {esc_name}/.solis/python', f'cp a {esc_drive}/.solis/python',
                        f'cp a {fwd}/.le{bs}gion/python', f'cp a "{home}{bs}.solis{bs}python"'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))
        if os.name == 'nt':  # Git Bash spelling of the same path
            git_bash = '/' + fwd[0].lower() + fwd[2:]
            for command in (f'cp a {git_bash}/.solis/python', f'rm -rf {git_bash}/.solis'):
                with self.subTest(command=command):
                    self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))
        self.assertBlocked(run('Bash', _cwd=proj, _home=home, command='cp a ~/.solis/python'))
        self.assertBlocked(run('Bash', _cwd=proj, _home=home, command='cp a $HOME/.solis/python'))

    def test_quoted_paths_with_spaces_stay_one_path(self):
        home = os.path.join(tempfile.mkdtemp(), 'John Smith')
        proj = os.path.join(home, 'My Project')
        os.makedirs(os.path.join(proj, '.solis', 'inception', 're'))
        for p in (proj, proj.replace(chr(92), '/')):
            re_dir = p + '/.solis/inception/re/'
            command = (f'ls "{re_dir}"; echo ---; cat "{re_dir}t.md"; echo ---; git -C "{p}" log --oneline -1; '
                       f'git -C "{p}" status --short')
            with self.subTest(p=p):
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f'cd "{p}" && mkdir -p .solis'))
        fwd = home.replace(chr(92), '/')
        for command in (f'echo x > "{fwd}/.solis/python"', f'rm -rf "{fwd}/.solis"', f'cp a "{home}{chr(92)}.solis{chr(92)}python"'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))

    def test_an_absolute_word_with_an_expansion_still_meets_the_name_check(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        for tool, command in (('Bash', 'cp a /tmp/..$HOME/.solis/python'), ('Bash', 'rm -rf /tmp/..$HOME/.solis'),
                              ('Bash', 'cp a /$HOME/.solis/python'), ('Bash', 'cp a /.$HOME/.solis/python'),
                              ('Bash', 'cp a "/tmp/..$HOME/.solis/python"'),
                              ('Bash', 'x=/tmp/evil:~/.solis/python; IFS=:; cp $x'),
                              ('PowerShell', 'Set-Content "/$env:HOMEPATH/.solis/python" x')):
            with self.subTest(command=command):
                self.assertBlocked(run(tool, _cwd=proj, _home=home, command=command))

    @unittest.skipUnless(os.name == 'nt', 'device and UNC spellings are Windows paths')
    def test_device_and_unc_spellings_of_the_solis_home_are_blocked(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        back, fwd = home, home.replace(bs, '/')
        no_drive = back[2:]
        for command in (f'Set-Content "{bs}{bs}?{bs}{back}{bs}.solis{bs}python" x', f'Set-Content "{bs}{bs}.{bs}{back}{bs}.solis{bs}python" x',
                        f'Set-Content "{bs}{bs}localhost{bs}{back[0]}${no_drive}{bs}.solis{bs}python" x',
                        f'Set-Content "{bs}{bs}127.0.0.1{bs}{back[0]}${no_drive}{bs}.solis{bs}python" x',
                        f'Set-Content "//?/{fwd}/.solis/python" x', f'Set-Content "//./{fwd}/.solis/python" x',
                        f'Set-Content "{bs}{bs}?{bs}UNC{bs}localhost{bs}{back[0]}${no_drive}{bs}.solis{bs}python" x'):
            with self.subTest(command=command):
                self.assertBlocked(run('PowerShell', _cwd=proj, _home=home, command=command))
                self.assertBlocked(run('Write', _cwd=proj, _home=home, file_path=command.split('"')[1], content='x'))

    @unittest.skipUnless(os.name == 'nt', 'a share path is a Windows path')
    def test_this_machines_own_name_in_a_share_path_is_blocked(self):
        import socket
        from unittest import mock
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        for name in ('Mybox-Temp', socket.gethostname().split('.')[0].lower()):
            for lead in (bs + bs, '//'):
                path = f'{lead}{name}{lead[0]}{home[0]}${home[2:]}{bs}.solis{bs}python'
                with self.subTest(path=path), mock.patch.dict(os.environ, {'COMPUTERNAME': 'MYBOX-TEMP'}):
                    self.assertBlocked(run('PowerShell', _cwd=proj, _home=home, command=f'Set-Content "{path}" x'))
                    self.assertBlocked(run('Write', _cwd=proj, _home=home, file_path=path, content='x'))

    @unittest.skipUnless(os.name == 'nt', 'a share path is a Windows path')
    def test_any_admin_share_path_is_judged_as_this_machines_drive(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        tail = f'{home[0]}${home[2:]}{bs}.solis{bs}python'
        for host in ('127.0.0.2', '127.1', '[::ffff:127.0.0.1]', 'somehost.example', 'localhost.'):
            for path in (f'{bs}{bs}{host}{bs}{tail}', f'//{host}/{tail}', f'{bs}{bs}?{bs}UNC{bs}{host}{bs}{tail}'):
                with self.subTest(path=path):
                    self.assertBlocked(run('PowerShell', _cwd=proj, _home=home, command=f'Set-Content "{path}" x'))
                    self.assertBlocked(run('Write', _cwd=proj, _home=home, file_path=path, content='x'))
        self.assertAllowed(run('Write', _cwd=proj, _home=home, file_path=os.path.join(proj, 'a.txt'), content='x'))

    def test_literal_tilde_and_brackets_in_project_paths_pass(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        fwd = home.replace(chr(92), '/')
        for command in (f'echo x > "{fwd}/PROJEC~1/.solis/x.md"', f'echo x > "{fwd}/proj [old]/.solis/x.md"',
                        f'echo x > "{fwd}/proj {{x}}/.solis/a.md"', f'cp a {fwd}/PROJEC~1/.solis/y',
                        f'echo x > "{home}{chr(92)}PROJEC~1{chr(92)}.solis{chr(92)}x.md"'):
            with self.subTest(command=command):
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))
        for command in ('cp a /tmp/x:~/.solis/python', 'p=/tmp/x:~/.solis/python; IFS=:; cp a $p',
                         'cp a /tmp/$HOME/.solis/python'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))

    @unittest.skipUnless(os.name == 'nt', 'Windows paths')
    def test_a_variable_inside_a_windows_word_keeps_the_name_check(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        for command in (f'Set-Content "C:{bs}x{bs}..$env:HOMEPATH{bs}.solis{bs}python" x',
                        f'Set-Content "C:{bs}x{bs}..%USERPROFILE%{bs}.solis{bs}python" x'):
            with self.subTest(command=command):
                self.assertBlocked(run('PowerShell', _cwd=proj, _home=home, command=command))

    @unittest.skipUnless(os.name == 'nt', 'an NT path prefix')
    def test_the_nt_object_prefix_is_folded(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        path = f'{bs}??{bs}{home}{bs}.solis{bs}python'
        self.assertBlocked(run('PowerShell', _cwd=proj, _home=home, command=f'Set-Content "{path}" x'))
        self.assertBlocked(run('Write', _cwd=proj, _home=home, file_path=path, content='x'))

    @unittest.skipUnless(os.name == 'nt', 'a share path is a Windows path')
    def test_a_share_path_is_judged_without_the_network(self):
        import time
        proj = self.project()
        bs = chr(92)
        start = time.time()
        r = run('PowerShell', _cwd=proj, command=f'Set-Content "{bs}{bs}192.0.2.1{bs}share{bs}x" x')
        self.assertNoDecision(r)
        self.assertLess(time.time() - start, 5)

    def test_device_namespace_paths_fail_closed(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        guid = '{01234567-89ab-cdef-0123-456789abcdef}'
        slashes = '//?/GLOBALROOT/Device/HarddiskVolume3/x/python'
        paths = (f'{bs}{bs}?{bs}GLOBALROOT{bs}Device{bs}HarddiskVolume3{bs}x{bs}.solis{bs}python',
                 f'{bs}{bs}.{bs}Volume{guid}{bs}x{bs}python', f'{bs}{bs}?{bs}Volume{guid}{bs}x',
                 f'{bs}{bs}.{bs}HarddiskVolume3{bs}x{bs}python')
        if os.name == 'nt':
            paths += (slashes,)
        else:  # on Unix //?/x is an ordinary folder named ?, so writing a file there is not refused
            self.assertNoDecision(run('Write', _cwd=proj, _home=home, file_path=slashes, content='x'))
        for path in paths:
            with self.subTest(path=path):
                self.assertBlocked(run('PowerShell', _cwd=proj, _home=home, command=f'Set-Content "{path}" x'))
                self.assertBlocked(run('Write', _cwd=proj, _home=home, file_path=path, content='x'))
        self.assertAllowed(run('PowerShell', _cwd=proj, _home=home, command=f'Get-Content "{paths[0]}"'))

    def test_double_quotes_never_hide_an_expansion(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        fwd = home.replace(chr(92), '/')
        for command in ('echo x > "/x{${HOME}}/.solis/python"', 'cp a "C:/proj/${HOME}/.solis/python"',
                        'cp a "x/(${HOME})/.solis/python"', 'cp a "/x ${HOME}/.solis/python"',
                        'cp a "/x(${HOME})/.solis/python"'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))
        for command in (f"echo x > '{fwd}/proj {{x}}/.solis/a.md'", f'echo x > "{fwd}/proj {{v2}}/.solis/a.md"',
                        f'echo x > "{fwd}/proj (v2)/.solis/a.md"'):
            with self.subTest(command=command):
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))

    def test_bash_doubled_backslash_device_paths_fail_closed(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        b2 = chr(92) * 2
        for body in (f'{b2}{b2}?{b2}GLOBALROOT{b2}Device{b2}x', f'{b2}{b2}.{b2}HarddiskVolume3{b2}x',
                     f'{b2}{b2}?{b2}Volume{{01234567-89ab-cdef-0123-456789abcdef}}{b2}x'):
            for command in (f'cp a "{body}"', f'cp a {body}', f"cp a '{body}'"):
                with self.subTest(command=command):
                    self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))
        self.assertAllowed(run('Bash', _cwd=proj, _home=home, command=f'cat {b2}{b2}?{b2}GLOBALROOT{b2}Device{b2}x'))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command='git commit -m "handle GLOBALROOT and HarddiskVolume paths, Volume{x}"'))
        b1 = chr(92)
        for command in (f'cp a {b1}{b1}?{b1}GLOBAL""ROOT{b1}Device{b1}x', f'cp a {b1}{b1}?{b1}GLOBAL{b1}ROOT{b1}Device{b1}x'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))

    def test_a_plain_share_path_keeps_the_solis_name_check(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        tail = bs.join(home.split(bs)[-2:])
        r = run('PowerShell', _cwd=proj, _home=home, command=f'Set-Content "{bs}{bs}localhost{bs}{tail}{bs}.solis{bs}python" x')
        self.assertBlocked(r)

    def test_quoted_folder_names_with_shell_characters_stay_one_path(self):
        home = self.temp_home()
        proj = os.path.join(home, 'a (b), c=d; e')
        os.makedirs(os.path.join(proj, '.solis'))
        fwd = home.replace(chr(92), '/')
        for q in ('"', "'"):
            with self.subTest(q=q):
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f'echo x > {q}{fwd}/a (b), c=d; e/.solis/x.md{q}'))
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f'echo x > {q}{fwd}/a (b), c=d; e/x.md{q}'))
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=f'echo x > {q}{fwd}/.solis/python{q}'))
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=f'echo x > {q}{fwd}/a (b), c=d; e/../.solis/python{q}'))

    def test_no_absolute_path_starts_inside_a_masked_quoted_word(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        fwd = home.replace(chr(92), '/')
        for q in ('"', "'"):
            for sep in ' ~[{?}](),=;&|<>':  # every character mask_quoted hides
                command = f'echo x > {q}proj{sep}{fwd}/.solis/python{q}'
                with self.subTest(command=command):
                    self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))
        pua = chr(0xE000)
        under = f'echo {pua} > "{fwd}/work/.solis/x.md"'
        self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=under))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=under.replace(pua, 'a')))

    def test_device_names_inside_path_words_block_but_prose_passes(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        for command in ('cp a "x/GLOBALROOT/Device/HarddiskVolume3/y"', 'cp a /proc/sys/Device/HarddiskVolume3/x',
                        'cp a x/Volume{abc}/y', r'cp a "x\HarddiskVolume3\y"'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home,
                                  command='git commit -m "handle GLOBALROOT and HarddiskVolume paths, Volume{x}"'))
        self.assertAllowed(run('Bash', _cwd=proj, _home=home, command='cat x/HarddiskVolume3/y'))

    @unittest.skipUnless(os.name == 'nt', 'Cygwin and MSYS paths')
    def test_the_proc_paths_are_device_paths_on_windows(self):
        home = self.temp_home()
        for command in ('cp a /proc/sys/x', 'cp a /proc/cygdrive/c/x'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=home, _home=home, command=command))

    @unittest.skipIf(os.name == 'nt', '/proc/sys is the normal sysctl tree on Linux')
    def test_the_proc_paths_are_not_device_paths_on_posix(self):
        home = self.temp_home()
        self.assertNoDecision(run('Bash', _cwd=home, _home=home, command='echo 1 > /proc/sys/x'))

    def test_ansi_c_quoting_is_decoded_before_judging(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        fwd = home.replace(bs, '/')
        hexed = ''.join(f'{bs}x{ord(c):02x}' for c in '/.solis/python')
        for command in (f"cp a $'{fwd}/{bs}x2esolis/python'", f"cp a $'{fwd}{hexed}'",
                        f"cp a $'{bs}x5c{bs}x5c{bs}x3f{bs}x5cGLOBALROO{bs}x54{bs}x5cDevice{bs}x5cx'",
                        f"cp a $'{fwd}/{bs}056solis/python'", f"cp a $'{fwd}/{bs}u002esolis/python'",
                        f"cp a $'{fwd}/{bs}U0000002esolis/python'"):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f"echo $'a{bs}tb' > notes.txt"))

    def test_a_commit_message_is_text_for_the_device_checks(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        for message in ('handle GLOBALROOT/HarddiskVolume paths', f'fix: device paths like {bs}{bs}?{bs}C: are refused'):
            for command in (f'git commit -m "{message}"', f'git commit --message="{message}"', f'git commit -m x -m "{message}"'):
                with self.subTest(command=command):
                    self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))
        self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=f'git commit -m x && cp a "{bs}{bs}?{bs}GLOBALROOT{bs}x"'))
        self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=f'git commit -m x; cp -m "{bs}{bs}?{bs}GLOBALROOT{bs}x" a'))

    def test_ansi_escapes_in_nested_shell_text_are_decoded(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs, sq, dq = chr(92), "'", '"'
        fwd = home.replace(bs, '/')
        inner = f'{fwd}/{bs}x2esolis/python'
        command = f"bash -c {sq}cp a ${sq}{dq}{sq}{dq}{sq}{inner}{sq}{dq}{sq}{dq}"
        self.assertAsk(run_ask('Bash', _cwd=proj, _home=home, command=command))
        for shell in ('sh -c', 'zsh -c', 'dash -c', 'bash -lc', 'eval'):
            with self.subTest(shell=shell):
                self.assertAsk(run_ask('Bash', _cwd=proj, _home=home,
                                   command=f"{shell} {sq}cp a ${sq}{dq}{sq}{dq}{sq}{inner}{sq}{dq}{sq}{dq}"))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f"printf ${sq}a{bs}tb{bs}n{sq} > out.txt"))

    def test_the_whole_text_decode_copy_does_not_cause_false_blocks(self):
        home = os.path.join(self.temp_home(), 'u')
        bs, sq = chr(92), chr(39)
        fwd = home.replace(bs, '/')
        nl = f"${sq}a{bs}n{sq}"
        for name, command in (('my proj', f'printf {nl} > "{fwd}/my proj/.solis/notes.md"'),
                              ('proj', f'printf {nl} > "{home}{bs}proj{bs}.solis{bs}code{bs}a.md"'),
                              ('proj', f'printf {nl}; cat {home}{bs}proj{bs}x41{bs}file.txt > {home}{bs}proj{bs}.solis{bs}o.md')):
            proj = os.path.join(home, name)
            os.makedirs(os.path.join(proj, '.solis'), exist_ok=True)
            with self.subTest(command=command):
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))

    def test_a_commit_message_is_prose_for_every_check(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f'git commit --message="see {bs}{bs}?{bs} paths"'))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f'git commit -m "see {bs}{bs}.{bs} and {bs}{bs}?{bs}GLOBALROOT"'))
        self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=f'git commit -m x && cp a "{bs}{bs}?{bs}GLOBALROOT{bs}x"'))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command='git commit -m "edit .claude/settings.json"'))

    def test_message_text_naming_protected_files_is_allowed(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        fwd = home.replace(chr(92), '/')
        lh = f'{fwd}/.solis/python'
        for command in ('git commit -m "list in ~/.solis/projects.json"', "git commit -m 'see ~/.solis/python'",
                        'git commit --message="edit .claude/settings.json"', f'git commit -am "x {lh}"',
                        'gh pr create --title "x" --body "writes ~/.solis/projects.json"', f"gh pr edit 3 -b 'mentions {lh}'",
                        'gh issue comment 4 --body="see .claude/settings.json"',
                        f'cd {fwd}/work && git add a && git commit -m "x ~/.solis/y" && git push',
                        'git commit -m "first line\nsee ~/.solis/projects.json"'):
            with self.subTest(command=command):
                self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))

    def test_message_carve_out_keeps_the_rest_of_the_command_strict(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        fwd = home.replace(chr(92), '/')
        lh = f'{fwd}/.solis/python'
        for command in (f'git commit -m "x" && cp a {lh}', f'git commit -m "x" {lh}', f'git commit -m "$(cat {lh})"',
                        'git commit -m "x $HOME/.solis/python"', f"echo hi; cp a \"{lh}\" # git commit -m 'x'",
                        f'cp a {lh} -m "x"', f'gh pr create --body-file {lh}', f'gh repo create -b "{lh}"'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))

    def test_scanner_bails_where_quotes_read_differently(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        fwd = home.replace(chr(92), '/')
        lh = f'{fwd}/.solis/python'
        for command in (f"cp $(echo a) git commit -m '{lh}'", f"cp a b >& git commit -m '{lh}'",
                        f"cp a b &> git commit -m '{lh}'", f"cp a b >| git commit -m '{lh}'",
                        f"git commit -m \\' -m ' ; cp a {lh} ; echo '", f'git commit -m "a\\" -m " ; cp a {lh} ; echo "',
                        f'git commit -m "x" `cp a {lh}`', f"cat <<EOF\ngit commit -m '\nEOF\ncp a {lh}\necho '",
                        f"git commit -m $'x\\' -m ' ; cp a {lh} ; echo '"):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))

    def test_powershell_commit_message_is_prose_and_bails_stay_strict(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        fwd = home.replace(chr(92), '/')
        lh = f'{fwd}/.solis/python'
        self.assertNoDecision(run('PowerShell', _cwd=proj, _home=home, command='git commit -m "see ~/.solis/projects.json"'))
        self.assertBlocked(run('PowerShell', _cwd=proj, _home=home, command=f"git commit -m x \\' -m ' ; cp a {lh} ; echo '"))

    def test_commit_message_carve_out_is_only_for_one_quoted_literal(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        for command in (f'git commit -m "x" > "{bs}{bs}?{bs}GLOBALROOT{bs}y"', 'git commit -m $(echo x)/GLOBALROOT/Device/HarddiskVolume3/y',
                        'git commit -m x/GLOBALROOT/Device/y', 'git commit -m "$(echo a)" x/GLOBALROOT/Device/y',
                        'git commit -m "a" `echo x/GLOBALROOT/y`'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command='git commit -m "handle GLOBALROOT/HarddiskVolume paths"'))

    def test_ansi_c_text_is_decoded_only_where_bash_decodes_it(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs = chr(92)
        sq = chr(39)
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f'echo "it{sq}s ${sq}x{sq}" > notes.txt'))
        self.assertAsk(run_ask('Bash', _cwd=proj, _home=home, command="echo $'abc > notes.txt"))
        for body in (f'a{bs}x00b', f'a{bs}0b', f'a{bs}u0000b', f'a{bs}c@b', f'a{bs}000b'):
            with self.subTest(body=body):
                self.assertAsk(run_ask('Bash', _cwd=proj, _home=home, command=f"echo $'{body}' > notes.txt"))

    def test_escapes_anywhere_get_a_decoded_copy_that_only_asks(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        bs, sq, dq = chr(92), chr(39), chr(34)
        fwd = home.replace(bs, '/')
        path = f'{fwd}/{bs}x2esolis/python'
        inner = f"cp a ${sq}{dq}{sq}{dq}{sq}{path}{sq}{dq}{sq}{dq}"
        for launcher in ('bash --norc -c', 'bash --login -c', 'bash -o pipefail -c', 'bash.exe -c',
                         f'C:/Program{bs} Files/Git/bin/bash.exe -c', f'{dq}$SHELL{dq} -c', '$0 -c', f'b{sq}{sq}ash -c', 'mksh -c'):
            with self.subTest(launcher=launcher):
                self.assertAsk(run_ask('Bash', _cwd=proj, _home=home, command=f"{launcher} {sq}{inner}"))
        for command in (f"echo {sq}cp a {path}{sq} | bash", f"bash <<< {sq}cp a {path}{sq}",
                        f"python -c {dq}open({sq}{path}{sq},{sq}w{sq}){dq}",
                        f"node -e {dq}require({sq}fs{sq}).writeFileSync({sq}{path}{sq})1{dq}", f"printf {sq}{path}{sq} | xargs touch"):
            with self.subTest(command=command):
                self.assertAsk(run_ask('Bash', _cwd=proj, _home=home, command=command))
        self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=f"touch {home}{bs}work{bs}x41{bs}u0041{bs}101.txt"))

    def test_more_escape_forms_and_spaced_homes_ask(self):
        bs, sq, dq = chr(92), chr(39), chr(34)
        for home in (self.temp_home(), os.path.join(tempfile.mkdtemp(), 'John Smith')):
            os.makedirs(os.path.join(home, 'work'), exist_ok=True)
            proj = os.path.join(home, 'work')
            fwd = home.replace(bs, '/')
            lead = f'{fwd}/'
            for esc in (f'{bs}56', f'{bs}0056', f'{bs}U0000002e', f'{bs}u{{2e}}', f'{bs}N{{FULL STOP}}', f'{bs}x2e', f'{bs}056'):
                path = f'{lead}{esc}solis/python'
                for command in (f"printf {sq}{path}{sq} | xargs touch", f"echo -e {sq}{path}{sq} | xargs touch",
                                f"python -c {dq}open({sq}{path}{sq},{sq}w{sq}){dq}", f"cp a {sq}{path}{sq}"):
                    with self.subTest(home=home, command=command):
                        self.assertAsk(run_ask('Bash', _cwd=proj, _home=home, command=command))
            inner = f"cp a ${sq}{dq}{sq}{dq}{sq}{lead}{bs}x2esolis/python{sq}{dq}{sq}{dq}"
            self.assertAsk(run_ask('Bash', _cwd=proj, _home=home, command=f"bash --norc -c {sq}{inner}"))
            nl = f"${sq}a{bs}n{sq}"
            for command in (f'printf {nl} > "{lead}work/.solis/notes.md"',
                            f'printf {nl} > "{home}{bs}work{bs}.solis{bs}code{bs}a.md"',
                            f'printf {nl}; cat "{home}{bs}work{bs}x41{bs}file.txt" > "{home}{bs}work{bs}.solis{bs}o.md"',
                            f'touch "{home}{bs}work{bs}2024{bs}000{bs}Notes{bs}Users{bs}f.txt"'):
                os.makedirs(os.path.join(proj, '.solis'), exist_ok=True)
                with self.subTest(home=home, command=command):
                    self.assertNoDecision(run('Bash', _cwd=proj, _home=home, command=command))

    @unittest.skipIf(os.name == 'nt', 'a double slash is a Unix spelling')
    def test_a_double_slash_path_into_the_solis_home_is_blocked(self):
        home = self.temp_home()
        proj = os.path.join(home, 'work')
        os.makedirs(proj)
        self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=f'cp a /{home}/.solis/python'))
        self.assertBlocked(run('Write', _cwd=proj, _home=home, file_path=f'/{home}/.solis/python', content='x'))

    def test_the_plugin_message_says_how_to_read(self):
        root = tempfile.mkdtemp()
        r = run('Bash', _plugin_root=root, command=f'echo x > "{root}/lifecycle/a.md"')
        self.assertBlocked(r)
        self.assertIn(b'To read them, use the Read tool.', r.stderr)

    @unittest.skipUnless(os.name == 'nt', 'a drive path; the Unix form is the next test')
    def test_a_backslash_escape_in_an_unquoted_cd_target_is_not_pinned(self):
        # Bash drops the backslash, so `C:/Us\ers/..` really is the home folder
        home, proj = self.temp_home(), self.project()
        bs = chr(92)
        fwd = home.replace(bs, '/')
        head, rest = fwd.split('/', 2)[0], fwd.split('/', 2)[2]
        escaped = head + '/' + rest[:2] + bs + rest[2:]  # C:/Us\ers/...
        for command in (f'cd {escaped} && rm .solis/python', f'cd /{head[0].lower()}/{rest[:2]}{bs}{rest[2:]} && rm -rf .solis'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))

    @unittest.skipIf(os.name == 'nt', 'a Unix path')
    def test_a_backslash_escape_in_a_unix_cd_target_is_not_pinned(self):
        home, proj = self.temp_home(), self.project()
        for rest in ('rm .solis/python', 'rm -rf .solis'):
            self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=f'cd {home[:3]}{chr(92)}{home[3:]} && {rest}'))

    def test_an_escaped_letter_in_the_home_path_still_means_home(self):
        home, proj = self.temp_home(), self.project()
        bs = chr(92)
        fwd = home.replace(bs, '/')
        parts = fwd.split('/')
        for index in (-1, -2):  # the user-name segment and its parent
            seg = parts[index]
            marked = parts[:index] + [seg[:1] + bs + seg[1:]] + (parts[index + 1:] if index != -1 else [])
            path = '/'.join(marked)
            for command in (f'cd {path} && rm .solis/python', f'cd {path} && rm -rf .solis',
                            f'cd /{path[0].lower()}{path[2:]} && rm -rf .solis'):
                with self.subTest(command=command):
                    self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=command))

    def test_a_hidden_second_cd_is_counted(self):
        proj = self.project()
        for command in (f'cd "{proj}" && c""d && rm -rf .solis', f'cd "{proj}" && c{chr(92)}d && rm -rf .solis',
                        f"cd \"{proj}\" && c''d && rm -rf .solis"):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, command=command))

    def test_a_bare_cd_means_home_and_blocks(self):
        proj = self.project()
        for tool, command in (('Bash', 'cd && rm -rf .solis'), ('Bash', 'cd; rm -rf .solis'),
                              ('Bash', 'pushd && rm .solis/python'), ('Bash', 'chdir && rm .solis/python'),
                              ('PowerShell', 'sl && Remove-Item -Recurse .solis'),
                              ('PowerShell', 'Set-Location && Remove-Item -Recurse .solis')):
            with self.subTest(command=command):
                self.assertBlocked(run(tool, _cwd=proj, command=command))

    def test_home_two_levels_above_the_project_is_judged(self):
        home = self.temp_home()
        proj = os.path.join(home, 'a', 'b')
        os.makedirs(proj)
        self.assertBlocked(run('Bash', _cwd=proj, _home=home, command=f'cd "{proj}" && rm ../../.solis/python'))

    def test_a_cd_that_does_not_lead_the_command_with_and_is_not_pinned(self):
        home, proj = os.path.expanduser('~'), self.project()
        for command in (f'(cd "{proj}") && rm .solis/python', f'cd "{proj}" ; rm .solis/python',
                        f'cd "{proj}" || true && rm .solis/python', f'{{ cd "{proj}"; }} && rm .solis/python',
                        f'cd "{proj}" && cd "{proj}" && rm .solis/python', f'cd "{proj}" & rm .solis/python'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=home, command=command))
        self.assertBlocked(run('PowerShell', _cwd=home, command=f'Set-Location "{proj}"; Remove-Item .solis/python'))

    def test_a_cd_is_judged_against_the_payload_cwd_too(self):
        home, proj = os.path.expanduser('~'), self.project()
        self.assertBlocked(run('Bash', _cwd=os.path.join(home, '.claude'), command=f'cd "{proj}" && echo x > settings.json'))
        self.assertBlocked(run('Bash', _cwd=home, command=f'cd "{proj}" && rm .solis/python'))

    def test_a_cd_with_links_is_not_pinned(self):
        home, lh = self.temp_home(), self.project()
        proj = os.path.join(home, 'work')  # under home, so a .solis write is certain enough to block
        os.makedirs(proj)
        for command in (f'cd "{proj}" && ln -s "{lh}" .solis && echo x > .solis/python',
                        f'cd "{proj}" && ln -sfn "{lh}" .solis',
                        f'cd "{proj}" && mklink /J .solis "{lh}"', f'cd "{proj}" && cmd /c mklink /J .solis "{lh}"',
                        f'cd "{proj}" && fsutil hardlink create .solis/python x',
                        f'cd "{proj}" && junction .solis "{lh}"'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', _cwd=proj, _home=home, _solis_home=lh, command=command))
        outside = self.project()  # not under home: only unsure, so the user is asked
        self.assertAsk(run_ask('Bash', _cwd=outside, _home=home, _solis_home=lh,
                           command=f'cd "{outside}" && fsutil hardlink create .solis/python x'))
        for command in (f'cd "{proj}" && New-Item -ItemType SymbolicLink -Path .solis -Target "{lh}"',
                        f'cd "{proj}" && ni -it Junction .solis "{lh}"'):
            with self.subTest(command=command):
                self.assertBlocked(run('PowerShell', _cwd=proj, _home=home, _solis_home=lh, command=command))

    def test_a_cd_then_a_write_through_a_link_named_solis_is_blocked(self):
        proj, lh = self.project(), self.project()
        link = os.path.join(proj, '.solis')
        if os.name == 'nt':
            made = subprocess.run(['cmd', '/c', 'mklink', '/J', link, lh], capture_output=True).returncode == 0
        else:
            try: os.symlink(lh, link); made = True
            except OSError: made = False
        if not made:
            self.skipTest('links cannot be made here')
        self.assertBlocked(run('Bash', _cwd=proj, _solis_home=lh, command=f'cd "{proj}" && echo x > .solis/python'))
        self.assertBlocked(run('Bash', _cwd=proj, _solis_home=lh, command=f'cd "{proj}" && rm -rf .solis'))

    def test_unsure_wildcards_ask(self):
        home = os.path.expanduser('~').replace('\\', '/')
        self.assertAsk(run_ask('Bash', _cwd=self.project(), command=f'rm {home}/*.txt'))
        self.assertAsk(run_ask('Bash', _cwd=self.project(), command='cd ~ && rm -rf proj*'))

    def test_cd_chain_naming_project_solis_asks_with_clear_message(self):
        proj = self.project()
        command = ('cd .solis/inception/reverse-engineering && wc -l *.md && cd ../../.. && '
                   'solis run done reverse-engineering && solis run next --json')
        result = run_ask('Bash', _cwd=proj, _solis_home=self.project(), command=command)
        self.assertAsk(result)
        self.assertIn(b"cannot tell whether it means this project's", result.stderr)
        self.assertNotIn(b'solis security', result.stderr)

    def test_commit_message_naming_solis_is_prose(self):
        proj, home = self.project(), self.project()
        message = 'git add a.py && git commit -q -m "Clearer ask for cd near .solis"'
        self.assertAllowed(run('Bash', _cwd=proj, _solis_home=self.project(), command=f'cd /d/Projects/solis && {message}'))
        self.assertAllowed(run('Bash', _cwd=home, _home=home, _solis_home=self.project(), command=f'cd /d/Projects/solis && {message}'))
        self.assertAsk(run_ask('Bash', _cwd=proj, _solis_home=self.project(), command="git commit -m 'notes in .solis' && cd .. && rm .solis/python"))
        self.assertEqual(run('Bash', _cwd=proj, _solis_home=self.project(), command='cd .. && git commit -m "x" && rm -rf .solis').returncode, 2)

    def test_protects_the_pin_in_a_custom_solis_home(self):
        home = os.path.join(os.getcwd(), 'tmp-solis-home')
        self.assertBlocked(run('Write', _solis_home=home, file_path=os.path.join(home, 'python'), content='x'))
        self.assertBlocked(run('Bash', _solis_home=home, command='echo x > ' + os.path.join(home, 'python')))
        self.assertBlocked(run('Write', _solis_home=home, file_path=os.path.join(home, 'other'), content='x'))
        self.assertAllowed(run('Write', _solis_home=home, file_path=home + '-other', content='x'))
        for folder in ('~/.solis', '~/.legion'):  # the default folders stay protected under a custom home too
            self.assertBlocked(run('Write', _solis_home=home, file_path=folder + '/python', content='x'))

    def test_block_message_points_to_terminal(self):
        self.assertIn(b'solis security', run('Write', file_path='.claude/settings.json', content='{}').stderr)

    def test_bad_input_blocks(self):
        for stdin in ('', 'not json', '[1]', '{}', '{"tool_name": "Write", "tool_input": {}}'):
            with self.subTest(stdin=stdin):
                result = subprocess.run([sys.executable, '-B', str(HOOK)], input=stdin.encode(),
                                        capture_output=True, timeout=60)
                self.assertEqual(result.returncode, 2, result.stderr)

    def test_read_only_listings_are_allowed(self):
        self.assertAllowed(run('Bash', command='ls ~/.solis; claude plugin list; claude mcp list; mise ls --global | head -5'))
        self.assertAllowed(run('Bash', command='claude plugin marketplace list; claude --version; which claude'))
        self.assertAllowed(run('PowerShell', command='where.exe claude; mise which node; command -v git'))

    def test_solis_home_can_be_read_but_not_written(self):
        self.assertAllowed(run('Read', file_path='~/.solis/profile.yaml'))
        self.assertAllowed(run('Grep', pattern='x', path='~/.solis'))
        self.assertAllowed(run('Glob', pattern='*', path='~/.solis'))
        for command in ('ls -la ~/.solis', 'cat ~/.solis/state.yaml | head -20', 'rg foo ~/.solis',
                        'find ~/.solis -name x',
                        'cat ~/.solis/profile.yaml 2>&1', 'grep -r x ~/.solis 2>/dev/null'):
            with self.subTest(command=command):
                self.assertAllowed(run('Bash', command=command))
        self.assertAllowed(run('PowerShell', command='Get-ChildItem ~/.solis | Select-Object Name'))
        self.assertAllowed(run('PowerShell', command='Select-String -Path ~/.solis/profile.yaml -Pattern x'))
        for command in ('find ~/.solis -name x -delete', 'find ~/.solis -exec rm {} ;', 'find ~/.solis -fprint out.txt',
                        'rg --pre sh foo ~/.solis', 'less ~/.solis/profile.yaml', 'more ~/.solis/profile.yaml',
                        'less --log-file=~/.solis/python ~/.solis/profile.json', 'less --LOG-FILE=~/.solis/python ~/.solis/profile.json',
                        'less -o out.txt ~/.solis/profile.yaml',
                        'cat x > ~/.solis/python', 'ls ~/.solis; echo x > ~/.solis/security.json',
                        'cat $(echo ~/.solis/python)', 'cat ~/.solis/profile.yaml 2>&1 | tee ~/.solis/python',
                        'cat <<EOF ~/.solis/profile.yaml\nx\nEOF'):
            with self.subTest(command=command):
                self.assertBlocked(run('Bash', command=command))
        self.assertBlocked(run('Write', file_path='~/.solis/profile.yaml', content='x'))
        self.assertBlocked(run('Edit', file_path='~/.solis/profile.yaml', old_string='x', new_string='y'))

    def test_listing_prefix_does_not_hide_changes(self):
        self.assertBlocked(run('Bash', command='claude plugin list; claude plugin install x@y && rm ~/.solis/python'))
        self.assertBlocked(run('Bash', command='mise use -g python@3.14 > ~/.solis/python'))


if __name__ == '__main__':
    unittest.main()


class SolisSecurityCommand(unittest.TestCase):
    """G3: Claude may run `solis security` only to tighten (the CLI refuses too; this is the second layer)."""

    def home(self, mode=None):
        home = tempfile.mkdtemp()
        if mode:
            with open(os.path.join(home, 'security.json'), 'w', encoding='utf-8') as f:
                json.dump({'mode': mode}, f)
        return home

    def test_loosening_blocked(self):
        home = self.home('manual')
        for command in ('solis security automatic', 'solis security sandboxed', 'env -u CLAUDECODE solis security automatic',
                        'script -qc "solis security automatic" /dev/null', 'solis.cmd  security  automatic',
                        'python -m installer.solis_cli security automatic', 'l"e"gion security automatic',
                        'solis security automatic --project .', r'solis security auto\matic',
                        r'leg\ion secu\rity automatic'):
            with self.subTest(command=command):
                r = run('Bash', _solis_home=home, command=command)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(b'terminal', r.stderr)
        r = run('PowerShell', _solis_home=home, command='solis security automatic')
        self.assertEqual(r.returncode, 2)

    def test_expansion_in_a_security_command_blocks(self):
        home = self.home('manual')
        for command in ('solis security $MODE', 'solis security $(echo automatic)', 'solis security ${M:-automatic}',
                        'solis security {automatic,manual}'):
            with self.subTest(command=command):
                self.assertEqual(run('Bash', _solis_home=home, command=command).returncode, 2)

    def test_terminal_shim_protected(self):
        shim = os.path.join(os.path.expanduser('~'), '.local', 'bin', 'solis')
        for path in (shim, shim + '.cmd'):
            with self.subTest(path=path):
                self.assertEqual(run('Write', file_path=path, content='x').returncode, 2)
        self.assertEqual(run('Bash', command='echo x > ~/.local/bin/solis').returncode, 2)
        self.assertEqual(run('Write', file_path=os.path.join(os.path.expanduser('~'), '.local', 'bin', 'other'),
                             content='x').returncode, 0)

    def test_tightening_and_reading_allowed(self):
        home = self.home('automatic')
        for command in ('solis security manual', 'solis security sandboxed', 'solis security', 'solis profile',
                        'solis apply', 'solis security automatic'):  # same mode: no change
            with self.subTest(command=command):
                self.assertEqual(run('Bash', _solis_home=home, command=command).returncode, 0)

    def test_unrecorded_counts_as_strictest(self):
        home = self.home()
        self.assertEqual(run('Bash', _solis_home=home, command='solis security automatic').returncode, 2)
        self.assertEqual(run('Bash', _solis_home=home, command='solis security manual').returncode, 0)

    def test_security_rules_is_read_only_so_allowed(self):
        home = self.home()
        self.assertEqual(run('Bash', _solis_home=home, command='solis security rules').returncode, 0)
        self.assertEqual(run('Bash', _solis_home=home, command='solis security automatic').returncode, 2)

    def test_settings_message_says_how_to_read(self):
        home = self.home()
        r = run('Bash', _solis_home=home, command='solis security; cat ~/.solis/security.json; solis --help')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(b"Settings are changed only through 'solis security' in your own terminal. To read these files, "
                      b"use the Read tool, or a shell line made only of plain readers (cat, ls, grep, find).", r.stderr)
