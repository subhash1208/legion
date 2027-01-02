"""The onboarding and settings skills: frontmatter is right, and every `solis ...` command they name exists."""
import io, re, unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

from installer import solis_cli, profile

ROOT = Path(__file__).resolve().parents[1]
SETUP_QUESTION = ("This project isn't set up yet. Want me to do that first? It gives me best-practice rules for the tools "
                  "this project uses, so the code follows them. Yes: I set it up, then do what you asked. "
                  "No: I start on your request now.")


class SkillsFormat(unittest.TestCase):
    def read(self, name):
        text = (ROOT / 'skills' / name / 'SKILL.md').read_text(encoding='utf-8')
        m = re.match(r'---\n(.*?)\n---\n', text, re.S)
        self.assertTrue(m, name)
        self.assertIn(f'name: {name}\n', m.group(1) + '\n')
        self.assertRegex(m.group(1), r'description: ".{40,}"')
        self.assertNotIn('disable-model-invocation: true', m.group(1))  # the session nudge asks Claude to run it
        return text

    def test_commands_exist(self):
        for name in ('start', 'settings', 'setup-project', 'deploy'):
            text = self.read(name)
            subs = set(re.findall(r'`solis (\w+)', text))
            self.assertTrue(subs, name)
            for sub in subs:
                with self.subTest(skill=name, sub=sub), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(solis_cli.main([sub, '--help'], env={}), 0)
            for field in re.findall(r'`solis profile set ([a-z_]+)=', text) + re.findall(r' ([a-z_]+)=\S', text):
                with self.subTest(skill=name, field=field):
                    self.assertIn(field, profile.FIELDS)

    def test_setup_subcommands_exist(self):
        for name in ('run', 'start', 'settings', 'setup-project', 'explain'):
            for sub in set(re.findall(r'`solis setup (\w[\w-]*)', self.read(name))):
                with self.subTest(skill=name, sub=sub), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(solis_cli.main(['setup', sub, '--help'], env={}), 0)

    def test_setup_project_and_explain(self):
        text = self.read('setup-project')
        for s in ('`solis run status`', 'stop if a run is active', '`solis run start --work-type setup --request "Set up this project"`',
                  'follow `/solis:run`', '`/solis:explain`'):
            self.assertIn(s, text)
        text = self.read('explain')
        for s in ('short sentences', 'What this means for you:', 'what something means'):
            self.assertIn(s, text)

    def test_run_offers_setup_before_the_composer(self):
        text = self.read('run')
        step = text[text.find('## 1.'):text.find('## 2.')]
        for s in (SETUP_QUESTION, '`solis setup status --json`', '`set_up` is false', '`--without-setup`',
                  '--then "<the user', '`/solis:setup-project`', '`then_request`', 'the next run asks again'):
            self.assertIn(s, step)
        self.assertTrue('except `setup`' in step or 'picks `setup`' in step)
        self.assertLess(step.find('`solis setup status --json`'), step.find('solis-composer'))
        self.assertNotIn('has_code', step)
        self.assertNotIn('declined', step)
        self.assertNotIn('offered', step)
        self.assertNotIn('solis setup decline', text)

    def test_deploy_offers_setup_before_its_run(self):
        text = self.read('deploy')
        for s in ('`solis setup status --json`', '`--without-setup`', '`/solis:setup-project`', '`/solis:run`'):
            self.assertIn(s, text)
        self.assertTrue(SETUP_QUESTION in text or 'question in `/solis:run` step 1' in text)
        self.assertLess(text.find('`solis setup status --json`'), text.find('`solis run start --work-type deploy'))
        self.assertNotIn('has_code', text)
        self.assertNotIn('declined', text)

    def test_no_text_offers_a_setup_decline(self):
        files = [*ROOT.glob('skills/**/*.md'), *ROOT.glob('lifecycle/**/*.md'), *ROOT.glob('docs/**/*.md'),
                 *ROOT.glob('rules/*.md'), ROOT / 'README.md']
        for path in files:
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                self.assertNotIn('solis setup decline', path.read_text(encoding='utf-8'))

    def test_deploy_skill(self):
        text = self.read('deploy')
        for s in ('`solis run status`', '`solis run start --work-type deploy', '`/solis:run`', '`/solis:explain`'):
            self.assertIn(s, text)
        self.assertNotIn('solis run approve', text)  # the stages own approvals
        self.assertIn('nothing goes live without their yes', text)
        self.assertLess(text.find('nothing goes live without their yes'), text.find('2. Otherwise'))
        self.assertIn('never ask for keys or passwords; the user runs login commands themselves', text)

    def test_run_summary_mentions_live_url_and_deploy(self):
        text = self.read('run')
        self.assertIn('## 8.', text)
        summary = text[text.find('## 8.'):]
        self.assertIn('`solis deploy status`', summary)
        self.assertIn('--json', summary)
        self.assertIn('declined_this_run', summary)
        self.assertIn('ready_only', summary)
        self.assertIn('DEPLOY.md', summary)
        self.assertIn('`/solis:deploy`', summary)

    def test_setup_project_leaves_install_to_its_stage(self):
        self.assertNotIn('install-skills', self.read('setup-project'))

    def test_run_and_start_point_unsure_users_to_explain(self):
        for name in ('run', 'start'):
            text = self.read(name)
            self.assertIn('/solis:explain', text, name)
            self.assertRegex(text, r'unsure.*/solis:explain|/solis:explain.*unsure', name)

    def test_run_offer_resumes_the_original_request(self):
        self.assertIn('start the original run at once, without asking again', self.read('run'))
        self.assertIn('`then_request`', self.read('setup-project'))

    def test_start_offers_setup(self):
        text = self.read('start')
        self.assertIn('/solis:setup-project', text[text.find('project folder'):])

    def test_core_names_project_skills(self):
        core = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')
        for s in ("Before writing or changing code, follow the project's `solis-*` skills in `.claude/skills/` that match the files: "
                  "house style wins for style, safety rules win for safety. Change only code the task needs.",
                  "When the user corrects how code is written and it conflicts with a `solis-*` skill, change the code and update "
                  "that skill's rule in the same change, and say so in one line."):
            self.assertIn(s, core)

    def test_roles_fall_back_to_plugin_agents(self):
        core = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')
        self.assertIn('Use `solis:<role>` only if `solis-<role>` is not listed; if neither is, stop and report.', core)
        self.assertIn('If a `solis-<role>` agent is not listed, dispatch `solis:<role>` instead', self.read('run'))

    def test_plan_falls_back_to_plugin_agents(self):
        text = self.read('plan')
        self.assertIn('If `solis-<role>` is not listed, use `solis:<role>`.', text)
        self.assertNotIn('built-in or plugin agents', text)  # the old rule forbade every plugin agent

    def test_start_follows_the_spec_order(self):
        text = self.read('start')
        steps = ["Hi, I'm ***", 'And what should I call you?', 'user_name=', 'Pro or Max',
                 '`solis machine`', '`solis security`', 'only where I truly need you', 'long tasks',
                 'project folder']
        positions = [text.find(s) for s in steps]
        self.assertNotIn(-1, positions, dict(zip(steps, positions)))
        self.assertEqual(positions, sorted(positions))
        for field in ('agent_name', 'user_name', 'address', 'plan', 'lite', 'security', 'approvals', 'project'):
            self.assertIn(field, text.split('solis-memory-updater')[1])  # every answer goes to memory too

    def test_start_credits_the_designer(self):
        text = self.read('start')
        for s in ('Subhash Medaka, calls his agent Hex', 'Solis was designed by Subhash Medaka'):
            self.assertIn(s, text)

    def test_run_conductor_skill(self):
        text = self.read('run')
        subs = set(re.findall(r'`solis run (\w[\w-]*)', text))
        for sub in ('start', 'work-types', 'next', 'done', 'skip', 'wait', 'continue', 'reopen', 'approve', 'status'):
            self.assertIn(sub, subs)
        for sub in subs:
            with self.subTest(sub=sub), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(solis_cli.main(['run', sub, '--help'], env={}), 0)
        for s in ('solis-composer', '`solis run wait', '`solis run approve', 'plugin_root'):
            self.assertIn(s, text)
        for s in ('`solis run reopen', 'Quote them exactly', 'never dispatches other agents', 'reviewer_max_iterations',
                  '`deploy`, `spend` and `irreversible`', 'run `solis run status`', 'without the `solis-` prefix'):
            self.assertIn(s, text)
        for proto in re.findall(r'lifecycle/protocols/([\w-]+\.md)', text):
            self.assertTrue((ROOT / 'lifecycle' / 'protocols' / proto).exists(), proto)
        self.assertIn('/solis:run', (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8'))

    def test_plain_questions_rule(self):
        core = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')
        rule = 'at most two sentences on where things are, then the question, then what yes and what no will do'
        self.assertIn(rule, core)
        self.assertIn(rule, self.read('run'))

    def test_run_skill_never_skips_the_engine(self):
        self.assertIn('Never make the change directly', self.read('run'))
        self.assertIn('/solis:run`, it always goes through the engine', (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8'))

    def test_core_offers_a_run_and_waits_for_yes(self):
        core = (ROOT / 'rules' / 'core.md').read_text(encoding='utf-8')
        for s in ('offer once', 'Start the run only after the user says yes', 'do not ask again'):
            self.assertIn(s, core)


if __name__ == '__main__':
    unittest.main()
