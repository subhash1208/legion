"""Documents the code has made outdated: which documents a run lists, the changed paths, and the unknown cases."""
import json, os, shutil, tempfile, unittest
from pathlib import Path

from engine import code_version, documents, graph, state
from documents_support import Project, REQ, ARCH, STAGES

OUTDATED_KEYS = {'path', 'artifact', 'kind', 'stage', 'changed', 'changed_count', 'written_again_by', 'sha'}
RUN = {'run_id': 'old-run', 'started_at': '2027-01-01T00:00:00'}


class Outdated(Project):
    def setUp(self):
        super().setUp()
        self.put('app.py')
        self.files0 = code_version.files(self.project)
        self.plan = graph.plan_for('bugfix', STAGES)

    def rows(self, plan=None):
        got = documents.outdated(self.project, self.plan if plan is None else plan, STAGES, code_version.files(self.project))
        return {r['path']: r for r in got}

    def test_unstamped_document_is_listed_with_unknown_changes(self):
        rel = self.doc(REQ)
        row = self.rows()[rel]
        self.assertIsNone(row['changed'])
        self.assertIsNone(row['changed_count'])
        self.assertEqual((row['kind'], row['stage'], row['written_again_by']), ('asked', 'requirements-analysis', None))

    def test_stamped_and_unchanged_is_not_listed(self):
        self.stamp(self.doc(REQ))
        self.assertEqual(self.rows(), {})

    def test_changed_code_lists_the_changed_paths(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        self.put('new.py')
        row = self.rows()[rel]
        self.assertEqual(row['changed'], ['app.py', 'new.py'])
        self.assertEqual(row['changed_count'], 2)

    def test_changed_list_is_capped_at_fifty_with_the_full_count(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        for i in range(60):
            self.put(f'm{i:02d}.py')
        row = self.rows()[rel]
        self.assertEqual(len(row['changed']), 50)
        self.assertEqual(row['changed_count'], 60)

    def test_record_documents_are_never_listed(self):
        rec = self.doc(('construction', 'code-generation', 'code-generation-plan'))
        quest = self.doc(('inception', 'requirements-analysis', 'requirements-analysis-questions'))
        self.stamp(rec, quest)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.rows(), {})

    def test_describes_read_by_a_conditional_stage_names_its_writer(self):
        self.assertIn('reverse-engineering', self.plan)
        rel = self.doc(ARCH)
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        row = self.rows()[rel]
        self.assertEqual((row['kind'], row['written_again_by']), ('describes', 'reverse-engineering'))

    def test_describes_written_by_an_always_stage_in_the_plan_is_left_out(self):
        self.assertEqual(STAGES['code-generation'].execution, 'ALWAYS')
        self.assertIn('code-generation', self.plan)
        rel = self.doc(('construction', 'code-generation', 'unit-test-instructions'))
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        self.assertNotIn(rel, self.rows())

    def test_describes_the_plan_never_reads_is_not_listed(self):
        rel = self.doc(('inception', 'domain-design', 'components'))
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        self.assertNotIn(rel, self.rows())

    def test_describes_with_no_writer_in_the_plan_names_none(self):
        self.assertNotIn('functional-design', self.plan)
        rel = self.doc(('construction', 'functional-design', 'functional-spec'))
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        row = self.rows(plan=['code-generation'])[rel]
        self.assertEqual((row['kind'], row['written_again_by']), ('describes', None))

    def test_asked_document_nobody_reads_is_not_listed(self):
        rel = self.doc(('inception', 'stack-selection', 'stack-decision'))
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        self.assertNotIn(rel, self.rows())

    def test_stories_and_requirements_count_even_with_an_empty_plan(self):
        rel = self.doc(REQ)
        stories = self.doc(('inception', 'user-stories', 'stories'))
        self.stamp(rel, stories)
        self.put('app.py', b'x = 2\n')
        self.assertEqual({r for r in self.rows(plan=[])}, {rel, stories})

    def test_document_missing_from_disk_is_not_listed(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        (self.project / rel).unlink()
        self.assertNotIn(rel, self.rows())

    def test_version_not_on_disk_gives_unknown_changes(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        shutil.rmtree(state.folder(self.project) / 'code-versions')
        row = self.rows()[rel]
        self.assertIsNone(row['changed'])
        self.assertIsNone(row['changed_count'])

    def test_open_describes_is_unknown_whatever_its_version(self):
        rel = self.doc(ARCH)
        self.stamp(rel)
        stamps = documents.stamps(self.project)
        key = '/'.join(rel.split('/')[1:])
        stamps[key]['open'] = True
        (state.folder(self.project) / 'documents.json').write_text(json.dumps(stamps), encoding='utf-8')
        self.assertIsNone(self.rows()[rel]['changed'])

    def test_open_asked_is_compared_by_version_as_usual(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        key = '/'.join(rel.split('/')[1:])
        stamps = documents.stamps(self.project)
        stamps[key]['open'] = True
        (state.folder(self.project) / 'documents.json').write_text(json.dumps(stamps), encoding='utf-8')
        self.assertNotIn(rel, self.rows())
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.rows()[rel]['changed'], ['app.py'])

    def test_large_document_is_fingerprinted_and_not_unknown(self):
        rel = self.doc(REQ, '#' * (1024 * 1024 + 10))
        self.stamp(rel)
        self.assertNotIn(rel, self.rows())

    def test_symlink_to_a_file_outside_the_project_is_unknown(self):
        outside_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside_dir, True)
        outside = outside_dir / 'outside.md'
        outside.write_text('# out\n', encoding='utf-8')
        rel = self.doc(REQ)
        (self.project / rel).unlink()
        try:
            os.symlink(outside, self.project / rel)
        except OSError as e:
            self.skipTest(f'no symlink rights here: {e}')
        self.stamp(rel)
        self.assertIsNone(self.rows()[rel]['changed'])

    def test_describes_edited_by_hand_since_its_stamp_is_unknown(self):
        rel = self.doc(ARCH)
        self.stamp(rel)
        self.doc(ARCH, 'edited by hand\n')
        self.assertIsNone(self.rows()[rel]['changed'])

    def test_asked_document_edited_by_hand_since_its_stamp_is_unknown(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        self.doc(REQ, 'edited by hand\n')
        self.assertIsNone(self.rows()[rel]['changed'])

    def test_optional_output_of_an_always_stage_is_listed_as_written_again_by_it(self):
        rel = self.doc(('construction', 'build-and-test', 'integration-test-instructions'))
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(self.rows()[rel]['written_again_by'], 'build-and-test')

    def test_entry_has_exactly_the_contract_keys(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        self.assertEqual(set(self.rows()[rel]), OUTDATED_KEYS)

    def test_outdated_output_is_json_serialisable(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        self.put('app.py', b'x = 2\n')
        json.dumps(list(self.rows().values()))


if __name__ == '__main__':
    unittest.main()
