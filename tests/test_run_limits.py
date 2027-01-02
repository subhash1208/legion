import io, json, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from engine import run_cli, state
from tests.tmpdir import TempDir

LIMIT_LINE = 'The review limit for code-generation is used up (2 rounds)'


class RunLimits(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.fresh_project('my project')

    def tearDown(self):
        self.tmp.cleanup()

    def fresh_project(self, name):
        self.project = Path(self.tmp.name) / name
        self.project.mkdir()
        self.env = {'CLAUDE_PROJECT_DIR': str(self.project)}

    def run_(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run_cli.main(list(argv), env=self.env)
        return code, out.getvalue()

    def start(self, wt='express'):
        self.assertEqual(self.run_('start', '--work-type', wt, '--request', 'a small notes page', '--without-setup')[0], 0)

    def edit(self, fn):
        run = state.load(self.project)
        fn(run)
        state.save(self.project, run)

    def stage(self, slug):
        return next(s for s in state.load(self.project)['stages'] if s['slug'] == slug)

    def statuses(self):
        return {s['slug']: s['status'] for s in state.load(self.project)['stages']}

    def set_status(self, slug, status):
        self.edit(lambda run: next(s for s in run['stages'] if s['slug'] == slug).update(status=status))

    def make_active(self, slug):
        def fn(run):
            for s in run['stages']:
                if s['status'] == 'active':
                    s['status'] = 'pending'
            next(s for s in run['stages'] if s['slug'] == slug)['status'] = 'active'
            run['current'] = slug
        self.edit(fn)

    def finish_before(self, slug):
        def fn(run):
            slugs = [s['slug'] for s in run['stages']]
            for s in run['stages'][:slugs.index(slug)]:
                s['status'] = 'done'
        self.edit(fn)

    def send_back_three_times(self):
        self.start()
        for i in range(3):
            self.set_status('code-generation', 'done')
            self.assertEqual(self.run_('reopen', 'code-generation', '--reason', f'round {i + 1}')[0], 0)
        self.set_status('code-generation', 'done')

    def ask_after_three(self):
        self.send_back_three_times()
        self.assertEqual(self.run_('reopen', 'code-generation', '--reason', 'round 4')[0], 1)

    def test_skip_several_stages_marks_each_and_prints_each(self):
        self.start()
        code, out = self.run_('skip', 'reverse-engineering', 'hosting-choice', '--reason', 'not needed')
        self.assertEqual(code, 0)
        self.assertEqual(out, 'Skipped reverse-engineering: not needed\nSkipped hosting-choice: not needed\n')
        st = self.statuses()
        self.assertEqual((st['reverse-engineering'], st['hosting-choice']), ('skipped', 'skipped'))
        self.assertEqual(self.stage('hosting-choice')['reason'], 'not needed')

    def test_skip_one_stage_prints_one_line(self):
        self.start()
        self.assertEqual(self.run_('skip', 'go-live-offer', '--reason', 'not online'),
                         (0, 'Skipped go-live-offer: not online\n'))

    def test_skip_repeated_slug_is_skipped_once(self):
        self.start()
        self.assertEqual(self.run_('skip', 'hosting-choice', 'hosting-choice', '--reason', 'x'),
                         (0, 'Skipped hosting-choice: x\n'))
        self.assertEqual(self.statuses()['hosting-choice'], 'skipped')

    def test_skip_refused_slug_leaves_the_file_unchanged(self):
        self.start()
        self.set_status('go-live-offer', 'done')
        cases = [(('reverse-engineering', 'code-generation'), 1), (('code-generation', 'reverse-engineering'), 1),
                 (('reverse-engineering', 'go-live-offer'), 1), (('reverse-engineering', 'nonsense'), 2)]
        for slugs, want in cases:
            with self.subTest(slugs=slugs):
                before = state.path(self.project).read_bytes()
                self.assertEqual(self.run_('skip', *slugs, '--reason', 'x')[0], want)
                self.assertEqual(state.path(self.project).read_bytes(), before)
        self.assertEqual(self.statuses()['reverse-engineering'], 'pending')

    def test_skip_of_several_stages_starts_a_stuck_run_again(self):
        self.start()
        self.edit(lambda run: run.update(status='stuck', stuck_reason='the model stopped', nudges=3))
        self.assertEqual(self.run_('skip', 'reverse-engineering', 'hosting-choice', '--reason', 'x')[0], 0)
        run = state.load(self.project)
        self.assertEqual((run['status'], run['nudges'], run['stuck_reason']), ('running', 0, None))

    def test_review_counts_rounds_up_to_the_limit(self):
        self.start()
        self.make_active('code-generation')
        self.assertEqual(self.run_('review', 'code-generation'), (0, 'Review round 1 of 2 for code-generation.\n'))
        self.assertEqual(self.run_('review', 'code-generation'), (0, 'Review round 2 of 2 for code-generation.\n'))
        self.assertEqual(self.stage('code-generation')['reviews'], 2)

    def test_review_refused_at_the_limit_leaves_the_file_unchanged(self):
        self.start()
        self.make_active('code-generation')
        self.run_('review', 'code-generation')
        self.run_('review', 'code-generation')
        before = state.path(self.project).read_bytes()
        code, out = self.run_('review', 'code-generation')
        self.assertEqual(code, 1)
        self.assertIn(LIMIT_LINE, out)
        self.assertIn('solis run done code-generation', out)
        self.assertEqual(state.path(self.project).read_bytes(), before)

    def test_review_refused_for_a_stage_that_is_not_active(self):
        self.start()
        self.set_status('code-generation', 'done')
        before = state.path(self.project).read_bytes()
        code, out = self.run_('review', 'code-generation')
        self.assertEqual(code, 1)
        self.assertIn('reviews are counted only for the active stage', out)
        self.assertEqual(state.path(self.project).read_bytes(), before)

    def test_review_unknown_slug_is_bad_input(self):
        self.start()
        self.assertEqual(self.run_('review', 'nonsense')[0], 2)
        self.assertEqual(self.run_('review', 'intent-capture')[0], 2)  # a stage of mvp, not of this run

    def test_review_refused_for_a_stage_without_a_reviewer(self):
        self.start()
        self.make_active('hosting-choice')
        code, out = self.run_('review', 'hosting-choice')
        self.assertEqual(code, 1)
        self.assertIn('has no reviewer in this run', out)
        self.assertEqual(self.stage('hosting-choice')['reviews'], 0)

    def test_review_refused_where_the_work_type_drops_the_reviewer(self):
        self.start()
        self.make_active('build-and-test')
        code, out = self.run_('review', 'build-and-test')
        self.assertEqual(code, 1)
        self.assertIn('has no reviewer in this run', out)

    def test_next_build_and_test_in_express_has_no_reviewer(self):
        self.start()
        self.finish_before('build-and-test')
        code, out = self.run_('next', '--json')
        info = json.loads(out)
        self.assertEqual((code, info['stage'], info['reviewer'], info['reviewer_max_iterations']),
                         (0, 'build-and-test', None, None))
        text = self.run_('next')[1]
        self.assertIn('Stage: build-and-test', text)
        self.assertNotIn('reviewer:', text)

    def test_next_build_and_test_in_mvp_keeps_the_reviewer(self):
        self.start('mvp')
        self.finish_before('build-and-test')
        info = json.loads(self.run_('next', '--json')[1])
        self.assertEqual((info['stage'], info['reviewer'], info['reviewer_max_iterations']),
                         ('build-and-test', 'reviewer', 2))
        self.assertIn('reviewer: reviewer', self.run_('next')[1])

    def test_reopen_refused_after_three_send_backs(self):
        self.send_back_three_times()
        code, out = self.run_('reopen', 'code-generation', '--reason', 'round 4')
        self.assertEqual(code, 1)
        self.assertIn('sent back 3 times already', out)
        st = self.stage('code-generation')
        self.assertEqual((st['reopens'], st['status'], st['reopen_asked']), (3, 'done', True))
        self.assertNotIn('reopen_limit', st)

    def test_one_more_reopen_only_after_the_user_answers_a_question(self):
        self.ask_after_three()
        self.assertEqual(self.run_('wait', 'Keep sending the code back?')[0], 0)
        self.assertEqual(self.run_('continue')[0], 0)
        st = self.stage('code-generation')
        self.assertEqual((st['reopen_limit'], 'reopen_asked' in st), (4, False))
        self.set_status('code-generation', 'done')
        self.assertEqual(self.run_('reopen', 'code-generation', '--reason', 'answered: yes')[0], 0)
        self.set_status('code-generation', 'done')
        self.assertEqual(self.run_('reopen', 'code-generation', '--reason', 'one more')[0], 1)

    def test_extra_reopen_is_not_granted_by_a_pause_a_stuck_run_or_a_helper_wait(self):
        cases = {
            'pause': lambda: self.run_('pause', '--reason', 'break'),
            'stuck': lambda: self.edit(lambda run: run.update(status='stuck', stuck_reason='the model stopped')),
            'helper': lambda: self.run_('wait', '--helper'),
        }
        for name, stop in cases.items():
            with self.subTest(name):
                self.fresh_project(name)
                self.ask_after_three()
                stop()
                self.assertEqual(self.run_('continue')[0], 0)
                self.set_status('code-generation', 'done')
                self.assertEqual(self.run_('reopen', 'code-generation', '--reason', 'round 4')[0], 1)
                self.assertNotIn('reopen_limit', self.stage('code-generation'))

    def test_reopen_of_code_generation_starts_its_review_rounds_again(self):
        self.start()
        self.make_active('code-generation')
        self.run_('review', 'code-generation')
        self.run_('review', 'code-generation')
        self.set_status('code-generation', 'done')
        self.assertEqual(self.run_('reopen', 'code-generation', '--reason', 'rework')[0], 0)
        self.assertEqual(self.stage('code-generation')['reviews'], 0)
        self.make_active('code-generation')
        self.assertEqual(self.run_('review', 'code-generation'), (0, 'Review round 1 of 2 for code-generation.\n'))

    def test_state_without_counts_loads_works_and_saves(self):
        self.start()
        self.make_active('code-generation')
        self.edit(lambda run: [s.pop(k, None) for s in run['stages'] for k in ('reviews', 'reopens', 'reopen_limit')])
        self.assertEqual(self.run_('status', '--json')[0], 0)
        self.assertEqual(self.run_('review', 'code-generation'), (0, 'Review round 1 of 2 for code-generation.\n'))
        self.assertEqual(self.stage('code-generation')['reviews'], 1)
        self.set_status('code-generation', 'done')
        self.assertEqual(self.run_('reopen', 'code-generation', '--reason', 'x')[0], 0)
        self.assertEqual(self.stage('code-generation')['reopens'], 1)

    def test_count_that_is_not_a_whole_number_is_a_broken_state(self):
        n = 0
        for key in ('reviews', 'reopens', 'reopen_limit'):
            for bad in ('2', 'two', True, '2.5'):
                n += 1
                with self.subTest(key=key, bad=bad):
                    self.fresh_project(f'case {n}')
                    self.start()
                    self.edit(lambda run, k=key, v=bad: next(s for s in run['stages'] if s['slug'] == 'code-generation').update({k: v}))
                    code, out = self.run_('status')
                    self.assertEqual(code, 3)
                    self.assertIn('could not be read', out)
                    self.assertEqual(self.run_('review', 'code-generation')[0], 3)

    def test_strict_done_drops_the_reopen_marks_so_continue_grants_nothing(self):
        self.ask_after_three()  # reopen_asked is set on code-generation
        self.edit(lambda run: next(s for s in run['stages'] if s['slug'] == 'code-generation').update(reopen_put=True))
        home = Path(self.tmp.name) / 'home'
        home.mkdir()
        (home / 'profile.json').write_text(json.dumps({'approvals': 'strict'}), encoding='utf-8')
        self.env = {**self.env, 'SOLIS_HOME': str(home)}
        self.make_active('code-generation')
        with mock.patch('engine.run_cli.gate.check', return_value=[]):
            self.assertEqual(self.run_('done', 'code-generation')[0], 0)
        self.assertEqual(self.run_('continue')[0], 0)
        st = self.stage('code-generation')
        self.assertEqual(('reopen_asked' in st, 'reopen_put' in st, 'reopen_limit' in st), (False, False, False))
        self.set_status('code-generation', 'done')
        self.assertEqual(self.run_('reopen', 'code-generation', '--reason', 'round 4')[0], 1)

    def test_answered_question_after_a_finished_stage_grants_no_send_back(self):
        self.ask_after_three()  # the fourth send-back is refused, which sets the mark
        self.assertTrue(self.stage('code-generation')['reopen_asked'])
        self.make_active('code-generation')
        with mock.patch('engine.run_cli.gate.check', return_value=[]):
            self.assertEqual(self.run_('done', 'code-generation')[0], 0)  # finishing the stage clears the mark
        self.assertEqual(self.run_('wait', 'Which host should it use?')[0], 0)
        self.assertEqual(self.run_('continue')[0], 0)
        self.assertNotIn('reopen_limit', self.stage('code-generation'))
        self.set_status('code-generation', 'done')
        self.assertEqual(self.run_('reopen', 'code-generation', '--reason', 'one more')[0], 1)

    def test_reopen_before_code_generation_resets_its_review_count(self):
        self.start()
        slugs = [s['slug'] for s in state.load(self.project)['stages']]
        earlier = slugs[slugs.index('code-generation') - 1]
        self.finish_before('code-generation')
        self.make_active('code-generation')
        self.run_('review', 'code-generation')
        self.run_('review', 'code-generation')
        self.assertEqual(self.run_('reopen', earlier, '--reason', 'rework')[0], 0)
        self.assertEqual(self.stage('code-generation')['reviews'], 0)

    def test_send_back_mark_that_is_not_true_or_false_is_a_broken_state(self):
        n = 0
        for key in ('reopen_asked', 'reopen_put'):
            for bad in ('yes', 1, 0):
                n += 1
                with self.subTest(key=key, bad=bad):
                    self.fresh_project(f'mark {n}')
                    self.start()
                    self.edit(lambda run, k=key, v=bad: next(s for s in run['stages'] if s['slug'] == 'code-generation').update({k: v}))
                    self.assertEqual(self.run_('status')[0], 3)
                    self.assertEqual(self.run_('review', 'code-generation')[0], 3)


if __name__ == '__main__':
    unittest.main()
