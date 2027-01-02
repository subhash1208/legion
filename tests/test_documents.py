"""Documents: the kind of each artifact, and the stamps Solis keeps in its folder."""
import json, os, unittest
from unittest import mock

from engine import code_version, documents, state
from documents_support import Project, REQ, ARCH, STAGES, HEX16

ASKED = ['intent-statement', 'scope-document', 'intent-backlog', 'initiative-brief', 'requirements', 'stories',
         'personas', 'stack-decision']
RECORD = ['evidence', 'workspace-detection', 'generated-skills', 'tool-suggestions', 'decision-log', 'traceability',
          'cross-unit-traceability', 'code-generation-plan', 'code-summary', 'build-test-results', 'deploy-ready',
          'deploy-answer', 'deployment-log', 'go-live-log', 'log-queries', 'competitive-analysis', 'market-trends',
          'build-vs-buy', 'stakeholder-map', 'team-allocation', 'skill-matrix', 'mob-composition', 'team-assessment',
          'user-stories-assessment', 'risk-order-rationale', 'load-test-results', 'nfr-validation-matrix', 'slo-report',
          'drift-report', 'validation-report']
DESCRIBES = ['architecture', 'components', 'rules', 'api-documentation', 'functional-spec', 'unit-test-instructions',
             'deployment-strategy', 'cd-config', 'rollback-runbook', 'environment-inventory', 'code-quality-assessment',
             'tech-stack-decisions', 'hosting-decision']
STAMP_KEYS = {'version', 'sha', 'stage', 'owner', 'at'}
RUN = {'run_id': 'old-run', 'started_at': '2027-01-01T00:00:00'}


def artifact_names():
    out = set()
    for s in STAGES.values():
        for x in s.produces + s.optional_produces + s.consumes:
            out.add(x['artifact'] if isinstance(x, dict) else x)
    return sorted(out)


class Kinds(unittest.TestCase):
    def test_every_artifact_in_the_lifecycle_has_a_kind(self):
        for name in artifact_names():
            with self.subTest(artifact=name):
                self.assertIn(documents.kind(name), ('asked', 'record', 'describes'))

    def test_asked_artifacts(self):
        for name in ASKED:
            with self.subTest(artifact=name):
                self.assertEqual(documents.kind(name), 'asked')

    def test_record_artifacts_and_record_suffixes(self):
        for name in RECORD + [n for n in artifact_names() if n.endswith(('-questions', '-timestamp', '-contribution'))]:
            with self.subTest(artifact=name):
                self.assertEqual(documents.kind(name), 'record')

    def test_everything_else_describes_the_system(self):
        for name in DESCRIBES + ['made-up-name']:
            with self.subTest(artifact=name):
                self.assertEqual(documents.kind(name), 'describes')


class Stamps(Project):
    def stamps_file(self):
        return state.folder(self.project) / 'documents.json'

    def write_raw(self, data):
        self.stamps_file().parent.mkdir(parents=True, exist_ok=True)
        self.stamps_file().write_text(data, encoding='utf-8')

    def test_stamps_missing_file_is_empty(self):
        self.assertEqual(documents.stamps(self.project), {})

    def test_stamps_broken_or_wrong_shape_is_empty(self):
        for text in ['{', '[1, 2]', '"x"', 'null', '']:
            with self.subTest(text=text):
                self.write_raw(text)
                self.assertEqual(documents.stamps(self.project), {})

    def test_stamps_file_lives_in_the_solis_folder_and_paths_are_keyed_inside_it(self):
        rel = self.doc(REQ, '# r\n')
        self.stamp(rel)
        self.assertTrue(self.stamps_file().is_file())
        self.assertEqual(set(documents.stamps(self.project)), {'/'.join(rel.split('/')[1:])})

    def test_stamp_writes_only_the_files_that_exist(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        self.assertEqual(len(documents.stamps(self.project)), 1)

    def test_stamp_entry_has_version_sha_stage_owner_and_time(self):
        rel = self.doc(REQ, '# r\n')
        self.stamp(rel)
        entry = documents.stamps(self.project)['/'.join(rel.split('/')[1:])]
        self.assertEqual(set(entry) - {'open'}, STAMP_KEYS)
        self.assertEqual(entry['version'], code_version.save(self.project, code_version.files(self.project)))
        self.assertEqual(entry['owner'], 'old-run 2027-01-01T00:00:00')
        self.assertIsInstance(entry['stage'], str)

    def test_stamp_sha_is_the_document_fingerprint(self):
        rel = self.doc(REQ, 'one\n')
        self.stamp(rel)
        key = '/'.join(rel.split('/')[1:])
        first = documents.stamps(self.project)[key]['sha']
        self.assertRegex(first, HEX16)
        self.doc(REQ, 'two\n')
        self.stamp(rel)
        self.assertNotEqual(documents.stamps(self.project)[key]['sha'], first)

    def test_stamp_keeps_other_stamps_and_drops_those_whose_document_is_gone(self):
        a, b = self.doc(REQ), self.doc(ARCH)
        self.stamp(a, b)
        (self.project / b).unlink()
        self.stamp(a)
        self.assertEqual(set(documents.stamps(self.project)), {'/'.join(a.split('/')[1:])})

    def test_stamping_one_document_keeps_the_stamps_of_the_others_in_the_solis_folder(self):
        a, b = self.doc(REQ), self.doc(ARCH)
        self.stamp(a)
        va = documents.stamps(self.project)['/'.join(a.split('/')[1:])]['version']
        self.stamp(b)
        got = documents.stamps(self.project)
        self.assertEqual(set(got), {'/'.join(a.split('/')[1:]), '/'.join(b.split('/')[1:])})
        self.assertEqual(got['/'.join(a.split('/')[1:])]['version'], va)

    def test_stamp_with_a_bad_version_or_odd_shape_is_no_stamp(self):
        rel = self.doc(REQ)
        key = '/'.join(rel.split('/')[1:])
        cases = [{'version': 5, 'sha': '0' * 16, 'stage': 's', 'owner': 'o', 'at': 't'},
                 {'version': None, 'sha': '0' * 16, 'stage': 's', 'owner': 'o', 'at': 't'},
                 {'version': ['x'], 'sha': '0' * 16, 'stage': 's', 'owner': 'o', 'at': 't'},
                 {'sha': '0' * 16, 'stage': 's'}, 'yes', ['v']]
        for entry in cases:
            with self.subTest(entry=entry):
                self.write_raw(json.dumps({key: entry}))
                row = {r['path']: r for r in documents.outdated(self.project, ['inception'], STAGES,
                                                                code_version.files(self.project))}
                self.assertIsNone(row[rel]['changed'])

    def test_failed_stamp_write_leaves_the_old_stamps_file_whole(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        before = self.stamps_file().read_bytes()
        vid = code_version.save(self.project, code_version.files(self.project))
        with mock.patch('os.replace', side_effect=OSError('disk')):
            try:
                documents.done(self.project, {'run_id': 'r2', 'started_at': 't', 'code_version': vid},
                               'requirements-analysis', STAGES)
            except OSError:
                pass
        self.assertEqual(self.stamps_file().read_bytes(), before)

    def test_stamp_works_in_a_project_with_no_code_files(self):
        rel = self.doc(REQ)
        self.stamp(rel)
        self.assertEqual(len(documents.stamps(self.project)), 1)

    def test_renamed_legion_folder_keeps_its_stamps(self):
        legion = self.project / '.legion'
        legion.mkdir()
        (legion / 'state.yaml').write_text('x: 1\n', encoding='utf-8')
        rel = self.put('.legion/inception/requirements-analysis/requirements.md', b'# r\n')
        self.stamp(rel)
        os.rename(legion, self.project / '.solis')
        self.put('app.py', b'x = 2\n')
        row = {r['path']: r for r in documents.outdated(self.project, ['inception'], STAGES, code_version.files(self.project))}
        self.assertEqual(row['.solis/inception/requirements-analysis/requirements.md']['changed'], ['app.py'])

    def test_new_solis_files_are_owned_by_solis(self):
        self.assertIn('documents.json', state.OWN)
        self.assertIn('code-versions', state.OWN)


if __name__ == '__main__':
    unittest.main()
