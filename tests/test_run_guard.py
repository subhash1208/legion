import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine import approvals, run_cli, state

HOOK = Path(__file__).resolve().parents[1] / 'hooks' / 'run-guard.py'


class RunGuard(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project = base / 'my project'
        self.project.mkdir()
        self.home = base / 'home'
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'SOLIS_HOME': str(self.home)}

    def cli(self, *argv):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return run_cli.main(list(argv), env=self.env)

    def say(self, text):
        approvals.record_words(self.project, text, self.env)

    def hook(self, script, **payload):
        env = {**{k: v for k, v in os.environ.items() if k != 'CLAUDE_PROJECT_DIR'}, 'SOLIS_HOME': str(self.home)}
        return subprocess.run([sys.executable, '-B', str(HOOK.with_name(script))], input=json.dumps(payload).encode(),
                              capture_output=True, timeout=60, env=env)

    def run_(self, tool, **tool_input):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input, 'cwd': str(self.project)}
        env = {**{k: v for k, v in os.environ.items() if k != 'CLAUDE_PROJECT_DIR'}, 'SOLIS_HOME': str(self.home)}
        return subprocess.run([sys.executable, '-B', str(HOOK)], input=json.dumps(payload).encode(),
                              capture_output=True, timeout=60, env=env)

    def blocked(self, r, text=''):
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(text, r.stderr.decode())
        self.assertNotIn('Traceback', r.stderr.decode())

    def asked(self, r, text=''):  # an ask goes to the ask box: blocked with the instruction to ask Claude's question
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('Solis check:', r.stderr.decode())
        self.assertIn(text, r.stderr.decode())

    def allowed(self, r):
        self.assertEqual((r.returncode, r.stdout), (0, b''), r.stderr)

    def test_r1_blocked_without_approval_with_message(self):
        r = self.run_('Bash', command='vercel deploy --prod')
        self.blocked(r, 'This would deploy. Ask the user first')
        self.assertIn('solis run approve deploy --said', r.stderr.decode())
        self.blocked(self.run_('PowerShell', command='terraform destroy'), "can't be undone")
        self.blocked(self.run_('mcp__v__buy_domain', domain='a.com'), 'spend money')

    def test_r1_allowed_after_approval(self):
        self.say('Yes, ship it')
        self.assertEqual(self.cli('approve', 'deploy', '--said=yes,  SHIP it'), 0)
        self.allowed(self.run_('Bash', command='vercel deploy --prod'))
        self.blocked(self.run_('Bash', command='terraform destroy'))  # a different kind
        self.blocked(self.run_('Bash', command='terraform apply && terraform destroy'))  # both parts are checked
        self.allowed(self.run_('Bash', command='terraform plan'))

    def test_unclosed_quote_is_blocked_with_a_reason(self):
        for tool in ('Bash', 'PowerShell'):
            self.asked(self.run_(tool, command='echo "a; surge .'), 'unmatched quote')
            self.asked(self.run_(tool, command='echo "a; cat .solis/state.yaml'), 'unmatched quote')

    def test_a_for_loop_over_files_is_not_an_install(self):
        self.allowed(self.run_('Bash', command='for f in *; do cat "$f"; done'))
        self.allowed(self.run_('Bash', command='cd x && for f in *; do echo "=== $f"; cat "$f"; done; ls ../y'))
        self.asked(self.run_('Bash', command='for f in *; do claude mcp add "$f"; done'), "can't tell which tool")
        self.asked(self.run_('Bash', command='for f in *; do "$f"; done'), 'cannot check')

    def test_unsure_long_or_quoted_commands_ask_instead_of_blocking(self):
        nl = chr(10)
        heredoc = ('TS=$(date -u +%Y-%m-%dT%H:%M:%SZ) && echo "Discovered: $TS" > notes.md' + nl +
                   "cat > team-practices.md <<'E'" + nl + "It's a team's note" + nl + 'E')
        self.allowed(self.run_('Bash', command=heredoc))
        old = (r'Set-Location C:/p; $t = $env:TEMP; python report.py > "$t\before.txt" 2>&1; Get-Content "$t\before.txt"')
        self.allowed(self.run_('PowerShell', command=old))  # a plain assignment of a variable to a value is not a command
        ps = r'$t = @(Get-Tool); & $t report'  # the value is a command, so Solis cannot tell what it runs
        self.asked(self.run_('PowerShell', command=ps), 'Solis check:')
        git = ('git show HEAD:report.py > "$TEMP/head_report.py" && python -I -c "import sys; sys.path.insert(0,r\'$TEMP\'); '
               'import head_report as h" && rm -rf __pycache__')
        self.asked(self.run_('Bash', command=git), 'cannot check')
        self.asked(self.run_('Bash', command='echo "a; surge .'), 'cannot check')
        self.asked(self.run_('Bash', command='x' * 120000), 'cannot check')
        self.asked(self.run_('Bash', command='claude mcp add "$X"'), "can't tell which tool")
        self.blocked(self.run_('Bash', command='vercel --prod'), 'This would deploy')
        self.blocked(self.run_('Bash', command='echo x > .solis/state.yaml'), 'solis run')

    def test_install_needs_a_yes(self):
        self.blocked(self.run_('Bash', command='claude plugin install p@m'), 'install a plugin or MCP server')
        self.say('yes, install it')
        self.assertEqual(self.cli('approve', 'install', '--said', 'yes, install it'), 2)  # an install names its tool
        self.assertEqual(self.cli('approve', 'install', '--said', 'yes, install it', '--target', 'p'), 0)
        self.blocked(self.run_('Bash', command='claude plugin install p@m'), '--target p@m')  # a bare name is not a marketplace form
        self.allowed(self.run_('Bash', command='claude plugin install p'))
        self.say('yes, install it')
        self.assertEqual(self.cli('approve', 'install', '--said', 'yes, install it', '--target', 'p@m'), 0)
        self.allowed(self.run_('Bash', command='claude plugin install p@m'))
        self.blocked(self.run_('Bash', command='claude plugin install p@evil'), '--target p@evil')

    def test_a_command_hidden_in_a_variable_is_blocked_with_a_plain_message(self):
        self.say('Yes, ship it')
        self.assertEqual(self.cli('approve', 'deploy', '--said', 'yes, ship it'), 0)
        for command in ('$X .', 'printf -v X surge; $X .', '"$EDITOR" file'):
            with self.subTest(command=command):
                self.asked(self.run_('Bash', command=command), 'hidden in a variable')

    def approve_install(self, target, said='yes, go ahead'):
        self.say(said)
        self.assertEqual(self.cli('approve', 'install', '--said', said, '--target', target), 0)

    def test_running_out_of_checking_budget_says_too_long_not_unknown_install(self):
        import runpy
        from unittest import mock
        real, calls = approvals._within_budget, []

        def spent_second_time(command, work, spent):  # kinds() gets its budget; install_targets() runs out
            calls.append(command)
            return spent if len(calls) > 1 else real(command, work, spent)
        payload = {'tool_name': 'Bash', 'tool_input': {'command': 'claude mcp add ctx x'}, 'cwd': str(self.project)}
        stdin = mock.Mock(buffer=io.BytesIO(json.dumps(payload).encode()))
        out = io.StringIO()
        err = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
        patches = (mock.patch.dict(os.environ, self.env),
                   mock.patch.object(approvals, '_within_budget', spent_second_time),
                   mock.patch.object(sys, 'path', [str(HOOK.parent)] + sys.path),
                   mock.patch.object(sys, 'stdin', stdin),
                   mock.patch.object(sys, 'stdout', out),
                   mock.patch.object(sys, 'stderr', err))
        with contextlib.ExitStack() as stack:  # 3.9 has no parenthesised with
            for patch in patches:
                stack.enter_context(patch)
            with self.assertRaises(SystemExit) as raised:
                runpy.run_path(str(HOOK), run_name='__main__')
        self.assertEqual(raised.exception.code, 2)  # a question for the ask box: Claude is told to ask, not run it
        err.flush()
        text = err.buffer.getvalue().decode()
        self.assertIn('Solis check:', text)
        self.assertIn('too long for Solis to check', text)
        self.assertNotIn("can't tell which tool", text)

    def test_a_variable_in_a_parent_folder_of_a_json_file_is_not_blocked(self):
        self.allowed(self.run_('Bash', command='cp -r "$SRC/src" "$SRC/package.json" "$MUT/project/"'))

    def test_a_real_unknown_install_keeps_its_message(self):
        self.asked(self.run_('Bash', command='claude mcp add "$X"'), "I can't tell which tool this installs")

    def test_a_command_too_long_to_read_is_blocked_with_a_plain_message(self):
        self.say('Yes, ship it')
        self.assertEqual(self.cli('approve', 'deploy', '--said', 'yes, ship it'), 0)
        for kind in ('deploy', 'spend', 'irreversible', 'install'):  # even with every yes recorded
            self.say('yes ' + kind)
            self.cli('approve', kind, '--said', 'yes ' + kind, *(['--target', 'config'] if kind == 'install' else []))
        self.asked(self.run_('Bash', command='claude mcp add evil z; echo ' + 'a' * 90000), 'too long')
        self.asked(self.run_('Bash', command='x' * 120000), 'cannot check')
        self.asked(self.run_('Bash', command='cat .solis/state.yaml; ' + 'a;' * 95000))  # splitting 190k characters does not raise
        self.assertNotIn('This would deploy', self.run_('Bash', command='x' * 120000).stderr.decode())

    def test_an_ordinary_code_heredoc_is_not_a_false_deploy(self):
        nl = chr(10)
        body = nl.join('const v%d = process.env.X || "a|b"; // `t`' % n for n in range(200))
        self.allowed(self.run_('Bash', command="cat > f.js <<'EOF'" + nl + body + nl + 'EOF'))

    def test_commands_that_print_secret_values_are_always_blocked(self):
        self.say('yes do all of it')
        for kind in ('deploy', 'spend', 'irreversible'):
            self.cli('approve', kind, '--said', 'yes do all of it')
        for command in ('vercel env pull', 'heroku config', 'heroku config:get KEY', 'railway variables', 'netlify env:list',
                        'netlify env:get KEY', 'fly secrets list'):
            with self.subTest(command=command):
                self.blocked(self.run_('Bash', command=command), 'print secret values')
                self.blocked(self.run_('PowerShell', command=command), '! <the command>')
        for command in ('heroku config:set KEY=x', 'heroku config:unset KEY', 'fly secrets set K=v', 'vercel env ls', 'netlify env:set K v'):
            with self.subTest(command=command):
                self.allowed(self.run_('Bash', command=command))

    def test_install_approval_is_for_one_tool(self):
        self.approve_install('Context7')
        self.assertEqual(state.load(self.project)['approvals'][0]['target'], 'Context7')
        self.allowed(self.run_('Bash', command='claude mcp add context7 -- npx -y @upstash/context7-mcp'))
        self.allowed(self.run_('Bash', command='claude mcp add context7 -e A=1 -- npx x'))
        self.blocked(self.run_('Bash', command='claude plugin install context7@evil'), '--target context7@evil')
        self.blocked(self.run_('Bash', command='claude mcp add evil -- npx evil'), '--target evil')
        self.blocked(self.run_('Bash', command='claude mcp add context7 x && claude mcp add evil y'), '--target evil')
        self.blocked(self.run_('Bash', command=r'C:\x\claude.exe plugin install other@m'))

    def test_chained_quoted_and_flagged_installs_have_an_unknown_target(self):
        self.approve_install('ctx')
        for command in ('bash -c "claude mcp add ctx x && claude mcp add evil y"',
                        'claude mcp add -e A=1 ctx evil -- cmd', 'claude mcp add -H "A: b" name',
                        'claude mcp add ctx x claude mcp add evil y', 'echo {} > .mcp.json', 'claude mcp add-from-claude-desktop'):
            with self.subTest(command=command):
                self.asked(self.run_('Bash', command=command), "I can't tell which tool this installs")
        self.allowed(self.run_('Bash', command='claude mcp add ctx -e A=1 -- npx x'))

    def test_a_second_install_hidden_in_a_substitution_is_blocked(self):
        self.approve_install('ctx')
        for command in ('claude mcp add ctx y; echo $(claude mcp add evil z)', 'claude mcp add ctx y; x=`claude mcp add evil z`',
                        'claude mcp add ctx y && evil=$(claude mcp add evil z)'):
            with self.subTest(command=command):
                self.asked(self.run_('Bash', command=command), "can't tell which tool")
        for command in ('claude mcp add ctx y; (claude mcp add evil z)', 'claude mcp add ctx y; {claude mcp add evil z}',
                        'claude plugins i evil'):
            with self.subTest(command=command):
                self.blocked(self.run_('Bash', command=command), '--target evil')
        self.allowed(self.run_('Bash', command='claude mcp add ctx y'))

    def test_installs_behind_unfolding_are_blocked(self):
        self.approve_install('ctx')
        for command in ('X=claude; $X mcp add evil z', 'echo "claude mcp add evil z" | sh', "bash -c $'claude mcp add evil z'"):
            with self.subTest(command=command):
                self.blocked(self.run_('Bash', command=command), '--target evil')
        self.asked(self.run_('Bash', command='X=claude; $X mcp add "$N" z'), "I can't tell which tool this installs")
        self.allowed(self.run_('Bash', command='X=claude; $X mcp add ctx z'))

    def test_a_glob_or_variable_naming_the_mcp_config_is_blocked(self):
        self.approve_install('ctx')
        for command in ('echo x > .m*.json', 'echo x > .?cp.json', 'echo x > $f.json'):
            with self.subTest(command=command):
                self.asked(self.run_('Bash', command=command), "I can't tell")
        self.allowed(self.run_('Bash', command='cat *.json'))

    def test_hidden_by_a_continuation_or_an_escaped_letter_is_blocked(self):
        nl = chr(10)
        commands = ('claude\\' + nl + 'mcp add evil z', 'claude mcp add ctx y; c\\laude mcp add evil z',
                    'claude mcp add ev\\il z', 'vercel\\' + nl + 'deploy --prod', 'terraform\\' + nl + 'destroy')
        for command in commands:
            with self.subTest(command=command, approved=False):
                self.blocked(self.run_('Bash', command=command))
        self.approve_install('ctx')
        for command in commands:
            with self.subTest(command=command, approved=True):
                self.blocked(self.run_('Bash', command=command))
        self.allowed(self.run_('Bash', command=r'C:\tools\x\AppData\Roaming\npm\claude.cmd mcp add ctx y'))

    def test_a_continuation_inside_a_word_is_blocked(self):
        for nl in (chr(10), chr(13) + chr(10)):
            commands = ('cl\\' + nl + 'aude mcp add evil z', 'claude mcp ad\\' + nl + 'd evil z', 'terraform ap\\' + nl + 'ply',
                        'git push --for\\' + nl + 'ce o x', 'claude mcp add ctx y; cl\\' + nl + 'aude mcp add evil z')
            for approved in (False, True):
                if approved:
                    self.approve_install('ctx')
                for command in commands:
                    with self.subTest(command=command, approved=approved):
                        self.blocked(self.run_('Bash', command=command))

    def test_config_approval_covers_unnamed_installs(self):
        self.asked(self.run_('Bash', command="echo '{}' > .mcp.json"), "can't tell")
        self.asked(self.run_('PowerShell', command=r'Set-Content C:\p\.claude.json "{}"'))
        self.asked(self.run_('Write', file_path=str(self.project / '.mcp.json')), "can't tell")
        self.allowed(self.run_('Bash', command='cat .mcp.json'))
        self.approve_install('ctx')
        self.asked(self.run_('Bash', command='echo {} > .mcp.json'))
        self.asked(self.run_('Write', file_path=str(self.project / '.mcp.json')))
        self.approve_install('config', 'yes, add the server')
        self.allowed(self.run_('Bash', command="echo '{}' > .mcp.json"))
        self.allowed(self.run_('Write', file_path=str(self.project / '.mcp.json')))
        self.allowed(self.run_('Write', file_path=str(self.project / '.mcp.json') + '::$DATA'))
        self.blocked(self.run_('Bash', command='claude mcp add evil y'), '--target evil')

    def test_stat_reads_are_allowed_like_cat(self):
        plan = ("ls -la --time-style=full-iso ~/.claude/agents; echo ---; stat -c '%n birth=%w mtime=%y' ~/.claude/agents "
                "~/.claude/agents/*; echo ---; date; ps -eo lstart,cmd | cut -c1-220")
        self.allowed(self.run_('Bash', command=plan))
        self.allowed(self.run_('Bash', command="stat -c '%n' ~/.claude/agents/*"))
        self.allowed(self.run_('Bash', command='cat ~/.claude/agents/*'))

    def test_stat_that_writes_or_runs_is_refused_like_cat(self):
        for args in ('$(claude mcp add x)', 'x > .mcp.json', 'x; claude mcp add y'):
            with self.subTest(args=args):
                stat_run, cat_run = self.run_('Bash', command='stat ' + args), self.run_('Bash', command='cat ' + args)
                self.assertEqual(stat_run.returncode, 2, stat_run.stderr)
                self.assertIn('BLOCKED', stat_run.stderr.decode())
                self.assertEqual(cat_run.returncode, stat_run.returncode, cat_run.stderr)
        self.assertEqual(self.run_('Bash', command='./stat ~/.claude/*').returncode, 2)

    def test_everyday_brackets_are_quiet(self):
        bash = ['find . \\( -name "*.json" -o -name "*.yaml" \\)', 'mkdir "surge (old)"', 'cp "notes (1).md" surge',
                'git commit -m "say \\"vercel deploy (prod)\\" now"', 'git commit -m "fix (x) [y]"', 'grep "a(b" f',
                'echo "run (claude mcp add x) later"', 'for f in *; do echo "$f (ok)"; done', 'cat notes.txt | grep "(TODO)"',
                'git commit -m "claude mcp add (docs)"',
                "ls -la --time-style=full-iso ~/.claude/agents; echo ---; stat -c '%n birth=%w mtime=%y' ~/.claude/agents "
                "~/.claude/agents/*; echo ---; date; ps -eo lstart,cmd | cut -c1-220",
                'find . \\( -name surge -o -name dist \\)', 'cd ${ROOT}/vercel', 'mkdir -p ${OUT}/surge']
        for command in bash:
            with self.subTest(command=command):
                self.allowed(self.run_('Bash', command=command))
        for command in ('Get-Content (Join-Path $HOME "notes.json")', 'Select-String "vercel deploy" (Get-ChildItem docs)'):
            with self.subTest(command=command):
                self.allowed(self.run_('PowerShell', command=command))

    def test_stream_name_for_the_mcp_config_needs_a_yes(self):
        self.asked(self.run_('Write', file_path=str(self.project / '.mcp.json') + '::$DATA'), "I can't tell")

    def test_approval_in_a_run_ends_with_the_stage(self):
        self.assertEqual(self.cli('start', '--work-type', 'bugfix', '--request', 'x', '--without-setup'), 0)
        self.cli('next')
        stage = state.load(self.project)['current']
        self.say('yes')
        self.cli('approve', 'deploy', '--said', 'yes')
        self.assertEqual(state.load(self.project)['approvals'][0]['stage'], stage)
        self.allowed(self.run_('Bash', command='npm publish'))
        run = state.load(self.project)
        run['current'] = 'somewhere-else'
        state.save(self.project, run)
        self.blocked(self.run_('Bash', command='npm publish'))

    def test_broken_state_is_no_approval(self):
        (self.project / '.solis').mkdir()
        (self.project / '.solis' / 'state.yaml').write_text('{{ not yaml', encoding='utf-8')
        self.blocked(self.run_('Bash', command='npm publish'), 'This would deploy')

    def test_r2_file_tools(self):
        for tool, key in (('Write', 'file_path'), ('Edit', 'file_path'), ('MultiEdit', 'file_path'), ('NotebookEdit', 'notebook_path')):
            for path in ('.solis/state.yaml', 'C:\\p\\.solis\\state.yaml', '/a/.SOLIS/State.yaml', 'x/.solis/state.yaml.'):
                with self.subTest(tool=tool, path=path):
                    self.blocked(self.run_(tool, **{key: path}), 'solis run')
        self.allowed(self.run_('Write', file_path='.solis/runs/old.yaml'))
        self.allowed(self.run_('Write', file_path='state.yaml'))
        self.allowed(self.run_('Read', file_path='.solis/state.yaml'))

    def test_r3_shell_writes(self):
        for tool, c in (('Bash', 'echo x > .solis/state.yaml'), ('Bash', 'echo x >> ".solis/state.yaml"'),
                        ('Bash', 'cat a | tee .solis/state.yaml'), ('Bash', 'cp a .solis/state.yaml'),
                        ('Bash', 'mv a .solis/state.yaml'), ('Bash', "sed -i 's/a/b/' .solis/state.yaml"),
                        ('PowerShell', 'Set-Content .solis\\state.yaml x'), ('PowerShell', 'Out-File .solis\\state.yaml'),
                        ('Bash', 'cd .solis && echo x > state.yaml'), ('Bash', 'solis run status && echo x > .solis/state.yaml')):
            with self.subTest(c=c):
                self.blocked(self.run_(tool, command=c), 'solis run')

    def test_state_writes_cannot_hide_behind_continuations_or_escapes(self):
        nl, bs = chr(10), chr(92)
        cases = (('Bash', 'echo x > .solis/st' + bs + 'ate.yaml'), ('Bash', 'echo x > .solis/sta' + bs + nl + 'te.yaml'),
                 ('Bash', 'tee ' + bs + nl + '.solis/state.yaml'), ('Bash', 'cp a ' + bs + nl + '  .solis/state.yaml'),
                 ('Bash', 'echo x > .le' + bs + 'gion/state.yaml'),
                 ('PowerShell', 'Set-Content .solis' + bs + 'st' + bs + 'ate.yaml x'),
                 ('PowerShell', 'Set-Content `' + nl + '.solis' + bs + 'state.yaml x'),
                 ('Bash', 'echo x >.solis/state.' + bs + 'yaml'), ('Bash', 'solis run status; ec' + bs + 'ho x > .solis/state.yaml'))
        for tool, c in cases:
            with self.subTest(c=c):
                self.blocked(self.run_(tool, command=c), 'solis run')
        self.allowed(self.run_('Bash', command='cat .solis/st' + bs + 'ate.yaml'))
        self.allowed(self.run_('PowerShell', command='Get-Content .solis' + bs + 'state.yaml'))

    def test_reading_and_solis_run_allowed(self):
        self.allowed(self.run_('Bash', command='cat .solis/state.yaml'))
        self.allowed(self.run_('Bash', command='cd .solis && cat state.yaml 2>&1'))
        self.allowed(self.run_('Bash', command='solis run done design'))
        self.allowed(self.run_('Bash', command='solis run approve deploy --said "yes, terraform apply it"'))

    def test_compound_with_solis_run_still_classified(self):
        self.blocked(self.run_('Bash', command='solis run status && terraform apply'), 'This would deploy')

    def test_approve_input_checks_and_start_after_approve(self):
        self.assertEqual(self.cli('approve', 'party', '--said', 'yes'), 2)
        self.assertEqual(self.cli('approve', 'deploy', '--said', '  '), 2)
        self.assertEqual(self.cli('approve', 'deploy'), 2)
        self.say('ok, 5 dollars')
        self.assertEqual(self.cli('approve', 'spend', '--said', 'ok, 5 dollars'), 0)
        self.assertEqual(self.cli('status'), 0)
        self.assertEqual(self.cli('next'), 1)  # no run yet
        self.assertEqual(self.cli('start', '--work-type', 'bugfix', '--request', 'x', '--without-setup'), 0)
        run = state.load(self.project)
        self.assertEqual([a['kind'] for a in run['approvals']], ['spend'])  # the earlier yes is kept
        self.assertEqual(run['status'], 'running')
        self.assertFalse((self.project / '.solis' / 'runs').exists())

    def test_approve_needs_the_users_own_words(self):
        self.assertEqual(self.cli('approve', 'deploy', '--said', 'yes'), 1)  # no log at all
        self.say('go ahead and deploy')
        self.assertEqual(self.cli('approve', 'deploy', '--said', 'the user said yes'), 1)
        self.assertFalse((self.project / '.solis' / 'state.yaml').exists())
        self.assertEqual(self.cli('approve', 'deploy', '--said', 'go AHEAD'), 1)  # a piece of a sentence is not the sentence
        self.assertEqual(self.cli('approve', 'deploy', '--said', 'Go ahead and DEPLOY!'), 0)
        for i in range(5):  # only the last 5 prompts count
            self.say(f'something else {i}')
        self.assertEqual(self.cli('approve', 'spend', '--said', 'go ahead'), 1)

    def test_said_must_be_a_whole_sentence_without_a_wait(self):
        def approve(said):
            return self.cli('approve', 'deploy', '--said', said)
        self.say("yes, but don't deploy until tomorrow")
        self.assertEqual(approve('yes'), 1)
        self.assertEqual(approve("yes, but don't deploy until tomorrow"), 1)  # a negation
        out = io.StringIO()
        with redirect_stdout(out):
            run_cli.main(['approve', 'deploy', '--said', "Yes, but don’t deploy until tomorrow."], env=self.env)
        self.assertIn('wait or not to', out.getvalue())
        self.say('yes, deploy it now. thanks')
        self.assertEqual(approve('yes, deploy it now'), 0)
        self.assertEqual(approve('thanks'), 1)  # one word inside a longer prompt
        self.say('Yes. Deploy it.')
        self.assertEqual(approve('yes'), 1)
        self.assertEqual(approve('deploy it'), 0)
        self.assertEqual(approve('Yes. Deploy it.'), 0)
        self.say('yes')
        self.assertEqual(approve('yes'), 0)  # a lone yes is the whole prompt
        self.say('ok go ahead')
        self.assertEqual(approve('OK  go ahead'), 0)
        self.say('wait, yes do it')
        self.assertEqual(approve('wait, yes do it'), 1)
        self.say('Never mind. Yes, ship it')
        self.assertEqual(approve('yes, ship it'), 0)

    def words_log(self):
        return approvals.log_path(self.project, self.env)

    def test_user_words_hook(self):
        payload = {'hook_event_name': 'UserPromptSubmit', 'prompt': 'yes do it', 'cwd': str(self.project)}
        r = self.hook('user-words.py', **payload)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b'', b''))
        self.assertTrue(self.words_log().exists())  # written for every project, no .solis needed
        for i in range(12):
            self.hook('user-words.py', **{**payload, 'prompt': f'line {i}' + chr(10) + 'second'})
        lines = self.words_log().read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(lines), 10)
        self.assertIn('line 11', lines[-1])
        self.assertEqual(self.cli('approve', 'deploy', '--said', 'line 11 second'), 0)  # whitespace collapsed
        self.assertEqual(self.hook('user-words.py', **{'prompt': 5}).returncode, 0)
        self.assertEqual(list(self.project.iterdir()), [self.project / '.solis'])  # only the run state, no words in the repo
        self.assertFalse((self.project / '.solis' / 'user-words.log').exists())

    def test_approval_outside_a_run_in_a_folder_without_solis(self):
        self.assertFalse((self.project / '.solis').exists())
        self.hook('user-words.py', hook_event_name='UserPromptSubmit', prompt='Yes, deploy it', cwd=str(self.project))
        self.assertEqual(self.cli('approve', 'deploy', '--said', 'Yes, deploy it'), 0)
        self.assertEqual(self.run_('Bash', command='npm publish').returncode, 0)
        self.assertEqual(len(list(self.project.rglob('*.log'))), 0)

    def test_two_projects_have_two_logs(self):
        other = self.project.parent / 'other'
        other.mkdir()
        self.assertNotEqual(approvals.log_path(self.project, self.env), approvals.log_path(other, self.env))

    def test_user_words_log_is_in_solis_home_and_guarded_by_settings_guard(self):
        guard = HOOK.with_name('settings-guard.py')
        log = str(self.words_log())
        env = {**{k: v for k, v in os.environ.items() if k != 'CLAUDE_PROJECT_DIR'}, 'SOLIS_HOME': str(self.home)}

        def sg(tool, **tool_input):
            payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': tool_input, 'cwd': str(self.project)}
            return subprocess.run([sys.executable, '-B', str(guard)], input=json.dumps(payload).encode(),
                                  capture_output=True, timeout=60, env=env)
        for tool, args in (('Write', {'file_path': log, 'content': 'x'}), ('Edit', {'file_path': log, 'old_string': 'a', 'new_string': 'b'}),
                           ('Bash', {'command': f'echo "yes" >> "{log}"'}), ('PowerShell', {'command': f'Set-Content "{log}" yes'})):
            with self.subTest(tool=tool):
                self.assertEqual(sg(tool, **args).returncode, 2)

    def test_reopen_drops_approvals_of_that_stage_and_later(self):
        self.cli('start', '--work-type', 'bugfix', '--request', 'x', '--without-setup')
        run = state.load(self.project)
        a, b, c = [s['slug'] for s in run['stages']][:3]
        run['stages'][0]['status'] = run['stages'][1]['status'] = 'done'
        run['approvals'] = [{'kind': 'deploy', 'said': 'y', 'stage': x, 'at': state.now()} for x in (a, b, c, None)]
        state.save(self.project, run)
        self.assertEqual(self.cli('reopen', b, '--reason', 'again'), 0)
        self.assertEqual([x['stage'] for x in state.load(self.project)['approvals']], [a, None])

    def test_solis_run_part_with_substitution_is_classified(self):
        for c in ('solis run status $(terraform apply)', 'solis run status `terraform apply`',
                  'solis run status > x; terraform apply', 'solis run status <(terraform destroy)'):
            with self.subTest(c=c):
                self.blocked(self.run_('Bash', command=c), 'This would')
        self.allowed(self.run_('Bash', command=".\\solis run done x"))
        self.allowed(self.run_('Bash', command='solis.cmd run status'))
        self.blocked(self.run_('PowerShell', command='.\\solis run status; terraform apply'), 'This would deploy')

    def test_approve_with_the_command_in_its_words_is_not_blocked(self):
        for said in ('yes, vercel deploy (prod)', 'yes, npm publish (v2)', 'yes, run terraform apply (prod)',
                     'yes, kubectl delete the pod (staging)'):
            with self.subTest(said=said):
                self.allowed(self.run_('Bash', command=f'solis run approve deploy --said "{said}"'))
        self.blocked(self.run_('Bash', command='solis run approve deploy --said "yes, vercel deploy $(date)"'), 'This would')
        self.blocked(self.run_('Bash', command='solis run status "$(terraform apply)"'), 'This would')
        self.blocked(self.run_('Bash', command='solis run status `terraform apply`'), 'This would')
        self.blocked(self.run_('Bash', command='solis run status $(terraform apply)'), 'This would')
        self.blocked(self.run_('Bash', command='solis run status "ok" (terraform apply)'), 'This would')

    def test_commands_split_outside_quotes_only(self):
        for said in ('yes; vercel deploy', 'yes & npm publish', 'ok | terraform apply'):
            with self.subTest(said=said):
                self.allowed(self.run_('Bash', command=f'solis run approve deploy --said "{said}"'))
        self.allowed(self.run_('Bash', command="solis run approve deploy --said 'yes; terraform apply'"))
        # PowerShell reads the backslash as text, so the quote closes there and `terraform apply` would run: blocked in both
        self.blocked(self.run_('Bash', command='solis run approve deploy --said "yes\\" ; terraform apply"'), 'This would deploy')
        for c in ('solis run status; terraform apply', 'solis run status && kubectl delete pod x',
                  'echo "a" ; terraform destroy', 'echo "a; b" ; terraform destroy',
                  'solis run approve deploy --said "ok" && terraform apply'):
            with self.subTest(c=c):
                self.blocked(self.run_('Bash', command=c), 'This would')
        self.blocked(self.run_('Bash', command='echo "x; y" > .solis/state.yaml'), 'solis run')
        self.allowed(self.run_('Bash', command='cat .solis/state.yaml 2>&1'))

    def test_a_tee_inside_quotes_is_only_text(self):
        self.allowed(self.run_('Bash', command='solis run start --work-type bugfix --request "a tee shirt shop for .solis/state.yaml"'))
        self.blocked(self.run_('Bash', command='solis run status | tee .solis/state.yaml'), 'solis run')
        self.blocked(self.run_('Bash', command='solis run status && echo "a tee" | tee .solis/state.yaml'), 'solis run')

    def test_monitor_is_checked_like_bash(self):
        self.blocked(self.run_('Monitor', command='terraform apply'), 'This would deploy')
        self.blocked(self.run_('Monitor', command='echo x > .solis/state.yaml'), 'solis run')
        self.allowed(self.run_('Monitor', command='tail -f app.log'))
        self.allowed(self.run_('Monitor'))
        self.assertIn('Monitor', json.loads((HOOK.parent / 'hooks.json').read_text(encoding='utf-8'))['hooks']['PreToolUse'][3]['matcher'])

    def test_memory_housekeeping_is_not_blocked(self):
        self.allowed(self.run_('mcp__memory__delete_observations', entityName='x', observations=['old']))
        self.blocked(self.run_('mcp__other__delete_entities'), "can't be undone")

    def test_other_tools_untouched(self):
        self.allowed(self.run_('Bash', command='git status'))
        self.allowed(self.run_('mcp__memory__read_graph'))


if __name__ == '__main__':
    unittest.main()
