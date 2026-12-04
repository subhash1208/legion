import datetime, unittest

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

    def test_deploy(self):
        self.check('deploy', [
            'vercel deploy', 'vercel --prod', 'netlify deploy --prod', 'flyctl deploy', 'fly deploy', 'railway up',
            'heroku releases', 'git push heroku main', 'gcloud run deploy x', 'cdk deploy', 'sam deploy', 'sls deploy',
            'serverless deploy', 'aws cloudformation create-stack --x', 'terraform apply', 'pulumi up',
            'kubectl apply -f x.yaml', 'kubectl rollout restart deploy/x', 'kubectl set image d/x c=i', 'helm upgrade a b',
            'wrangler publish', 'firebase deploy', 'az webapp up', 'docker push img', 'npm publish', 'pnpm publish',
            'yarn publish', 'twine upload dist/*', 'cargo publish', 'gh release create v1', 'TERRAFORM APPLY',
            'ter"raform ap\\ply"', 'cd x && npm publish', 'terraform -chdir=infra apply', 'helm --kube-context c upgrade a b',
            'docker --context c push i', 'git -C x push heroku main', 'kubectl -n prod rollout restart d/x',
            'kubectl --namespace=p apply -f x'],
            ['npm run publish-docs', 'kubectl get pods', 'terraform plan', 'vercel list', 'docker build .',
             'git push origin main', 'aws s3 ls'])

    def test_install(self):
        self.check('install', ['claude mcp add ctx -- npx x', 'claude mcp add --scope user ctx', "claude mcp add-json n '{}'",
                               'claude plugin install p@m', 'claude plugin marketplace add o/r'],
                   ['pip install x', 'npm install', 'npx x', 'claude mcp list', 'claude plugin list', 'uv pip install x'])
        c = lambda n: approvals.classify(n, {})
        for n in ('mcp__x__install_plugin', 'mcp__x__add_mcp_server', 'mcp__x__installPackage', 'mcp__x__get_install_status'):
            self.assertEqual(c(n), 'install', n)
        self.assertIsNone(c('mcp__x__list_installed_plugins'))
        self.check('install', ['claude.exe mcp add x', 'claude.cmd plugin install p', 'npx @anthropic-ai/claude-code mcp add x',
                               'claude-code mcp add x'], [])

    def test_install_by_editing_mcp_json(self):
        f = lambda tool, path: approvals.kinds(tool, {'notebook_path' if tool == 'NotebookEdit' else 'file_path': path})
        for tool, path in (('Write', '.mcp.json'), ('Edit', 'C:\\proj\\.mcp.json'), ('Write', '~/.claude.json'),
                           ('MultiEdit', '/x/.MCP.json'), ('NotebookEdit', 'D:/p/.claude.json')):
            with self.subTest(tool=tool, path=path):
                self.assertEqual(f(tool, path), {'install'})
        for tool, path in (('Write', 'mcp.json'), ('Write', '.mcp.json.bak'), ('Write', 'README.md')):
            with self.subTest(tool=tool, path=path):
                self.assertEqual(f(tool, path), set())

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

    def test_legion_run_is_not_classified_but_its_neighbours_are(self):
        self.assertIsNone(sh('legion run approve deploy --said "terraform apply"'))
        self.assertIsNone(sh('legion run status'))
        self.assertEqual(sh('legion run status && terraform apply'), 'deploy')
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


class Allowed(unittest.TestCase):
    def state(self, stage, minutes_ago=0, current='design'):
        at = (T0 - datetime.timedelta(minutes=minutes_ago)).isoformat()
        return {'current': current, 'approvals': [{'kind': 'deploy', 'said': 'yes', 'stage': stage, 'at': at}]}

    def test_stage_validity(self):
        self.assertTrue(approvals.allowed(self.state('design', 600), 'deploy', T0))  # same stage, however old
        self.assertFalse(approvals.allowed(self.state('design', 1, current='build'), 'deploy', T0))  # moved on
        self.assertFalse(approvals.allowed(self.state('design', 1, current=None), 'deploy', T0))

    def test_sixty_minutes_outside_a_run(self):
        self.assertTrue(approvals.allowed(self.state(None, 59, current=None), 'deploy', T0))
        self.assertFalse(approvals.allowed(self.state(None, 61, current=None), 'deploy', T0))

    def test_kind_and_junk(self):
        self.assertFalse(approvals.allowed(self.state(None), 'spend', T0))
        self.assertFalse(approvals.allowed(None, 'deploy', T0))
        self.assertFalse(approvals.allowed({'approvals': [{'kind': 'deploy', 'stage': None, 'at': 'junk'}, 5]}, 'deploy', T0))


if __name__ == '__main__':
    unittest.main()
