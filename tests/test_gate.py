import io, json, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine import gate, graph, run_cli, skill_install, state

ROOT = Path(__file__).resolve().parents[1]


def stage(produces=(), optional=(), slug='s1', phase='inception'):
    return graph.Stage(slug, phase, Path('x.md'), None, None, None, list(produces), list(optional), [], [], [], None, False)


class Gate(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project, self.lifecycle = base / 'my project', base / 'lifecycle'
        (self.lifecycle / 'templates').mkdir(parents=True)
        self.dir = self.project / '.solis' / 'inception' / 's1'
        self.dir.mkdir(parents=True)

    def put(self, name, text, ext='md', data=None):
        (self.dir / f'{name}.{ext}').write_bytes(data if data is not None else text.encode('utf-8'))

    def check(self, *names, optional=()):
        return gate.check(self.project, stage(names, optional), self.lifecycle)

    def test_missing_file(self):
        out = self.check('plan')
        self.assertEqual(len(out), 1)
        self.assertIn('.solis/inception/s1/plan.md', out[0])

    def test_blank_file(self):
        self.put('plan', ' \n\n')
        self.assertIn('empty', self.check('plan')[0])

    def test_placeholder_outside_code_fails_inside_code_passes(self):
        self.put('plan', 'ok\nTODO: later\n')
        self.assertIn('TODO', self.check('plan')[0])
        self.put('plan', 'ok\n```\nTODO fix\n```\nTODOS and xxxx are fine\n~~~\nTBD\n~~~\n')
        self.assertEqual(self.check('plan'), [])

    def test_unanswered_question(self):
        self.put('q-questions', 'Q1\n[Answer]:\n[Answer]: yes\nQ3\n[Answer]:\n\nnext words\nQ4\n[Answer]:\n')
        out = self.check('q-questions')
        self.assertEqual(len(out), 1)
        self.assertIn('2 questions', out[0])

    def test_blank_answer_before_next_question_is_not_an_answer(self):
        for nxt in ('## Question 2', 'Q2: scope?', '**Q2** scope', '- [ ] scope', '2. scope', '3) scope', 'Is it big?'):
            self.put('q-questions', f'## Question 1\nA) a\n[Answer]:\n\n{nxt}\n[Answer]: yes\n')
            self.assertEqual(len(self.check('q-questions')), 1, nxt)
        self.put('q-questions', '## Question 1\n[Answer]:\n\nUse Postgres.\n')
        self.assertEqual(self.check('q-questions'), [])

    def test_next_line_starting_with_q_word_is_an_answer(self):
        for nxt in ('Quick fix', 'Queue it'):
            self.put('q-questions', f'## Question 1\n[Answer]:\n{nxt}\n')
            self.assertEqual(self.check('q-questions'), [], nxt)
        for nxt in ('Q1 next', 'Q: next', '**Q2** next'):
            self.put('q-questions', f'## Question 1\n[Answer]:\n{nxt}\n')
            self.assertEqual(len(self.check('q-questions')), 1, nxt)

    def test_unclosed_fence_is_a_problem(self):
        self.put('plan', 'a\n```\nb\nTODO\n')
        out = self.check('plan')
        self.assertEqual(len(out), 1)
        self.assertIn('never closed', out[0])

    def test_fence_matching_rules(self):
        self.put('plan', 'a\n```\nx\n~~~\nTODO inside\n```\nb\n')
        self.assertEqual(self.check('plan'), [])
        self.put('plan', 'a\n````\n```\nTODO inside\n````\nTODO after\n')
        out = self.check('plan')
        self.assertEqual(len(out), 1)
        self.assertIn('TODO', out[0])
        self.put('plan', 'a\n    ```\nTODO here\n')  # indented 4: not a fence
        self.assertIn('TODO', self.check('plan')[0])

    def test_unreadable_template_is_a_problem(self):
        (self.lifecycle / 'templates' / 'plan.md').write_bytes(b'## A\n\xff\xfe\x80')
        self.put('plan', '## A\n')
        out = self.check('plan')
        self.assertEqual(len(out), 1)
        self.assertIn('templates', out[0])

    def test_required_sections_with_emoji_and_crlf(self):
        (self.lifecycle / 'templates' / 'plan.md').write_text('# Plan\n\n## Overview\n## Next Steps ##\n', encoding='utf-8')
        self.put('plan', '', data='# Plan\r\n\r\n## \U0001F4CC Overview\r\n\r\nx\r\n## next steps\r\n'.encode('utf-8'))
        self.assertEqual(self.check('plan'), [])
        self.put('plan', '# Plan\n## Overview\n')
        self.assertIn('Next Steps', self.check('plan')[0])

    def test_timestamp_is_any_content(self):
        (self.lifecycle / 'templates' / 'a-timestamp.md').write_text('## Heading\n', encoding='utf-8')
        self.put('a-timestamp', 'TODO 2026-12-03')
        self.assertEqual(self.check('a-timestamp'), [])

    def test_bad_json(self):
        self.put('traceability', '{nope', ext='json')
        self.assertIn('not valid JSON', self.check('traceability')[0])
        self.put('traceability', '{"a": 1}', ext='json')
        self.assertEqual(self.check('traceability'), [])

    def test_non_utf8_is_a_problem_not_a_crash(self):
        self.put('plan', '', data=b'\xff\xfe\x00bad \x80')
        self.assertIn('could not be read as text', self.check('plan')[0])

    def test_not_needed_line_passes_for_a_conditional_file(self):
        self.put('performance-requirements', 'Not needed: no performance target in this work\n')
        self.assertEqual(self.check('performance-requirements'), [])

    def test_optional_only_when_present(self):
        self.assertEqual(self.check(optional=('extra',)), [])
        self.put('extra', 'TODO')
        self.assertEqual(len(self.check(optional=('extra',))), 1)


class GeneratedSkills(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project, self.lifecycle = base / 'proj', base / 'lifecycle'
        self.project.mkdir()
        (self.lifecycle / 'templates').mkdir(parents=True)
        self.stage = graph.Stage(slug='skill-generation', phase='inception', path=Path('x'), lead=None, mode=None,
                                 reviewer=None, produces=['generated-skills'], optional_produces=[], consumes=[],
                                 requires_stage=[], scopes=[], execution=None, summary_confirmation=False)
        self.report = self.project / '.solis' / 'inception' / 'skill-generation' / 'generated-skills.md'

    def draft(self, name='solis-testing', body='- rule one'):
        p = self.project / skill_install.drafts_rel(self.project) / name / 'SKILL.md'
        p.parent.mkdir(parents=True, exist_ok=True)
        text = (f'---\nname: {name}\ndescription: Rules for {name}\n---\n<!-- solis-skill: generated by /solis:setup-project on 2026-12-05; edit freely, rerun keeps your edits -->\n'
                f'# {name}\n\n{body}\n\n## Sources\n\n- https://example.org (read 2026-12-05)\n')
        p.write_bytes(text.encode('utf-8'))

    def check(self):
        return gate.check(self.project, self.stage, self.lifecycle)

    def write_report(self, body):
        self.report.parent.mkdir(parents=True, exist_ok=True)
        self.report.write_bytes(('\n'.join(body) + '\n').encode('utf-8'))

    def skills_report(self, answer, *entries):
        self.write_report([f'answer: {answer}', '', '# Generated Skills', '', '## Skills', '', *entries])

    def test_report_from_install_passes(self):
        self.draft()
        skill_install.install(self.project, 'yes')
        self.assertEqual(self.check(), [])

    def test_no_answer_with_none_passes(self):
        skill_install.install(self.project, 'no')
        self.assertEqual(self.check(), [])

    def test_written_file_deleted_is_a_problem(self):
        self.draft()
        skill_install.install(self.project, 'yes')
        (self.project / '.claude/skills/solis-testing/SKILL.md').unlink()
        out = self.check()
        self.assertTrue(any('.claude/skills/solis-testing/SKILL.md' in p for p in out), out)

    def test_written_file_without_marker_is_a_problem(self):
        self.draft()
        skill_install.install(self.project, 'yes')
        f = self.project / '.claude/skills/solis-testing/SKILL.md'
        f.write_text(f.read_text(encoding='utf-8').replace(skill_install.MARKER, '<!-- x'), encoding='utf-8')
        out = self.check()
        self.assertTrue(any('marker' in p for p in out), out)

    def test_yes_with_only_none_is_a_problem(self):
        self.skills_report('yes', '- none')
        self.assertTrue(self.check(), 'answer yes with only "- none" must fail')

    def test_missing_answer_line_is_a_problem(self):
        self.write_report(['# Generated Skills', '', '## Skills', '', '- none'])
        out = self.check()
        self.assertTrue(any('answer' in p for p in out), out)

    def test_path_outside_skills_folder_is_a_problem(self):
        self.skills_report('yes', '- ../x/SKILL.md (written)')
        out = self.check()
        self.assertTrue(any('../x/SKILL.md' in p for p in out), out)

    def test_kept_file_must_exist(self):
        self.skills_report('yes', '- .claude/skills/solis-gone/SKILL.md (kept)')
        out = self.check()
        self.assertTrue(any('solis-gone' in p for p in out), out)

    def test_skill_deleted_then_not_recreated_passes(self):
        self.draft()
        skill_install.install(self.project, 'yes')
        (self.project / '.claude/skills/solis-testing/SKILL.md').unlink()
        self.draft()  # install clears the drafts, so the next run drafts again
        skill_install.install(self.project, 'yes')
        self.assertIn('(not recreated)', self.report.read_text(encoding='utf-8'))
        self.assertEqual(self.check(), [])

    def test_no_longer_generated_with_file_gone_passes(self):
        self.draft()
        skill_install.install(self.project, 'yes')
        self.skills_report('yes', '- .claude/skills/solis-old/SKILL.md (no longer generated)',
                           '- .claude/skills/solis-testing/SKILL.md (written)')
        self.assertEqual(self.check(), [])


class Done(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project = base / 'my project'
        self.project.mkdir()
        self.home = base / 'home'
        self.home.mkdir()
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project), 'SOLIS_HOME': str(self.home)}
        self.run_('start', '--work-type', 'bugfix', '--request', 'x', '--without-setup')

    def run_(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run_cli.main(list(argv), env=self.env)
        return code, out.getvalue() + err.getvalue()

    def activate(self, slug):
        run = state.load(self.project)
        for s in run['stages']:
            s['status'] = 'active' if s['slug'] == slug else s['status']
        run['current'] = slug
        run['nudges'] = 2
        state.save(self.project, run)

    def test_done_refuses_non_active(self):
        code, out = self.run_('done', 'workspace-scaffold')
        self.assertEqual(code, 1)
        self.assertIn('pending', out)
        self.assertEqual(self.run_('done', 'nope')[0], 2)

    def test_done_passes_and_does_not_finish_the_run(self):
        self.activate('workspace-scaffold')
        code, _ = self.run_('done', 'workspace-scaffold')
        run = state.load(self.project)
        self.assertEqual((code, run['nudges'], run['status']), (0, 0, 'running'))
        self.assertEqual(run['stages'][0]['status'], 'done')

    def test_done_clears_stuck_so_the_run_goes_on(self):
        self.activate('workspace-scaffold')
        run = state.load(self.project)
        run['status'] = 'stuck'
        state.save(self.project, run)
        self.assertEqual(self.run_('done', 'workspace-scaffold')[0], 0)
        self.assertEqual(state.load(self.project)['status'], 'running')
        self.assertEqual(self.run_('next')[0], 0)

    def test_done_strict_waits(self):
        (self.home / 'profile.json').write_text(json.dumps({'approvals': 'strict'}), encoding='utf-8')
        self.activate('workspace-scaffold')
        code, out = self.run_('done', 'workspace-scaffold')
        run = state.load(self.project)
        self.assertEqual((code, run['status']), (0, 'waiting'))
        self.assertEqual(run['waiting_for'], 'Stage workspace-scaffold is done. Say continue to go on, or tell me what to change.')
        self.assertIn('waiting', out)

    def test_done_failure_changes_nothing(self):
        self.activate('requirements-analysis')
        before = state.path(self.project).read_bytes()
        code, out = self.run_('done', 'requirements-analysis')
        self.assertEqual(code, 1)
        self.assertIn('requirements.md is missing', out)
        self.assertEqual(state.path(self.project).read_bytes(), before)


HOSTING_OK = """# Hosting decision

## Options

### Alpha host
Price: $5 per month
Source: https://alpha.example/pricing (checked 2026-12-04)

### Beta host
Price: free for small apps
Source: https://beta.example/pricing (checked 2026-12-04)

Recommended: Alpha host, because it has the least setup.
"""


class DeployRules(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project, self.lifecycle = base / 'proj', base / 'lifecycle'
        self.project.mkdir()
        (self.lifecycle / 'templates').mkdir(parents=True)
        self.stage = graph.Stage(slug='go-live', phase='deploy', path=Path('x'), lead=None, mode=None,
                                 reviewer=None, produces=['go-live-log'], optional_produces=[], consumes=[],
                                 requires_stage=[], scopes=[], execution=None, summary_confirmation=False)

    def test_hosting_decision_ok(self):
        self.assertEqual(gate.hosting_decision_problems(HOSTING_OK), [])

    def test_hosting_decision_needs_two_options(self):
        one = HOSTING_OK.split('### Beta host')[0] + 'Recommended: Alpha host.\n'
        out = gate.hosting_decision_problems(one)
        self.assertTrue(any('two options' in p for p in out), out)

    def test_hosting_decision_option_missing_source(self):
        text = HOSTING_OK.replace('Source: https://beta.example/pricing (checked 2026-12-04)', 'Source: beta pricing page (checked 2026-12-04)')
        out = gate.hosting_decision_problems(text)
        self.assertEqual(len(out), 1)
        self.assertIn('Beta host', out[0])

    def test_hosting_decision_free_counts_as_price(self):
        self.assertEqual(gate.hosting_decision_problems(HOSTING_OK.replace('free for small apps', '5 USD per month')), [])
        self.assertIn('Beta host', ' '.join(gate.hosting_decision_problems(HOSTING_OK.replace('free for small apps', 'nothing'))))

    def test_hosting_decision_price_word_boundary(self):
        out = gate.hosting_decision_problems(HOSTING_OK.replace('free for small apps', 'freedom plan'))
        self.assertTrue(any('Beta host' in p for p in out), out)
        self.assertEqual(gate.hosting_decision_problems(HOSTING_OK.replace('free for small apps', 'Free tier')), [])

    def test_hosting_decision_needs_one_recommendation(self):
        none = HOSTING_OK.replace('Recommended: Alpha host, because it has the least setup.\n', '')
        twice = HOSTING_OK + 'Recommended: Beta host.\n'
        out = gate.hosting_decision_problems(none)
        self.assertTrue(any('Recommended:' in p and '(it has 0)' in p for p in out), out)
        out = gate.hosting_decision_problems(twice)
        self.assertTrue(any('Recommended:' in p and '(it has 2)' in p for p in out), out)

    def test_hosting_decision_last_option_cannot_borrow_recommendation_links(self):
        text = (HOSTING_OK.replace('Source: https://beta.example/pricing (checked 2026-12-04)', '')
                .replace('Recommended: Alpha host, because it has the least setup.',
                         'Recommended: Alpha host, see https://alpha.example/pricing (2026-12-04).'))
        out = gate.hosting_decision_problems(text)
        self.assertTrue(any('Beta host has no source link' in p for p in out), out)
        self.assertTrue(any('Beta host has no date' in p for p in out), out)

    def test_hosting_decision_empty_heading_uses_position(self):
        text = HOSTING_OK.replace('### Beta host', '### ').replace('Price: free for small apps\n', '')
        out = gate.hosting_decision_problems(text)
        self.assertTrue(any(p.startswith('Option 2 has no price line') for p in out), out)

    def test_env_example_key_hidden_in_comment_flagged(self):
        out = self.env_problems('API_KEY=   # sk-' + 'a' * 24 + '\n')
        self.assertEqual(len(out), 1, out)

    def test_hosting_decision_bare_heading_counts_as_option(self):
        text = HOSTING_OK.replace('### Beta host', '###').replace('Price: free for small apps\n', '')
        out = gate.hosting_decision_problems(text)
        self.assertTrue(any(p.startswith('Option 2 has no price line') for p in out), out)

    def test_go_live_log_ok(self):
        text = 'Live at https://app.example.com\nSmoke check: 200\n'
        self.assertEqual(gate.go_live_log_problems(text), [])
        self.assertEqual(gate.go_live_log_problems('Live at https://app.example.com\nSmoke check: failed\n'), [])

    def test_go_live_log_needs_smoke_line(self):
        out = gate.go_live_log_problems('Live at https://app.example.com\n')
        self.assertEqual(len(out), 1)
        self.assertIn('Smoke check', out[0])

    def test_env_example_required_when_app_reads_env(self):
        (self.project / 'app.js').write_text('const k = process.env.API_KEY;\n', encoding='utf-8')
        (self.project / 'DEPLOY.md').write_text('# Deploy\n', encoding='utf-8')
        out = gate.deploy_ready_problems(self.project)
        self.assertEqual(out, ['The app reads settings from the environment, so .env.example must list them.'])

    def test_env_example_with_real_key_fails(self):
        (self.project / 'DEPLOY.md').write_text('# Deploy\n', encoding='utf-8')
        (self.project / '.env.example').write_text('# settings\nAPI_KEY=' + 'sk-' + 'a' * 24 + '\n'
                                                   'TOKEN=' + 'ghp_' + 'A' * 36 + '\n', encoding='utf-8')
        out = gate.deploy_ready_problems(self.project)
        self.assertEqual(out, ['.env.example line 2 holds what looks like a real value; use a placeholder.',
                               '.env.example line 3 holds what looks like a real value; use a placeholder.'])

    def test_env_example_placeholders_pass(self):
        (self.project / 'DEPLOY.md').write_text('# Deploy\n', encoding='utf-8')
        (self.project / '.env.example').write_text('A=\nB=<your key>\nC=your-token\n', encoding='utf-8')
        self.assertEqual(gate.deploy_ready_problems(self.project), [])

    def env_problems(self, text):
        (self.project / 'DEPLOY.md').write_text('# Deploy\n', encoding='utf-8')
        (self.project / '.env.example').write_text(text, encoding='utf-8')
        return gate.deploy_ready_problems(self.project)

    def test_env_example_bom_real_key_flagged(self):
        self.assertEqual(self.env_problems('\ufeffAPI_KEY=' + 'sk-' + 'a' * 24 + '\n'),
                         ['.env.example line 1 holds what looks like a real value; use a placeholder.'])

    def test_env_example_export_and_spaces_flagged(self):
        out = self.env_problems('export KEY=' + 'sk-' + 'a' * 24 + '\nKEY2 = ' + 'ghp_' + 'A' * 36 + '\n')
        self.assertEqual([p.split(' holds')[0] for p in out], ['.env.example line 1', '.env.example line 2'])

    def test_env_example_inline_comments(self):
        self.assertEqual(self.env_problems('A=   # where to get it\nB=<your key>  # note\n'), [])
        self.assertEqual(len(self.env_problems('C=' + 'sk-' + 'a' * 24 + '  # secret\n')), 1)

    def test_a_long_words_only_placeholder_is_not_a_key(self):
        self.assertEqual(self.env_problems('STRIPE_SECRET_KEY=your-stripe-secret-key-from-the-dashboard-page\n'), [])

    def test_env_example_secret_shapes_inside_placeholders_flagged(self):
        out = self.env_problems('B=<xoxb-' + 'a' * 12 + '>\nC=your-' + 'A' * 45 + '\nK=<-----BEGIN ' + 'PRIVATE KEY----->\n')
        self.assertEqual([p.split(' holds')[0] for p in out],
                         ['.env.example line 1', '.env.example line 2', '.env.example line 3'])

    def test_deploy_md_required(self):
        out = gate.deploy_ready_problems(self.project)
        self.assertEqual(out, ['DEPLOY.md is missing.'])

    def test_check_runs_deploy_rules(self):
        d = self.project / '.solis' / 'deploy' / 'go-live'
        d.mkdir(parents=True)
        (d / 'go-live-log.md').write_text('Live at https://app.example.com\n', encoding='utf-8')
        out = gate.check(self.project, self.stage, self.lifecycle)
        self.assertTrue(any('Smoke check' in p for p in out), out)


class PracticesReviews(unittest.TestCase):
    """practices-discovery needs one contribution file from each support agent before the stage is done."""
    ROLES = ('tester', 'implementer', 'devsecops')

    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.project = base / 'my project'
        self.project.mkdir()
        self.stage = graph.load_stages(ROOT / 'lifecycle')['practices-discovery']
        self.dir = self.project / '.solis' / 'inception' / 'practices-discovery'
        (self.dir / 'contributions').mkdir(parents=True)
        sections = ['Way of Working', 'Walking Skeleton', 'Testing Posture', 'Deployment', 'Code Style']
        (self.dir / 'team-practices.md').write_text(''.join(f'## {s}\n\nAgreed.\n\n' for s in sections), encoding='utf-8')
        (self.dir / 'discovered-rules.md').write_text('## Mandated\n\nNone.\n\n## Forbidden\n\nNone.\n', encoding='utf-8')
        (self.dir / 'evidence.md').write_text('Inspected the repository.\n', encoding='utf-8')
        (self.dir / 'practices-discovery-timestamp.md').write_text('Discovered: 2026-12-19T10:00:00+00:00\n', encoding='utf-8')

    def contribute(self, role):
        (self.dir / 'contributions' / f'{role}.md').write_text(
            f'**Role:** {role}\n\n## Contribution\n\nChecked.\n\n## Positions\n\nAgree.\n', encoding='utf-8')

    def test_refuses_the_stage_without_the_support_reviews(self):
        out = gate.check(self.project, self.stage, ROOT / 'lifecycle')
        for role in self.ROLES:
            self.assertIn(f'.solis/inception/practices-discovery/contributions/{role}.md is missing.', out)

    def test_refuses_when_only_some_reviews_exist(self):
        self.contribute('tester')
        out = gate.check(self.project, self.stage, ROOT / 'lifecycle')
        self.assertEqual(len(out), 2, out)

    def test_passes_with_all_three_reviews(self):
        for role in self.ROLES:
            self.contribute(role)
        self.assertEqual(gate.check(self.project, self.stage, ROOT / 'lifecycle'), [])


if __name__ == '__main__':
    unittest.main()
