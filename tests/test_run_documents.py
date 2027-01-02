"""`solis run` and documents, as a user meets them: what start stores, what next shows, and whole runs that scan, build and hand-edit code."""
import unittest

from engine import documents, graph
from documents_support import Project, API, STRUCT, TECH, STAGES

ENTERPRISE_DESIGN = 'functional-design'
INTENT = ('ideation', 'intent-capture', 'intent-statement')
REQ_PARTS = ('inception', 'requirements-analysis', 'requirements')
SPEC_PARTS = ('construction', 'functional-design', 'functional-spec')
ARCH_PARTS = ('inception', 'reverse-engineering', 'architecture')


class Facts(Project):
    def test_start_stores_the_open_list_with_kind_changed_and_count(self):
        intent, _ = self.stale_pair()
        self.assertEqual(self.start()[0], 0)
        entry = self.stored_by_path()[intent]
        self.assertEqual((entry['kind'], entry['changed'], entry['changed_count']), ('asked', ['app.py'], 1))

    def test_start_with_no_code_and_no_documents_stores_an_empty_list(self):
        self.assertEqual(self.start()[0], 0)
        self.assertEqual(self.stored(), [])

    def test_start_with_documents_but_no_code_file_stores_unknown(self):
        self.doc(ARCH_PARTS)
        self.assertEqual(self.start()[0], 0)
        self.assertIsNone(self.stored())
        self.assertIsNone(self.run_state().get('code_version'))

    def test_start_lists_unstamped_documents_with_unknown_changes(self):
        self.put('app.py')
        intent = self.doc(INTENT)
        self.assertEqual(self.start()[0], 0)
        self.assertIsNone(self.stored_by_path()[intent]['changed'])

    def test_next_json_gives_outdated_documents_only_at_state_init(self):
        intent, spec = self.stale_pair()
        self.assertEqual(self.start()[0], 0)
        info = self.reach('state-init')
        self.assertEqual({d['path'] for d in info['outdated_documents']}, {intent, spec})
        self.assertNotIn('outdated_documents', self.reach('requirements-analysis'))

    def test_a_reader_sees_changed_since_on_its_outputs_and_none_when_current_or_unknown(self):
        self.put('app.py')
        api, arch = self.doc(API), self.doc(ARCH_PARTS)
        self.stamp(api, arch)
        self.put('app.py', b'x = 2\n')
        self.doc(TECH)  # never stamped: unknown
        self.doc(STRUCT)  # never stamped: unknown too
        self.start()
        produces = {p['artifact']: p for p in self.reach('reverse-engineering')['produces']}
        self.assertEqual(produces['api-documentation']['changed_since'], ['app.py'])
        self.assertIsNone(produces['technology-stack']['changed_since'])
        self.assertIsNone(produces['code-structure']['changed_since'])

    def test_a_skipped_stage_leaves_its_document_changed_for_the_reader(self):
        self.put('app.py')
        self.stamp(self.doc(ARCH_PARTS))
        self.put('app.py', b'x = 2\n')
        self.start()
        self.reach('reverse-engineering')
        self.assertEqual(self.cli('skip', 'reverse-engineering', '--reason', 'no legacy code')[0], 0)
        info = self.reach('requirements-analysis')
        self.assertEqual(next(c for c in info['consumes'] if c['artifact'] == 'architecture')['changed_since'], ['app.py'])

    def test_changed_count_and_kind_are_beside_every_changed_since_and_the_list_is_capped(self):
        self.put('app.py')
        self.stamp(self.doc(API))
        for i in range(60):
            self.put(f'm{i:02d}.py')
        self.start()
        produce = next(p for p in self.reach('reverse-engineering')['produces'] if p['artifact'] == 'api-documentation')
        self.assertEqual((produce['changed_count'], produce['kind'], len(produce['changed_since'])), (60, 'describes', 50))

    def test_plain_next_names_the_count_and_the_document_in_one_line(self):
        self.put('app.py')
        self.stamp(self.doc(API))
        for i in range(60):
            self.put(f'm{i:02d}.py')
        self.start()
        self.reach('reverse-engineering')
        out = self.cli('next')[1]
        self.assertTrue('60' in out or '57 more' in out, out)
        self.assertIn('api-documentation', out)

    def test_a_reopened_stage_puts_its_finished_documents_back_as_unknown(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.assertEqual(self.cli('reopen', 'requirements-analysis', '--reason', 'missing case')[0], 0)
        req = self.stored_by_path()[self.path_of(REQ_PARTS)]
        self.assertEqual((req['changed'], req['written_again_by']), (None, 'requirements-analysis'))


class Whole(Project):
    def test_a_scan_then_a_build_makes_the_next_run_list_the_scan_as_changed(self):
        self.put('app.py')
        self.start()
        self.reach('reverse-engineering')
        self.complete('reverse-engineering')
        self.assertEqual(self.cli('done', 'reverse-engineering')[0], 0)
        self.finish(build=lambda: self.put('feature.py'))  # code-generation builds while it is active
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.stored_by_path()[self.path_of(ARCH_PARTS)]['changed'], ['feature.py'])

    def test_requirements_written_and_built_in_one_run_are_listed_with_the_build_as_changed_by_the_next_run(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.finish(build=lambda: self.put('feature.py'))
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.stored_by_path()[self.path_of(REQ_PARTS)]['changed'], ['feature.py'])

    def test_requirements_then_code_edited_by_hand_while_paused_are_seen_by_the_next_run(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.assertEqual(self.cli('pause', '--reason', 'break')[0], 0)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.stored_by_path()[self.path_of(REQ_PARTS)]['changed'], ['app.py'])

    def test_requirements_then_code_edited_by_hand_while_waiting_are_seen_by_the_next_run(self):
        self.put('app.py')
        self.start()
        self.reach('requirements-analysis')
        self.write_requirements()
        self.assertEqual(self.cli('done', 'requirements-analysis')[0], 0)
        self.assertEqual(self.cli('wait', 'Is this the login page?')[0], 0)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.start('bugfix', '--replace')[0], 0)
        self.assertEqual(self.stored_by_path()[self.path_of(REQ_PARTS)]['changed'], ['app.py'])

    def test_a_reader_that_changed_a_design_it_consumes_settles_it_at_its_done(self):
        self.put('app.py')
        self.doc(SPEC_PARTS, 'spec one\n')
        self.start()
        self.reach('code-generation')
        self.doc(SPEC_PARTS, 'spec one, brought up to date\n')
        self.complete('code-generation')
        self.assertEqual(self.cli('done', 'code-generation')[0], 0)
        spec = self.path_of(SPEC_PARTS)
        self.assertNotIn(spec, self.stored_by_path())
        self.assertFalse(documents.stamps(self.project)['/'.join(spec.split('/')[1:])].get('open'))

    def test_a_reader_that_did_not_change_a_design_it_consumes_leaves_it_in_the_list(self):
        self.put('app.py')
        self.doc(SPEC_PARTS, 'spec one\n')
        self.start()
        self.reach('code-generation')
        self.complete('code-generation')
        self.assertEqual(self.cli('done', 'code-generation')[0], 0)
        self.assertIn(self.path_of(SPEC_PARTS), self.stored_by_path())

    def test_a_dropped_design_stage_leaves_its_design_unknown_to_the_next_run(self):
        if ENTERPRISE_DESIGN not in graph.plan_for('enterprise', STAGES):
            self.skipTest('the enterprise plan has no functional-design stage here')
        self.put('app.py')
        self.start('enterprise')
        self.reach(ENTERPRISE_DESIGN)
        self.complete(ENTERPRISE_DESIGN)
        self.assertEqual(self.cli('done', ENTERPRISE_DESIGN)[0], 0)
        self.assertEqual(self.start('enterprise', '--replace')[0], 0)
        self.assertIsNone(self.stored_by_path()[self.path_of(SPEC_PARTS)]['changed'])


if __name__ == '__main__':
    unittest.main()
