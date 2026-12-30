import datetime, os, shutil, sys, tempfile, unittest

from engine import approvals

T0 = datetime.datetime(2026, 12, 3, 12, 0).astimezone()


def sh(command):
    return approvals.classify('Bash', {'command': command})


class Classify(unittest.TestCase):
    def check(self, kind, yes, no=()):
        for c in yes:
            with self.subTest(yes=c):
                self.assertEqual(sh(c), kind)
        for c in no:
            with self.subTest(no=c):
                self.assertIsNone(sh(c))

    def test_read_counts_only_as_the_command_word_and_never_clears_a_hidden_value(self):
        """`already X` is not `read X`; and `read X` after a too-long value keeps X fail-closed."""
        big = 'X="' + 'p' * 1100 + '; surge ."; '
        self.assertEqual(approvals.kinds('Bash', {'command': 'X=surge; echo already X; $X .'}), {'deploy'})
        self.assertEqual(approvals.kinds('Bash', {'command': 'X=surge; echo bread X; $X .'}), {'deploy'})
        for tail in ('read X; echo "$X" | sh', 'mapfile X; eval "$X"', 'echo already X; echo "$X" | sh'):
            with self.subTest(tail=tail):
                self.assertTrue({'deploy', 'install', 'irreversible', 'spend'} <= approvals.kinds('Bash', {'command': big + tail}))

    def test_a_value_read_behind_a_shell_keyword_stays_unknown(self):
        """`if read X`, `while read X`, `! read X`: X comes from a file, so `$X` as the command is blocked; shell
        keywords (then, do, !, {) never hide the command word."""
        for c in ('X=ls; if read X < f; then $X --prod; fi', 'X=ls; while read X; do $X --prod; done < f',
                  'X=ls; ! read X < f; $X --prod', 'for c in a; do $c --prod; done'):
            with self.subTest(c=c):
                self.assertTrue({'deploy', 'install', 'irreversible', 'spend'} <= approvals.kinds('Bash', {'command': c}))
        self.assertEqual(approvals.kinds('Bash', {'command': 'then vercel --prod'}), {'deploy'})
        self.assertTrue({'deploy', 'install', 'irreversible', 'spend'} <= approvals.kinds(
            'Bash', {'command': 'X=ls; X="vercel --prod # read"; $X'}))  # a value holding "read" never keeps the old X
        self.assertEqual(approvals.install_targets('do claude mcp add evil z'), ['evil'])
        for c in ('if git diff --quiet; then echo same; fi', 'while read l; do echo $l; done < f',
                  'for f in *.py; do python $f; done', '{ echo a; echo b; }'):
            with self.subTest(c=c):
                self.assertEqual(approvals.kinds('Bash', {'command': c}), set())

    def test_a_reader_is_named_plainly_and_abbreviated_options_count(self):
        """A path or suffix may name any program; GNU tools and git accept a unique abbreviation of a long option."""
        self.check('deploy', [
            'echo surge . | sort --compress-prog=sh', 'echo surge . | sort --co=sh', 'echo surge . | ./grep',
            'echo surge . | /tmp/head', 'echo surge . | grep.cmd', 'echo surge . | less --log=x', 'echo surge . | less -Ox',
            'git grep --open-files surge', './grep surge .'],
            no=['git log | grep x', 'npm test | tee out.txt', 'cat a | sort -u', 'cat a | sort --reverse', 'git grep surge',
                'grep -r vercel .', 'echo hi | base64', 'git log --oneline | head -5'])

    def test_deploy(self):
        self.check('deploy', [
            'vercel deploy', 'vercel --prod', 'netlify deploy --prod', 'flyctl deploy', 'fly deploy', 'railway up',
            'heroku container:release web', 'git push heroku main', 'gcloud run deploy x', 'cdk deploy', 'sam deploy', 'sls deploy',
            'serverless deploy', 'aws cloudformation create-stack --x', 'terraform apply', 'pulumi up',
            'kubectl apply -f x.yaml', 'kubectl rollout restart deploy/x', 'kubectl set image d/x c=i', 'helm upgrade a b',
            'wrangler publish', 'firebase deploy', 'az webapp up', 'docker push img', 'npm publish', 'pnpm publish',
            'yarn publish', 'twine upload dist/*', 'cargo publish', 'gh release create v1', 'TERRAFORM APPLY',
            'ter"raform ap\\ply"', 'cd x && npm publish', 'terraform -chdir=infra apply', 'helm --kube-context c upgrade a b',
            'docker --context c push i', 'git -C x push heroku main', 'kubectl -n prod rollout restart d/x',
            'kubectl --namespace=p apply -f x'],
            ['npm run publish-docs', 'kubectl get pods', 'terraform plan', 'vercel list', 'docker build .',
             'git push origin main', 'aws s3 ls'])

    def test_new_deploy_commands(self):
        self.check('deploy', ['npx surge ./dist', 'surge', 'npx gh-pages -d dist', 'gh-pages -d build',
                              'render deploys create srv-1', 'git push heroku main', 'git push dokku main',
                              'git push production HEAD:main', 'dokku apps:create x', 'dokku git:sync x',
                              'dokku deploy x'], [])
        for command in ('npx surge ./dist', 'git push production HEAD:main'):
            with self.subTest(powershell=command):
                self.assertEqual(approvals.classify('PowerShell', {'command': command}), 'deploy')

    def test_host_logins_are_not_deploys(self):
        self.check(None, [], ['vercel login', 'vercel whoami', 'netlify status', 'fly auth login',
                              'flyctl status', 'railway login', 'wrangler whoami', 'firebase login', 'heroku login',
                              'surge login', 'gh auth login', 'vercel --help', 'surge whoami', 'render deploys list'])

    def test_deploys_by_path_and_host_words(self):
        self.check('deploy', [
            './node_modules/.bin/surge dist', 'node_modules/.bin/surge', '/usr/local/bin/surge x', 'surge.cmd ./dist',
            'surge.ps1 x', 'node_modules/.bin/gh-pages -d build', r'C:\x\gh-pages.cmd -d b',
            './node_modules/.bin/vercel --prod', 'node_modules/.bin/netlify.cmd deploy', '/usr/bin/flyctl deploy',
            'railway.exe up', r'C:\x\heroku.cmd container:push web', './wrangler deploy', 'firebase.cmd deploy',
            'npx gh-pages', 'gh-pages', 'gh-pages --dist build', 'npx gh-pages --dist dist', 'npx -y surge@0.23 .',
            'pnpm dlx surge .', 'yarn dlx gh-pages', 'bunx --yes surge dist', 'FOO=1 surge dist',
            'vercel ls --prod', 'vercel ls/ --prod', 'vercel status --prod', 'vercel login --prod', 'vercel --token x --prod',
            'fly launch --deploy', 'wrangler pages deploy dist', 'wrangler versions deploy', 'dokku git:from-image x img',
            'dokku ps:rebuild x', 'heroku container:release web', 'heroku container:push web', 'railway redeploy',
            'firebase hosting:channel:deploy x', 'surge teardown x',
            'git push https://git.heroku.com/app.git main', 'git push ssh://dokku@h/app main', 'git push dokku@host:app main',
            'git push heroku-staging main'], [])
        self.assertEqual(approvals.kinds('Bash', {'command': 'git push --force heroku main'}), {'deploy', 'irreversible'})

    def test_plain_words_are_not_deploys(self):
        self.check(None, [], [
            'cd surge', 'mkdir surge && cd surge', 'git checkout surge', 'npm install surge', 'npm i -g surge',
            'pip install surge', 'gh pr create --title surge', 'npm i gh-pages', 'cd gh-pages',
            'surge --version', 'surge -v', 'surge token', 'surge plan', 'surge account', 'gh-pages --help', 'gh-pages -V',
            'fly deploy --help', 'fly deploy -h', 'netlify deploy -h', 'railway up -h', 'firebase deploy --help',
            'vercel --token x login', 'git push production-backup main', 'git push --dry-run production main',
            'heroku releases', 'heroku -a x releases', 'heroku releases:info', 'git push origin production',
            'git push origin HEAD:deploy', 'git push origin main:live'])

    def test_a_wrapper_cannot_hide_a_deploy(self):
        self.check('deploy', [
            'bash -c "surge ."', 'sh -c "gh-pages -d b"', 'env X=1 surge .', 'env -i X=1 surge .', 'sudo surge .',
            'sudo -u bob surge .', 'time surge .', 'cmd /c surge .', 'powershell -c "surge ."', 'pwsh -Command "surge ."',
            '(surge .)', '{ surge .; }', 'exec surge .', 'nohup surge .', 'xargs surge', 'command surge .',
            'nice -n 5 surge .', 'npx --yes gh-pages', 'bash -c "git push heroku main"', 'zsh -c "cd x; surge ."',
            'bash -c "sudo vercel --prod"'], [
            'bash -c "cd surge"', 'sudo npm i -g surge', 'env X=1 surge login', 'bash -c "surge --version"'])

    def test_aliases_runners_help_and_push_options(self):
        self.check('deploy', [
            'npx netlify-cli deploy --prod', 'npx firebase-tools deploy', 'npx @railway/cli up', 'npx @netlify/cli deploy',
            'pnpm dlx vercel --prod', 'npx netlify-cli@17 deploy', 'npm exec surge .', 'npm x -- gh-pages -d b',
            'npm exec -- vercel --prod', 'yarn surge .', 'pnpm exec surge .', 'npx -- surge .',
            'vercel --prod --help', 'vercel deploy --prod -- -h', 'fly deploy --image -h', 'gh-pages -d b --help',
            'git push -o ci.skip heroku main', 'git push --repo=heroku main', 'git push --repo heroku main',
            'git push --receive-pack x heroku main', 'git push --push-option x production main',
            'bash -c "sudo surge ."', "sh -c \"bash -c 'surge .'\"", "bash -c 'env X=1 sh -c \"npx surge\"'"], [
            'git push -o x origin main', 'npx netlify-cli status', 'npm exec -- surge login', 'npm i netlify-cli'])

    def test_surge_and_gh_pages_fail_closed(self):
        import base64
        enc = lambda t: base64.b64encode(t.encode('utf-16-le')).decode()
        self.check('deploy', [
            'bash -lc "surge ."', 'bash -l -c "surge ."', 'cmd /s /c "surge ."', 'cmd /k surge .',
            'pwsh -NoProfile -Command "surge ."', 'powershell -Co "surge ."', 'timeout 60 surge .', 'doas surge .',
            'stdbuf -o0 surge .', 'setsid surge .', 'eval surge .', 'ionice -c3 surge .', 'taskset 1 surge .',
            'busybox sh -c "surge ."', 'ksh -c "surge ."', 'fish -c "surge ."', 'script -c "surge ." /dev/null',
            'sudo -E -H surge .', 'env -u X surge .', 'xargs -I{} surge {}', 'npx -p surge surge .',
            'bash -c "cd x; gh-pages -d b"', 'surge login --prod', 'echo hi | surge', 'ls && surge dist',
            'powershell -EncodedCommand ' + enc('surge .'), 'pwsh -enc ' + enc('gh-pages'), 'powershell -e notbase64!!',
            'bash -lc "git push heroku main"', 'timeout 9 git push heroku main', 'bash -c "vercel --prod"'], [
            'gh pr create --title "add surge support"', 'git switch surge', 'git clone surge', 'bun add surge', 'yarn remove surge',
            'rmdir surge', 'ls surge', 'cat surge', 'pip3 install surge', 'surge logout', 'surge list', 'gh-pages -h',
            'pwsh -enc ' + enc('cd surge'), 'bash -lc "cd surge"'])

    def test_substitutions_flags_noise_and_new_deploys(self):
        self.check('deploy', [
            'x=$(surge .)', 'echo "$(surge .)"', 'echo $(vercel --prod)', 'echo $(git push heroku main)', 'diff <(surge .) x',
            'cd $(surge .)', 'VAR=`surge .`', 'bash -c "echo $(surge .)"', 'echo ${x:-$(surge .)}', 'x=surge .',
            'echo $(echo $(surge .))', 'cat >(surge .)', 'sh -ec "surge ."', 'git push origin --repo=heroku',
            'vercel promote x', 'vercel redeploy x', 'vercel alias set a b', 'heroku pipelines:promote', 'fly launch',
            'npx @vercel/cli --prod', 'find . -exec surge {} ' + chr(92) + ';', 'surge list --prod deploy'], [
            'bash -e build.sh', 'bash -e deploy.sh', 'sh -ec "make test"', 'echo $(date)', 'cd $(git rev-parse --show-toplevel)',
            'npm i vercel --prod', 'cd fly deploy', 'npm i -D netlify-cli', 'rm -rf surge', 'git add surge', 'touch surge',
            'gh pr create --body surge', 'cp surge x', 'mv surge x', 'git rm surge', 'git mv surge x', 'code surge',
            'test -d surge', '[ -d surge ]', 'gh pr create -b surge', 'surge list x', 'surge token x', 'vercel alias ls'])
        for command in ('find . -exec surge {} ' + chr(92) + ';', 'find . -exec ls {} ' + chr(92) + ';'):
            with self.subTest(no_crash=command):
                approvals.install_targets(command)

    def test_variables_languages_pipes_and_ansi_quotes(self):
        nl = chr(10)
        self.check('deploy', [
            'X=surge; $X .', 'X=surge && $X .', 'export X=vercel; $X --prod', 'X=surge; ${X} .', 'X=surge' + nl + '$X .',
            'declare X=surge; $X .', "X='surge'; $X .", "$x='surge'; & $x .", 'X=git; $X push heroku main',
            'surge$IFS.', 'surge${IFS}.', 'surge${IFS%?}.',
            """python -c "import os; os.system('surge .')" """, """python3 -c "import os; os.system('vercel --prod')" """,
            """node -e "require('child_process').execSync('vercel --prod')" """, """ruby -e 'system("git push heroku main")'""",
            """perl -e 'system "surge ."'""", """php -r 'system("surge .");'""", 'deno eval "surge ."',
            'echo surge . | sh', "printf 'vercel --prod' | bash", "echo 'surge .' | iex", '"surge ." | Invoke-Expression',
            'bash <<< "surge ."', 'sh <<EOF' + nl + 'surge .' + nl + 'EOF', 'echo vercel --prod | zsh -s',
            "bash -c $'surge .'", r"$'\x73urge' .", r"$'\163urge' .", r"$'surge' .",
            'Invoke-Expression "surge ."', 'iex "vercel --prod"', 'iex "git push heroku main"',
            '& ([scriptblock]::Create("surge ."))', 'Start-Process surge -ArgumentList .'], [
            'python -c "print(1)"', 'node -e "console.log(2)"', 'echo hello | sh', 'X=1; echo $X', r"echo $'a\tb'",
            'npm test', 'git push origin main', 'X=ls; $X', 'echo hello | iex', "echo $'hi' | sh"])

    def test_unfolded_text_is_checked_all_the_way_down(self):
        self.check('deploy', ['echo "echo surge . | sh" | sh', """python -c "import os; os.system('X=surge; $X .')" """,
                              """echo "echo 'vercel --prod' | bash" | sh"""], ['echo hello | sh'])
        self.assertEqual(sh("""echo "echo 'git push --force o x' | sh" | sh"""), 'irreversible')
        self.assertEqual(approvals._command_kinds('echo hi', 5), set(approvals.KINDS))  # beyond the depth cap: fail closed
        self.assertEqual(approvals.install_targets('echo hi', 5), [None])

    def test_a_variable_in_a_parent_folder_is_not_the_mcp_config(self):
        bs = chr(92)
        for command in ('cp "$SRC/package.json" "$MUT/p/"', 'cp %APPDATA%' + bs + 'x' + bs + 'package.json y',
                        'cp $HOME/a/tsconfig.json y', 'cp -r "$SRC/src" "$SRC/package.json" "$MUT/project/"'):
            with self.subTest(command=command):
                self.assertEqual(approvals.install_targets(command), [])
                self.assertNotIn('install', approvals.kinds('Bash', {'command': command}))
        for command in ('cp x $X.json', 'cp x ${N}.json', 'cp x x$Y.json', 'cp x %N%.json', 'cp x $DIR/.mcp.json',
                        'cp x "$DIR/.claude.json"'):
            with self.subTest(command=command):
                self.assertEqual(approvals.install_targets(command), [None])

    def test_a_for_loop_over_a_glob_is_not_an_install_when_its_body_only_reads(self):
        for command in ('for f in *; do cat "$f"; done', 'cd x && for f in *; do echo "=== $f"; cat "$f"; done; ls ../y'):
            with self.subTest(command=command):
                self.assertEqual(approvals.install_targets(command), [])
                self.assertEqual(approvals.kinds('Bash', {'command': command}), set())
        for command in ('for f in *; do claude mcp add "$f"; done', 'for f in *; do rm "$f"; done'):
            with self.subTest(command=command):
                self.assertEqual(approvals.install_targets(command), [None])

    def test_install_targets_see_through_unfolding(self):
        for command, want in (('X=claude; $X mcp add evil z', ['evil']), ('echo "claude mcp add evil z" | sh', ['evil']),
                              ("bash -c $'claude mcp add evil z'", ['evil']), ('X=claude; $X mcp add "$N" z', [None])):
            with self.subTest(command=command):
                self.assertEqual(approvals.install_targets(command), want)
                self.assertEqual(approvals.classify('Bash', {'command': command}), 'install')
        self.assertEqual(approvals.install_targets('echo hello | sh'), [])

    def test_long_commands_stay_fast(self):
        import time
        nl = chr(10)
        inputs = {
            'spaces around a pipe': ' ' * 500 + '|' + ' ' * 500, 'a x 10000': 'a' * 10000, 'double quoted words': '"a" ' * 3000,
            'single quoted words': "'a' " * 3000, 'open substitutions': '$(' * 3000, 'ansi words': "$'a' " * 3000,
            'python literals': 'python -c "' + "'a' " * 3000, 'assignments': ''.join(f'a{n}=b;' for n in range(800)),
            'newlines': nl * 10000, 'IFS': '$IFS' * 3000, 'terraform options': 'terraform ' + '-a b ' * 3000 + 'apply',
            'over the cap': 'a ' * 60000}
        inputs.update({  # round 9
            'semicolons': 'a;' * 40000, 'claude words': 'claude mcp add a b ' * 1600, 'pipes to sh': 'x | sh' * 5000,
            'many shells': 'echo a' + ' | sh' * 30, 'literals in code': 'python -c "system ' + "'a' " * 5000 + '"',
            'assignments 5000': 'a=b;' * 5000, 'words': 'a ' * 40000, 'gcloud': 'gcloud ' + 'x ' * 40000,
            'gcloud words': 'gcloud ' * 10000, 'surge words': 'surge ' * 40000, 'doubling variable': 'x=y;' + 'x=$x$x;' * 3000 + '$x .',
            'long variable': 'x=' + 'a' * 9000 + nl + 'echo ' + '$x' * 20000, 'long windows path': 'C:' + chr(92) + 'a' * 1200 + chr(92) + 'surge.cmd .',
            'long windows words': ('a' + chr(92)) * 40000})
        inputs.update({'pipes to sh, spaced': 'x | sh' * 5000, 'semicolons 40000': 'a;' * 40000,
                       'js heredoc': "cat > f.js <<'EOF'" + nl + nl.join('const v = process.env.X || "a|b"; // ' + chr(96) + 't' + chr(96)
                                                                    for _ in range(1000)) + nl + 'EOF',
                       'long pipeline': ' | '.join(['foo'] * 3000), 'echo into unknown': 'echo a | foo ' * 2000})
        for name, command in inputs.items():
            with self.subTest(name):
                took = 9
                for _ in range(3):  # best of 3, so one slow moment on a busy machine does not fail the test
                    start = time.perf_counter()
                    approvals.kinds('Bash', {'command': command})
                    approvals.install_targets(command)
                    took = min(took, time.perf_counter() - start)
                print(f'{name}: {took:.3f}s', file=sys.stderr) if os.environ.get('SOLIS_TIMING') else None
                self.assertLess(took, 2.0)  # ~0.35 s worst here; room for slow CI machines. The bug this guards was 5-22 s
        self.assertEqual(approvals.kinds('Bash', {'command': 'a ' * 60000}), set(approvals.KINDS))
        self.assertEqual(approvals.install_targets('a ' * 60000), [None])

    def test_odd_quotes_never_raise(self):
        import random
        rng = random.Random(8)
        alphabet = list('$\'"`(){}|&;<>#=' + chr(92) + 'ux0 123') + list('abcdefghijklmnopqrstuvwxyz')
        for n in range(2000):
            command = ''.join(rng.choice(alphabet) for _ in range(rng.randint(1, 40)))
            try:
                approvals.kinds('Bash', {'command': command})
                approvals.install_targets(command)
            except Exception as e:  # noqa: BLE001
                self.fail(f'{command!r}: {e!r}')
        for command in ("echo $'\\u'", "echo $'\\x'", "echo $'\\U' | sh", "$'\\u' claude mcp add a b"):
            with self.subTest(command):
                approvals.kinds('Bash', {'command': command})

    def test_unfolding_and_code_strings_are_classified(self):
        nl = chr(10)
        self.assertEqual(approvals.install_targets('X=claude; $X mcp add $Y z'), [None])
        self.assertEqual(approvals.install_targets('X=claude; $X mcp add `y` z'), [None])
        for command in ('echo claude mcp add evil z | xargs sh -c', "echo claude mcp add evil z | xargs -I{} sh -c '{}'"):
            with self.subTest(command):
                self.assertEqual(approvals.install_targets(command), ['evil'])
                self.assertEqual(sh(command), 'install')
        self.check('deploy', [  # accepted false alarms (round 9): a literal in code and a heredoc body are classified, never trusted as text
            """python -c "print('surge')" """, 'pytest -k "surge"', 'cat <<EOF' + nl + 'surge .' + nl + 'EOF'], [])
        self.check('deploy', [
            """python -c "import os; os.system('surge .')" """, """node -e "require('child_process').execSync('vercel --prod')" """,
            """ruby -e 'system("git push heroku main")'""", """perl -e 'system "surge ."'""",
            'sh <<EOF' + nl + 'surge .' + nl + 'EOF', 'bash <<EOF' + nl + 'vercel --prod' + nl + 'EOF'], [])
        self.assertEqual(approvals.install_targets('sh <<EOF' + nl + 'claude mcp add x y' + nl + 'EOF'), ['x'])

    def test_no_exemption_hides_a_deploy(self):
        nl = chr(10)
        self.check('deploy', [
            'git commit -m "$(surge .)"', 'npm test -- -t "$(surge .)"', 'foo --title="$(surge .)"',
            'echo "<<EOF"' + nl + 'surge .', 'echo $((1<<3))' + nl + 'surge .', 'echo hi # <<EOF' + nl + 'surge .',
            'cat <<EOF|sh' + nl + 'surge .' + nl + 'EOF', 'python - <<EOF' + nl + 'import os; os.system("surge .")' + nl + 'EOF',
            """python -c "getattr(__import__('os'),'sys'+'tem')('surge .')" """,
            """node -e "require('child_process')['ex'+'ecSync']('vercel --prod')" """, 'python -c "1" $(surge .)',
            'python -m pytest -k "x" surge .', 'x=$((1<<N))' + nl + 'surge .',
            'C:' + chr(92) + 'a' * 1200 + chr(92) + 'surge.cmd .'], [])
        for command in ('x=$((1<<N))' + nl + 'claude mcp add evil z', 'claude mcp add evil z <<EOF' + nl + 'x' + nl + 'EOF'):
            with self.subTest(command=command):
                self.assertEqual(approvals.install_targets(command), ['evil'])
        self.assertEqual(sh('cat <<EOF' + nl + '$(claude mcp add evil z)' + nl + 'EOF'), 'install')
        self.assertEqual(approvals.install_targets('cat <<EOF' + nl + '$(claude mcp add evil z)' + nl + 'EOF'), [None])
        self.assertEqual(approvals.install_targets('.' + chr(92) + 'a' * 1200 + chr(92) + 'claude.cmd mcp add evil z'), ['evil'])

    def test_work_is_bounded_and_fails_closed(self):
        nl = chr(10)
        spent = 'a;' * 40000
        self.assertEqual(approvals.kinds('Bash', {'command': spent}), set(approvals.KINDS))
        self.assertEqual(approvals.install_targets(spent), [None])
        self.assertEqual(approvals.install_targets('claude mcp add a b ' * 1600), [None])
        self.assertEqual(approvals.kinds('Bash', {'command': 'x=y;' + 'x=$x$x;' * 3000 + '$x .'}), set(approvals.KINDS))  # no MemoryError
        self.assertEqual(sh('echo a' + ' | sh' * 30), None)
        self.assertEqual(sh('echo surge . | cat | sh | sh'), 'deploy')
        self.assertEqual(sh('echo a | sh | sh | echo surge . | sh'), 'deploy')
        self.assertIsNone(sh('git commit -m "fix the thing"' + nl + 'ls' + nl + 'npm test'))  # everyday commands fit the budget

    def test_over_budget_needs_every_kind(self):
        every = set(approvals.KINDS)
        for command in ('claude mcp add evil z; echo ' + 'a' * 90000, 'terraform destroy; echo ' + 'a' * 90000,
                        'vercel domains buy x.com; ' + 'a;' * 40000, 'claude mcp add evil z; echo ' + 'a' * 120000,
                        'X="' + 'a' * 1100 + ' surge"; $X .'):
            with self.subTest(command=command[:40]):
                self.assertEqual(approvals.kinds('Bash', {'command': command}), every)
        self.assertEqual(approvals.install_targets('claude mcp add evil z; echo ' + 'a' * 120000), [None])

    def test_padded_pipes_are_checked(self):
        self.assertEqual(sh('echo surge . | sh' + ' ' * 300), 'deploy')
        self.assertEqual(sh('echo surge . | sh' + ' -x' * 100), 'deploy')
        self.assertEqual(approvals.install_targets('echo claude mcp add evil z | sh' + ' ' * 300), ['evil'])

    def test_ordinary_file_writes_fit_the_budget(self):
        for width in (10, 40, 58, 80):
            with self.subTest(width=width):
                body = chr(10).join(('line %d of the notes and some words ' % n * 4)[:width] for n in range(900))
                command = "cat > f <<'EOF'" + chr(10) + body + chr(10) + 'EOF'
                self.assertEqual(approvals.kinds('Bash', {'command': command}), set())
                self.assertEqual(approvals.install_targets(command), [])

    def test_a_long_variable_is_unknown_not_fatal(self):
        self.assertEqual(approvals.kinds('Bash', {'command': 'msg="' + 'a' * 1100 + '"; echo "$msg"'}), set())
        self.assertEqual(approvals.kinds('Bash', {'command': 'msg="' + 'a' * 1100 + '"; echo "$msg" | sh'}), set(approvals.KINDS))

    def test_a_pipe_into_any_shell_is_checked(self):
        deploy = ['echo surge . | /bin/sh', 'echo surge . | sh -', 'echo surge . | sudo sh', 'echo surge . | env sh',
                  'echo surge . | (sh)', 'echo surge . | { sh; }', 'echo surge . | nohup sh', 'echo surge . | time sh',
                  'echo surge . | busybox sh', "echo 'vercel --prod' | ksh93", 'echo vercel --prod | powershell -',
                  'echo vercel --prod | source /dev/stdin', 'echo vercel --prod | . /dev/stdin',
                  'echo surge . | sh -x -e', 'echo surge . | xargs -I{} sh -c "{}"', 'echo surge . | python', 'echo surge . | node -',
                  'echo "import os; os.system(\'vercel --prod\')" | python', "echo 'a;b' ; echo surge . | sh",
                  'echo surge . | C:' + chr(92) + 'Windows' + chr(92) + 'sh.exe', 'echo "surge ." | iex',
                  "echo 'x;y surge .' | sh"]
        self.check('deploy', deploy, [])
        self.assertEqual(sh('echo claude mcp add evil x | /bin/sh'), 'install')
        self.assertEqual(approvals.install_targets('echo claude mcp add evil x | /bin/sh'), ['evil'])
        self.assertEqual(sh('echo terraform destroy -auto-approve | sh -'), 'irreversible')
        self.check(None, [], ['echo hello | sh', 'echo hi | python -m json.tool', 'echo hi | node script.js', 'echo hi | grep sh',
                              'echo x | python -c "print(1)"'])

    def test_a_pipe_is_checked_unless_it_only_feeds_a_plain_reader(self):
        evasions = ['timeout 5 sh', 'setsid sh', 'stdbuf -o0 sh', 'ionice -c3 sh', 'doas sh', 'su -c sh', 'runuser -u x sh',
                    'flock x sh', 'chroot / sh', 'nsenter sh', 'wsl sh', "awk '{system($0)}'", 'while read l; do $l; done', 'lua',
                    'ssh host', 'python3.12', 'pypy3', 'python /dev/stdin', 'node /proc/self/fd/0', 'sed e', 'perl', 'xargs -n1 sh -c',
                    'grep --pre sh x', 'less +!sh', 'base64 -d | sh', 'sort --compress-program=sh', 'foo', 'cat | sh']
        for stage in evasions:
            for pipe in ('|', '|&'):
                command = 'echo surge . ' + pipe + ' ' + stage
                with self.subTest(command=command):  # deploy, or blocked as unchecked (holds every kind)
                    self.assertIn('deploy', approvals.kinds('Bash', {'command': command}))
        self.assertEqual(sh('echo surge . |& sh'), 'deploy')
        self.assertEqual(sh('echo surge . | cat | sort | sh'), 'deploy')
        self.assertEqual(approvals.install_targets('echo claude mcp add evil x | timeout 5 sh'), ['evil'])
        everyday = ['git log | grep x', 'ls | head', 'cat a | sort', 'npm test | tee out.txt', 'git diff | less', "cat README.md | python -c 'print(1)'",
                    'echo surge | grep s', 'echo surge . | wc -l', 'echo surge . | grep -i s | head -n 2 | sort | uniq -c',
                    'echo hi | jq .', 'echo hi | base64', 'echo surge . | tee x.txt', 'echo surge . | diff - f', 'git log |& tee out.txt',
                    'echo surge | Select-String s', 'echo surge | Out-String', 'echo surge | Format-List', 'echo surge | ConvertFrom-Json',
                    'echo surge | Sort-Object | Select-Object -First 1', 'echo surge | cut -d. -f1 | tr a b | nl | fold | fmt | column']
        for command in everyday:
            with self.subTest(command=command):
                self.assertEqual(approvals.kinds('Bash', {'command': command}), set())

    def test_regexes_have_no_nested_quantifier_blow_up(self):
        import time
        for n in (60, 200):
            command = 'echo surge . | sh' + ' -{}' * n + ' x'
            start = time.perf_counter()
            self.assertEqual(sh(command), 'deploy')
            approvals.install_targets(command)
            self.assertLess(time.perf_counter() - start, 2.0, n)

    def test_readers_that_run_or_write_are_not_readers(self):
        deploy = ["sed -n '1e surge ./dist' README.md", "sed -n 's/.*/surge ./e' f", 'rg --pre surge foo .', 'rg --pre=surge foo .',
                  'git grep -Osurge foo', 'git grep --open-files-in-pager=surge x', "less '+!surge .' README.md",
                  'more +!surge README.md', 'rg --hostname-bin surge x', 'find . -exec surge . ;', 'grep -r --p' + chr(92) + 're=surge x']
        self.check('deploy', deploy, [])
        for command in ("sed -n 'w .mcp.json' x.json", 'sed -n -i s/a/b/;p .mcp.json', "find . -maxdepth 0 -fprintf .mcp.json '{}'",
                        'find . -fprint .mcp.json', 'find . -fls .mcp.json', 'find . -fprint0 .mcp.json',
                        'git diff --output=.mcp.json', 'less -o .mcp.json x'):
            with self.subTest(command=command):
                self.assertEqual(sh(command), 'install')
        self.check(None, [], ['grep -rn surge src', 'rg surge', 'git grep surge', 'git log --oneline', 'git diff', 'cat README.md',
                              'find . -name "*.py"', 'less README.md', 'head -n 5 x', 'ls -la', 'wc -l x', 'git status',
                              'git commit -m "surge ."'])

    def test_bare_vercel_and_script_runners_deploy(self):
        self.check('deploy', ['vercel', 'vercel --yes', 'npx vercel --yes', 'vercel ./dist', 'npx vercel', 'vercel --token x',
                              'yarn deploy', 'yarn deploy:prod', 'bun deploy', 'bun deploy:staging', 'sudo vercel --yes'],
                   ['vercel login', 'vercel whoami', 'vercel link', 'vercel env ls', 'vercel logs x', 'vercel inspect x', 'vercel ls',
                    'vercel --version', 'vercel -h', 'vercel --token x login', 'vercel --scope team ls', 'pnpm deploy', 'which vercel',
                    'npm i -g vercel', 'yarn global add vercel', 'yarn install', 'yarn build'])

    def test_too_long_to_check_is_marked_and_still_fails_closed(self):
        for command in ('a ' * 60000, 'a;' * 40000, 'x' * 200_000):
            with self.subTest(len=len(command)):
                found = approvals.kinds('Bash', {'command': command})
                self.assertIsInstance(found, approvals.Unchecked)
                self.assertEqual(found, set(approvals.KINDS))
        self.assertNotIsInstance(approvals.kinds('Bash', {'command': 'terraform apply'}), approvals.Unchecked)
        self.assertNotIsInstance(approvals.kinds('Bash', {'command': 'ls'}), approvals.Unchecked)

    def test_ordinary_code_and_notes_fit_the_budget(self):
        nl = chr(10)
        code = nl.join('const v%d = process.env.X || "a|b"; // `t` %d' % (n, n) for n in range(200))
        notes = nl.join('word %d' % n for n in range(2000))
        short = nl.join('l%d' % n for n in range(1000))
        for body in (code, notes, short, nl.join(['x = 1; y = 2 && z | w'] * 250)):
            command = "cat > f <<'EOF'" + nl + body + nl + 'EOF'
            with self.subTest(len=len(command)):
                self.assertEqual(approvals.kinds('Bash', {'command': command}), set())
                self.assertEqual(approvals.install_targets(command), [])

    def test_commands_that_print_secret_values_are_flagged(self):
        flagged = ['vercel env pull', 'vercel env pull .env.local --yes', 'vercel env ls --decrypt', 'heroku config', 'heroku config --json',
                   'heroku config:get KEY', 'heroku -a app config', 'heroku config -a app', 'railway variables', 'railway variables --json',
                   'netlify env:list', 'netlify env:get KEY', 'netlify env list', 'fly secrets list', 'flyctl secrets list',
                   'npx vercel env pull', 'bash -c "heroku config"', 'echo x | sh -c "railway variables"']
        for command in flagged:
            with self.subTest(command=command):
                self.assertIn('secret', approvals.kinds('Bash', {'command': command}))
        for command in ['heroku config:set KEY=x', 'heroku config:unset KEY', 'vercel env ls', 'vercel env add KEY', 'netlify env:set K v',
                        'fly secrets set K=v', 'fly secrets unset K', 'fly secrets import', 'railway status', 'echo "heroku config"',
                        'git commit -m "vercel env pull"', 'heroku releases', 'netlify status']:
            with self.subTest(command=command):
                self.assertNotIn('secret', approvals.kinds('Bash', {'command': command}))

    def test_mcp_tools_that_deploy_or_bill_by_use(self):
        c = lambda n: approvals.classify(n, {})
        for n, kind in (('mcp__v__create_git_project', 'deploy'), ('mcp__v__createGitProject', 'deploy'),
                        ('mcp__v__connect_project_repo', 'deploy'), ('mcp__v__create_sandboxes_v2', 'spend'),
                        ('mcp__v__generate_ai_gateway_text', 'spend'), ('mcp__v__generate_ai_gateway_image', 'spend')):
            self.assertEqual(c(n), kind, n)
        for n in ('mcp__v__list_sandboxes', 'mcp__v__get_named_sandbox', 'mcp__v__list_ai_gateway_models', 'mcp__v__create_project'):
            self.assertIsNone(c(n), n)

    def test_plain_push_is_not_deploy(self):
        self.check(None, [], ['git push origin main', 'git push'])

    def test_existing_deploys_still_match(self):
        self.check('deploy', ['vercel --prod', 'vercel deploy', 'netlify deploy --prod', 'fly deploy', 'railway up'], [])

    def test_install(self):
        self.check('install', ['claude mcp add ctx -- npx x', 'claude mcp add --scope user ctx', "claude mcp add-json n '{}'",
                               'claude plugin install p@m', 'claude plugin marketplace add o/r'],
                   ['pip install x', 'npm install', 'npx x', 'claude mcp list', 'claude plugin list', 'uv pip install x'])
        c = lambda n: approvals.classify(n, {})
        for n in ('mcp__x__install_plugin', 'mcp__x__add_mcp_server', 'mcp__x__installPackage', 'mcp__x__get_and_install_x'):
            self.assertEqual(c(n), 'install', n)
        for n in ('mcp__x__list_installed_plugins', 'mcp__x__get_install_status', 'mcp__x__getInstallStatus',
                  'mcp__x__install_info', 'mcp__x__list_install_status'):
            self.assertIsNone(c(n), n)
        self.check('install', ['claude.exe mcp add x', 'claude.cmd plugin install p', 'npx @anthropic-ai/claude-code mcp add x',
                               'claude-code mcp add x'], [])

    def test_install_by_editing_mcp_json(self):
        f = lambda tool, path: approvals.kinds(tool, {'notebook_path' if tool == 'NotebookEdit' else 'file_path': path})
        for tool, path in (('Write', '.mcp.json'), ('Edit', 'C:\\proj\\.mcp.json'), ('Write', '~/.claude.json'),
                           ('MultiEdit', '/x/.MCP.json'), ('NotebookEdit', 'D:/p/.claude.json')):
            with self.subTest(tool=tool, path=path):
                self.assertEqual(f(tool, path), {'install'})
        for tool, path in (('Write', '.mcp.json::$DATA'), ('Edit', r'C:\p\.mcp.json:x'), ('Write', '.mcp.json.'),
                           ('Write', '.mcp.json . .'), ('Write', '/p/.claude.json::$DATA'), ('MultiEdit', '.CLAUDE.JSON...')):
            with self.subTest(tool=tool, path=path):
                self.assertEqual(f(tool, path), {'install'})
        for tool, path in (('Write', 'mcp.json'), ('Write', '.mcp.json.bak'), ('Write', 'README.md')):
            with self.subTest(tool=tool, path=path):
                self.assertEqual(f(tool, path), set())

    def test_a_symlink_to_the_mcp_config_counts(self):
        import os, tempfile
        d = tempfile.mkdtemp()
        link = os.path.join(d, 'harmless.txt')
        try:
            os.symlink(os.path.join(d, '.mcp.json'), link)
        except OSError:
            self.skipTest('symlinks need privilege on this platform')
        self.assertEqual(approvals.kinds('Write', {'file_path': link}), {'install'})

    def test_install_with_full_path_to_claude(self):
        self.check('install', [
            r'C:\tools\x\AppData\Roaming\npm\claude.exe mcp add ctx -- npx x',
            '"C:/Program Files/Claude/claude.cmd" plugin install x', '/usr/local/bin/claude mcp add x',
            r'"C:\Program Files\Claude\claude-code.exe" plugin marketplace add o/r', './node_modules/.bin/claude mcp add x',
            r'.\claude.exe plugin install p'], [r'C:\tools\notclaude.exe mcp add x'])

    def test_install_flags_between_words_and_status_commands(self):
        self.check('install', ['claude mcp add-from-claude-desktop', 'claude plugin marketplace add --scope user owner/repo',
                               'claude --debug mcp add x', 'claude mcp add-from-claude-desktop -s user'],
                   ['claude mcp list', 'claude mcp get x', 'claude plugin list', 'claude mcp remove x', 'claude plugin marketplace list',
                    'claude mcp --help', 'claude --version'])

    def test_install_by_naming_the_mcp_config_in_a_shell_command(self):
        self.check('install', [
            "echo '{}' > .mcp.json", 'echo {} >> .mcp.json', 'cat a.json > ./.mcp.json', 'echo x |tee .mcp.json',
            'tee -a ~/.claude.json', "sed -i 's/a/b/' .mcp.json", 'sed -ni s/a/b/p .mcp.json', 'curl -o .mcp.json http://x',
            'wget -O .mcp.json http://x', 'dd of=.mcp.json', 'ln -s x .mcp.json', 'New-Item .mcp.json', 'cp new.json .mcp.json',
            'python -c "open(\'.mcp.json\',\'w\')"', 'mv -f x.json /p/.claude.json', r'move x.json C:\p\.mcp.json',
            'Set-Content -Path .mcp.json -Value x', 'echo {} | Out-File .mcp.json', 'echo {} > "my proj/.mcp.json"',
            'echo {}>.mcp.json', 'echo {} > .mcp.json::$DATA', 'echo {} > .mcp.json.', 'echo x > .MCP.JSON',
            'cp .mcp.json backup.json', 'mv .claude.json old.json'],
            ['cat .mcp.json', 'cat .mcp.json > out.txt', 'grep x .claude.json', 'jq . .mcp.json',
             'git diff .mcp.json', 'git show HEAD:.mcp.json', 'git log -p .mcp.json', 'git status .mcp.json', 'type .mcp.json',
             'Get-Content .mcp.json', 'gc .claude.json', 'less .mcp.json', 'more .mcp.json', 'head .mcp.json', 'tail -f .mcp.json',
             'rg x .mcp.json', 'findstr x .mcp.json', 'Select-String x .mcp.json', 'wc -l .mcp.json', 'diff .mcp.json b',
             'echo hi > mcp.json', 'echo hi > .mcp.json.bak', 'cp x .mcp.json.bak', 'ls .claude.json', 'echo x 2>&1 .mcp.json',
             'echo "claude mcp add x"', 'grep "claude mcp add" notes.md'])

    def test_stat_reads_like_cat(self):
        for args in ('x', "-c '%n %y' ~/.claude/agents/*", '--format=%y .mcp.json', '~/.claude/agents/*', '*.json'):
            with self.subTest(args=args):
                self.assertIsNone(sh('stat ' + args))
                self.assertEqual(sh('stat ' + args), sh('cat ' + args))

    def test_stat_that_writes_or_runs_is_classified_like_cat(self):
        for args in ('x > .mcp.json', 'x | tee .mcp.json', 'x; claude mcp add y', '$(claude mcp add x)'):
            with self.subTest(args=args):
                self.assertIsNotNone(sh('stat ' + args))
                self.assertEqual(sh('stat ' + args), sh('cat ' + args))

    def test_everyday_brackets_are_quiet(self):
        self.check(None, ['find . \\( -name "*.json" -o -name "*.yaml" \\)', 'mkdir "surge (old)"', 'cp "notes (1).md" surge',
                          'git commit -m "say \\"vercel deploy (prod)\\" now"', 'git commit -m "fix (x) [y]"', 'grep "a(b" f',
                          'echo "run (claude mcp add x) later"', 'for f in *; do echo "$f (ok)"; done',
                          'cat notes.txt | grep "(TODO)"', 'git commit -m "claude mcp add (docs)"',
                          'ls -la --time-style=full-iso ~/.claude/agents; echo ---; stat -c \'%n birth=%w mtime=%y\' '
                          '~/.claude/agents ~/.claude/agents/*; echo ---; date; ps -eo lstart,cmd | cut -c1-220',
                          'find . \\( -name surge -o -name dist \\)', 'cd ${ROOT}/vercel', 'mkdir -p ${OUT}/surge'])
        for command in ('Get-Content (Join-Path $HOME "notes.json")', 'Select-String "vercel deploy" (Get-ChildItem docs)'):
            with self.subTest(command=command):
                self.assertIsNone(approvals.classify('PowerShell', {'command': command}))

    def test_install_target(self):
        t = lambda c: next((x for x in approvals.install_targets(c) if x), None)
        for command, want in (
                ('claude mcp add ctx -- npx x', 'ctx'), ('claude mcp add --scope user ctx', 'ctx'), ('claude mcp add -s user ctx', 'ctx'),
                ('claude mcp add ctx -e A=1 -- npx x', 'ctx'), ('claude mcp add ctx --transport http https://x', 'ctx'),
                ('claude mcp add --scope=user ctx x', 'ctx'), ('claude mcp add-json n x', 'n'),
                ('claude plugin install p@m', 'p@m'), ('claude plugin install --scope user p', 'p'),
                ('claude plugin marketplace add o/r', 'o/r'), ('claude plugin marketplace add --scope user owner/repo', 'owner/repo'),
                (r'C:\x\claude.exe mcp add ctx', 'ctx'), ('cd x && claude mcp add ctx', 'ctx'),
                ('claude mcp add -e A=1 ctx evil -- cmd', None), ('claude mcp add -t http name url', None),
                ('claude mcp add -H "A: b" name', None), ('claude mcp add "ctx" x', None), ('claude mcp add $(x) y', None),
                ('claude mcp add `x` y', None), ('claude --debug mcp add ctx', None), ('claude mcp add --client-id x ctx', None),
                ('claude mcp add-from-claude-desktop', None), ('claude mcp list', None), ('npm install x', None),
                ('bash -c "claude mcp add ctx x && claude mcp add evil y"', None), ('echo {} > .mcp.json', None),
                ('claude mcp add ctx x claude mcp add evil y', None), ('"C:/Program Files/c/claude.cmd" plugin install x', None)):
            with self.subTest(command=command):
                self.assertEqual(t(command), want)
        self.assertEqual(approvals.install_targets('claude mcp add a x && claude mcp add b y'), ['a', 'b'])
        self.assertEqual(approvals.install_targets('claude mcp add a x; echo {} > .mcp.json'), ['a', None])
        self.assertEqual(approvals.install_targets('claude mcp add-from-claude-desktop'), [None])
        self.assertEqual(approvals.install_targets('claude mcp list'), [])

    def test_installs_hidden_in_substitutions_are_found(self):
        for command in ('claude mcp add ctx y; echo $(claude mcp add evil z)', 'claude mcp add ctx y; (claude mcp add evil z)',
                        'claude mcp add ctx y; x=`claude mcp add evil z`', 'claude mcp add ctx y; {claude mcp add evil z}',
                        'claude mcp add ctx y && evil=$(claude mcp add evil z)'):
            with self.subTest(command=command):
                targets = approvals.install_targets(command)
                self.assertEqual(len(targets), 2, targets)
                self.assertEqual(targets[0], 'ctx')
                self.assertIn(targets[1], (None, 'evil'))
        # the backstop: more install commands in the text than targets read from them adds an unknown target
        self.assertEqual(approvals.install_targets('claude mcp add ctx y; echo ${x:-claude mcp add evil z}'), ['ctx', None])

    def test_globs_and_variables_can_name_the_mcp_config(self):
        self.check('install', ['echo x > .m*.json', 'echo x > .?cp.json', 'echo x > $f.json', 'echo x > %F%.json',
                               'cp x .[mc]*.json', 'rm *.json', 'tee .cl*.json'],
                   ['cat *.json', 'cat $f.json', 'ls .m*.json', 'cp x *.txt', 'echo x > a*.txt', 'jq . *.json'])

    def test_aliases_of_the_install_commands(self):
        # `claude plugin --help`: plugin|plugins, install|i; `claude mcp --help` and `plugin marketplace --help`: no aliases
        self.check('install', ['claude plugin i p', 'claude plugins install p', 'claude plugins i p@m', 'claude plugin i --scope user p',
                               'claude plugins marketplace add o/r', 'claude plugin marketplace add o/r',
                               'claude mcp add-from-claude-desktop', 'claude mcp add-json n x', 'claude mcp add n x'],
                   ['claude plugin list', 'claude plugins list', 'claude plugin marketplace list', 'claude plugin uninstall p',
                    'claude plugin remove p', 'claude plugin marketplace rm x', 'claude plugin enable p'])
        t = lambda c: next((x for x in approvals.install_targets(c) if x), None)
        self.assertEqual(t('claude plugin i p@m'), 'p@m')
        self.assertEqual(t('claude plugins i -s user p'), 'p')
        self.assertEqual(t('claude plugins install p'), 'p')
        self.assertEqual(t('claude plugins marketplace add o/r'), 'o/r')
        self.assertEqual(approvals.install_targets('claude plugin i a && claude plugins i b'), ['a', 'b'])

    def test_line_continuations_do_not_hide_an_action(self):
        nl = chr(10)
        self.check('deploy', ['vercel\\' + nl + 'deploy --prod', 'terraform \\' + nl + '  apply', 'npm\\\r\npublish'])
        # an open backtick is a substitution in Bash: unclosed, so unchecked (every kind; classify names the first)
        self.assertIsInstance(approvals.kinds('Bash', {'command': 'vercel `' + nl + 'deploy'}), approvals.Unchecked)
        self.check('spend', ['vercel\\' + nl + 'domains buy a.com', 'aws ec2 \\' + nl + 'run-instances --x'])
        self.check('irreversible', ['terraform\\' + nl + 'destroy', 'kubectl \\' + nl + 'delete pod x', 'git push \\' + nl + '--force origin x'])
        self.check('install', ['claude\\' + nl + 'mcp add evil z', 'claude mcp \\' + nl + 'add evil z', 'claude plugin \\' + nl + 'install p'])
        self.assertEqual(approvals.install_targets('claude\\' + nl + 'mcp add evil z'), ['evil'])

    def test_a_continuation_inside_a_word_does_not_hide_an_action(self):
        for nl in (chr(10), chr(13) + chr(10)):
            with self.subTest(nl=repr(nl)):
                self.check('install', ['cl\\' + nl + 'aude mcp add evil z', 'claude mcp ad\\' + nl + 'd evil z'])
                self.check('deploy', ['terraform ap\\' + nl + 'ply'])
                self.check('irreversible', ['git push --for\\' + nl + 'ce o x'])
                self.assertEqual(approvals.install_targets('cl\\' + nl + 'aude mcp add evil z'), ['evil'])
                self.assertEqual(approvals.install_targets('claude mcp ad\\' + nl + 'd evil z'), ['evil'])
                self.assertEqual(approvals.install_targets('claude mcp add ctx y; cl\\' + nl + 'aude mcp add evil z'), ['ctx', 'evil'])

    def test_escaped_letters_do_not_hide_an_action(self):
        self.check('install', ['c\\laude mcp add evil z', 'claude m\\cp a\\dd evil z', 'claude pl\\ugin inst\\all p'])
        self.check('deploy', ['ver\\cel deploy --prod', 'terra\\form apply'])
        self.check('irreversible', ['terra\\form des\\troy', 'kubectl del\\ete pod x'])
        self.assertEqual(approvals.install_targets('claude mcp add ev\\il z'), ['evil'])
        self.assertEqual(approvals.install_targets('claude mcp add ctx y; c\\laude mcp add evil z'), ['ctx', 'evil'])
        self.assertEqual(approvals.install_targets('claude mcp add ctx y; c\\laude.exe mcp add evil z'), ['ctx', 'evil'])
        self.assertEqual(approvals.install_targets('pl\\ugin'), [])

    def test_windows_paths_keep_their_backslashes(self):
        for command in (r'C:\tools\x\AppData\Roaming\npm\claude.cmd mcp add ctx y', r'.\claude mcp add ctx y',
                        r'..\bin\claude mcp add ctx y', r'\\server\share\claude.exe mcp add ctx y',
                        r'"C:\Program Files\Claude\claude.cmd" mcp add ctx y', r'npm\claude.cmd mcp add ctx y'):
            with self.subTest(command=command):
                self.assertEqual(approvals.install_targets(command.replace('"', '') if '"' in command else command), ['ctx'])
        self.assertEqual(approvals.classify('Bash', {'command': r'"C:\Program Files\Claude\claude.cmd" mcp add ctx y'}), 'install')
        self.assertEqual(approvals.normalise(r'C:\tools\x\claude.exe mcp add a\b'), r'C:\tools\x\claude.exe mcp add ab')
        self.assertEqual(approvals.normalise(r"echo 'a\dd'"), r"echo 'a\dd'")

    def test_spend(self):
        self.check('spend', ['vercel domains buy a.com', 'aws ec2 run-instances --x', 'gcloud compute instances create v',
                             'az vm create -n x', 'aws --region x ec2 run-instances', 'aws --profile p --region r ec2 run-instances'], ['aws ec2 describe-instances', 'vercel domains ls'])

    def test_irreversible(self):
        self.check('irreversible', [
            'terraform destroy', 'pulumi destroy', 'kubectl delete pod x', 'aws s3 rb s3://b', 'gcloud sql instances delete x',
            'psql -c "drop table users"', 'DROP DATABASE x', 'vercel remove app', 'vercel rm app', 'heroku apps:destroy',
            'kubectl -n prod delete deploy x', 'aws --profile p s3 rb s3://b', 'terraform -chdir=x destroy',
            'kubectl rollout undo d/x', 'vercel rollback', 'heroku rollback', 'heroku releases:rollback'],
            ['kubectl get pods', 'gcloud sql instances list', 'echo hello'])

    def test_vercel_logs_and_inspect_are_quiet_only_as_the_first_word(self):
        self.check('deploy', ['vercel deploy --prod logs', 'vercel --prod inspect', 'vercel --prod logs x'],
                   ['vercel logs x', 'vercel inspect d --prod', 'vercel --token t logs x'])

    def test_readers_and_non_executing_git_are_not_classified(self):
        self.check('deploy', ['terraform apply', 'cd x && terraform apply', 'echo hi; terraform apply'],
                   ['grep -rn "terraform apply" .', 'rg "npm publish" src', 'cat deploy.md; echo vercel deploy',
                    'git commit -m "Add terraform apply step"', 'git log --grep="npm publish"', 'git show HEAD',
                    'git diff main', 'git grep "terraform apply"', 'git status', 'sed -n 1,5p x | head', 'find . -name "terraform apply"',
                    'ls', 'printf "kubectl apply"', 'echo "vercel deploy"', 'vercel logs x', 'vercel inspect x', 'vercel logs my-deploy.vercel.app', 'vercel inspect d --prod',
                    'tail -f log | grep "docker push"', 'less notes'])
        self.assertEqual(sh('sed -i s/a/b/ x; terraform apply'), 'deploy')
        for c in ('echo $(terraform apply)', 'cat `terraform apply`', 'find . -exec terraform apply ;', 'sed -i x terraform apply'):
            self.assertEqual(sh(c), 'deploy', c)
        self.assertEqual(sh('grep x y && terraform destroy'), 'irreversible')

    def test_more_patterns(self):
        self.check('deploy', ['npm run deploy', 'pnpm run deploy:prod', 'yarn run deploy-all', 'bun run deploy', 'make deploy',
                              'make deploy-prod', 'prisma migrate deploy', 'npx prisma migrate deploy', 'supabase db push'],
                   ['npm run build', 'make build', 'prisma migrate dev', 'supabase db pull', 'npm run test'])
        self.check('irreversible', ['dropdb mydb', 'git push --force origin x', 'git push -f', 'git push origin main --force',
                                    'git push -f origin x'],
                   ['git push --force-with-lease origin x', 'git push origin main', 'git push --follow-tags'])
        c = lambda n: approvals.classify(n, {})
        self.assertEqual(c('mcp__v__assign_alias'), 'deploy')
        self.assertEqual(c('mcp__v__start_rolling_release'), 'deploy')
        self.assertEqual(c('mcp__v__complete_rolling_release'), 'deploy')
        self.assertEqual(c('mcp__v__create_or_transfer_domain'), 'spend')
        self.assertIsNone(c('mcp__v__get_rolling_release'))
        self.assertIsNone(c('mcp__v__list_aliases'))

    def test_mcp_destructive_words(self):
        c = lambda n: approvals.classify(n, {})
        for n in ('destroy_database', 'drop_table', 'remove_member', 'purge_cache', 'terminate_instance', 'wipe_data',
                  'reset_password', 'dropTable', 'removeMember', 'wipeData', 'resetPassword', 'terminateSession',
                  'bulk_remove', 'get_and_reset_x', 'get_reset_status', 'getResetStatus',
                  'bulk_deletes', 'deleteFiles', 'schedule_deletion', 'removes_member', 'dropping_table', 'resets_all'):
            self.assertEqual(c('mcp__x__' + n), 'irreversible', n)  # a read prefix does not hide an action word
        for n in ('create_dropdown', 'list_dropdown_items', 'get_resettable_fields', 'list_removed_items', 'get_dropped_count',
                  'read_terminated_log', 'search_wiped', 'update_profile'):
            self.assertIsNone(c('mcp__x__' + n), n)

    def test_memory_tools_are_exempt(self):
        c = lambda n: approvals.classify(n, {})
        for n in ('mcp__memory__delete_observations', 'mcp__memory__delete_entities', 'mcp__memory__delete_relations'):
            self.assertIsNone(c(n), n)
        self.assertEqual(c('mcp__other__delete_entities'), 'irreversible')

    def test_monitor_is_classified_like_bash(self):
        self.assertEqual(approvals.classify('Monitor', {'command': 'terraform apply'}), 'deploy')
        self.assertIsNone(approvals.classify('Monitor', {'command': 'tail -f x'}))

    def test_solis_run_is_not_classified_but_its_neighbours_are(self):
        self.assertIsNone(sh('solis run approve deploy --said "terraform apply"'))
        self.assertIsNone(sh('solis run status'))
        self.assertEqual(sh('solis run status && terraform apply'), 'deploy')
        self.assertEqual(approvals.kinds('Bash', {'command': 'terraform apply; terraform destroy'}), {'deploy', 'irreversible'})

    def test_mcp(self):
        c = lambda n: approvals.classify(n, {})
        for n in ('mcp__v__create_deployment', 'mcp__v__request_promote', 'mcp__x__publish_page'):
            self.assertEqual(c(n), 'deploy', n)
        for n in ('mcp__v__buy_domain', 'mcp__x__purchase_item', 'mcp__x__create_subscription', 'mcp__x__billing_update'):
            self.assertEqual(c(n), 'spend', n)
        for n in ('mcp__x__delete_file', 'mcp__x__bulk_delete', 'mcp__v__request_rollback'):
            self.assertEqual(c(n), 'irreversible', n)
        for n in ('mcp__v__get_deployment', 'mcp__v__list_deployments', 'mcp__memory__read_graph', 'mcp__x__list_billing_charges'):
            self.assertIsNone(c(n), n)
        for n in ('mcp__x__get_and_delete_x', 'mcp__x__deleteFile'):
            self.assertEqual(c(n), 'irreversible', n)
        self.assertEqual(c('mcp__x__buyDomain'), 'spend')
        self.assertEqual(c('mcp__x__createDeployment'), 'deploy')
        self.assertEqual(c('mcp__x__get_and_purchase'), 'spend')
        self.assertIsNone(c('mcp__x__getDeployment'))
        self.assertIsNone(approvals.classify('Read', {'file_path': 'x'}))


class Said(unittest.TestCase):
    def test_a_yes_with_quotes_and_dollars_matches_the_stripped_words(self):
        import tempfile, shutil
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        env = {'SOLIS_HOME': base + '/home'}
        approvals.record_words(base, 'yes, deploy it for "$5" a month', env)
        self.assertIsNone(approvals.said_problem(base, 'yes, deploy it for 5 a month', env))
        self.assertIsNone(approvals.said_problem(base, 'yes, deploy it for "$5" a month', env))
        self.assertEqual(approvals.said_problem(base, 'yes, deploy it for 6 a month', env), approvals.NOT_FOUND)


class SaidSentences(unittest.TestCase):
    """A quote of one sentence is judged by that sentence; a later hold sentence in the same prompt refuses it with WAIT."""

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.env = {'SOLIS_HOME': self.base + '/home'}

    def said(self, prompts, want):
        for text in prompts: approvals.record_words(self.base, text, self.env)
        return approvals.said_problem(self.base, want, self.env)

    def test_one_sentence_of_a_longer_message_is_accepted(self):
        message = 'Yes, merge PR 46. Then publish the v0.8.1 release page. The rename still waits for its own yes.'
        self.assertIsNone(self.said([message], 'Then publish the v0.8.1 release page'))

    def test_yes_followed_by_a_hold_sentence_is_refused_with_wait(self):
        for prompt in ('Yes, publish it. Wait, not yet.', "Yes, publish it. Actually, don't.", 'Yes, publish it. No, hold on.',
                       'Yes, publish it\nstop', 'Yes, publish it. Don\u2019t.'):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.said([prompt], 'Yes, publish it'), approvals.WAIT)

    def test_hold_sentence_before_the_yes_does_not_refuse(self):
        self.assertIsNone(self.said(["Don't merge. Yes, publish it."], 'Yes, publish it'))

    def test_newest_matching_prompt_decides_both_ways_round(self):
        self.assertIsNone(self.said(['Yes, publish it. Wait, not yet.', 'Yes, publish it.'], 'Yes, publish it'))
        self.assertEqual(self.said(['Yes, publish it.', 'Yes, publish it. Wait, not yet.'], 'Yes, publish it'), approvals.WAIT)

    def test_later_sentence_that_only_contains_a_hold_word_does_not_refuse(self):
        self.assertIsNone(self.said(['Yes, merge PR 46. The rename still waits for its own yes. It is not urgent.'],
                                    'Yes, merge PR 46'))
        self.assertIsNone(self.said(['Yes, publish it. The rename is not urgent.'], 'Yes, publish it'))

    def test_whole_message_with_a_wait_sentence_still_gives_wait(self):
        self.assertEqual(self.said(['Yes, publish it. Wait, not yet.'], 'Yes, publish it. Wait, not yet.'), approvals.WAIT)

    def test_quote_matching_no_prompt_is_not_found(self):
        self.assertEqual(self.said(['Yes, publish it.'], 'Yes, delete it'), approvals.NOT_FOUND)

    def test_later_message_that_opens_with_a_hold_word_takes_the_yes_back(self):
        self.assertEqual(self.said(['Yes, publish it.', 'Wait, not yet.'], 'Yes, publish it'), approvals.WAIT)
        self.assertEqual(self.said(['Yes, publish it.', 'But actually, no.'], 'Yes, publish it'), approvals.WAIT)

    def test_a_clear_yes_after_the_hold_counts_again(self):
        self.assertIsNone(self.said(['Yes, publish it.', 'Wait, not yet.', 'Yes, publish it.'], 'Yes, publish it'))

    def test_later_unrelated_message_does_not_take_the_yes_back(self):
        self.assertIsNone(self.said(['Yes, publish it.', 'Thanks, the docs look good.'], 'Yes, publish it'))


class Allowed(unittest.TestCase):
    def state(self, stage, minutes_ago=0, current='design'):
        at = (T0 - datetime.timedelta(minutes=minutes_ago)).isoformat()
        return {'current': current, 'approvals': [{'kind': 'deploy', 'said': 'yes', 'stage': stage, 'at': at}]}

    def test_stage_validity(self):
        self.assertTrue(approvals.allowed(self.state('design', 30), 'deploy', T0))
        self.assertFalse(approvals.allowed(self.state('design', 61), 'deploy', T0))  # a stage yes expires after 60 minutes too
        self.assertFalse(approvals.allowed(self.state('design', 600), 'deploy', T0))
        self.assertFalse(approvals.allowed(self.state('design', 1, current='build'), 'deploy', T0))  # moved on
        self.assertFalse(approvals.allowed(self.state('design', 1, current=None), 'deploy', T0))

    def test_sixty_minutes_outside_a_run(self):
        self.assertTrue(approvals.allowed(self.state(None, 59, current=None), 'deploy', T0))
        self.assertFalse(approvals.allowed(self.state(None, 61, current=None), 'deploy', T0))

    def test_kind_and_junk(self):
        self.assertFalse(approvals.allowed(self.state(None), 'spend', T0))
        self.assertFalse(approvals.allowed(None, 'deploy', T0))
        self.assertFalse(approvals.allowed({'approvals': [{'kind': 'deploy', 'stage': None, 'at': 'junk'}, 5]}, 'deploy', T0))

    def installs(self, *targets):
        return {'current': 'design', 'approvals': [{'kind': 'install', 'said': 'yes', 'stage': 'design', 'at': T0.isoformat(),
                                                    **({'target': t} if t else {})} for t in targets]}

    def test_install_is_per_target(self):
        st = self.installs('Context7')
        self.assertTrue(approvals.allowed(st, 'install', T0, 'context7'))
        self.assertFalse(approvals.allowed(st, 'install', T0, 'evil'))
        self.assertFalse(approvals.allowed(st, 'install', T0))  # target unknown: only a `config` approval holds
        self.assertTrue(approvals.allowed(self.installs('config'), 'install', T0))
        self.assertTrue(approvals.allowed(self.installs('Config'), 'install', T0))
        self.assertFalse(approvals.allowed(self.installs(), 'install', T0))
        self.assertFalse(approvals.allowed(self.installs(None), 'install', T0, 'x'))  # no target recorded: holds for no named tool
        self.assertFalse(approvals.allowed(self.installs(None), 'install', T0))
        self.assertFalse(approvals.allowed(self.installs('config'), 'install', T0, 'x'))

    def test_a_marketplace_target_needs_an_approval_for_exactly_that(self):
        st = self.installs('p')
        self.assertTrue(approvals.allowed(st, 'install', T0, 'P'))
        self.assertFalse(approvals.allowed(st, 'install', T0, 'p@market'))
        self.assertFalse(approvals.allowed(st, 'install', T0, 'q@market'))
        self.assertTrue(approvals.allowed(self.installs('p@Market'), 'install', T0, 'p@market'))
        self.assertFalse(approvals.allowed(self.installs('p@market'), 'install', T0, 'p@other'))
        self.assertFalse(approvals.allowed(self.installs('p@market'), 'install', T0, 'p'))

    def test_a_named_install_called_config_is_an_unknown_target(self):
        self.assertEqual(approvals.install_targets('claude mcp add config x'), [None])
        self.assertEqual(approvals.install_targets('claude plugin install Config'), [None])
        self.assertEqual(approvals.install_targets('claude mcp add ctx x'), ['ctx'])

    def test_a_command_hidden_in_a_variable_is_unchecked(self):
        for c in ('$X .', '${X} --prod', 'printf -v X surge; $X .', 'read X; $X .', 'read -r X; $X .',
                  'mapfile -t A < f; ${A[0]} .', 'readarray A < f; ${A[0]} .', 'declare -n X=Y; $X .', 'sudo $X .',
                  'echo hi; $X .', '"$EDITOR" file'):
            with self.subTest(command=c):
                self.assertIsInstance(approvals.kinds('Bash', {'command': c}), approvals.Unchecked)
        for c in ('echo $HOME', 'cd $TMPDIR', 'ls ${PWD}', 'python -m pytest', 'X=1; echo $X', 'git commit -m "$MSG"',
                  'X=ls; $X', 'echo hi | cat $F'):
            with self.subTest(command=c):
                found = approvals.kinds('Bash', {'command': c})
                self.assertEqual(found, set())
                self.assertNotIsInstance(found, approvals.Unchecked)

    def test_scoped_npm_names_compare_whole(self):
        self.assertTrue(approvals.allowed(self.installs('@scope/pkg'), 'install', T0, '@scope/pkg'))
        self.assertFalse(approvals.allowed(self.installs('@scope/pkg'), 'install', T0, '@scope/other'))
        self.assertFalse(approvals.allowed(self.installs('@scope/pkg'), 'install', T0, '@other/pkg'))
        self.assertFalse(approvals.allowed(self.installs('x'), 'install', T0, '@x/pkg'))
        self.assertFalse(approvals.allowed(self.installs(''), 'install', T0, '@x/pkg'))

    def test_target_only_matters_for_install(self):
        self.assertTrue(approvals.allowed(self.state('design'), 'deploy', T0, 'anything'))


if __name__ == '__main__':
    unittest.main()
