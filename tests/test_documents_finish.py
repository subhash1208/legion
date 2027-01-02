"""documents.finish: provisional stamps of this run lose `open` and keep their version; finish never reads the code."""
import json, unittest
from unittest import mock

from engine import code_version, documents, state
from documents_support import Project, REQ, ARCH

RUN = {'run_id': 'run-a', 'started_at': '2027-01-02T09:00:00'}
OTHER = {'run_id': 'run-b', 'started_at': '2027-01-01T08:00:00'}


class Finish(Project):
    def setUp(self):
        super().setUp()
        self.put('app.py')
        self.req = self.doc(REQ, 'req\n')
        self.arch = self.doc(ARCH, 'arch\n')

    def key(self, rel):
        return '/'.join(rel.split('/')[1:])

    def write(self, entries):
        p = state.folder(self.project) / 'documents.json'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(entries), encoding='utf-8')

    def entry(self, owner, version, opened=True):
        e = {'version': version, 'sha': '0' * 16, 'stage': 'requirements-analysis', 'owner': owner, 'at': 't'}
        if opened:
            e['open'] = True
        return e

    def owner(self, run):
        return f"{run['run_id']} {run['started_at']}"

    def test_finish_drops_open_from_this_runs_provisional_stamps_and_keeps_their_version(self):
        old = 'f' * 16
        self.write({self.key(self.req): self.entry(self.owner(RUN), old)})
        documents.finish(self.project, RUN)
        got = documents.stamps(self.project)[self.key(self.req)]
        self.assertEqual(got['version'], old)
        self.assertFalse(got.get('open'))

    def test_finish_does_not_read_the_code(self):
        self.write({self.key(self.req): self.entry(self.owner(RUN), 'f' * 16)})
        with mock.patch('engine.code_version.files', side_effect=AssertionError('read')):
            documents.finish(self.project, RUN)
        self.assertEqual(documents.stamps(self.project)[self.key(self.req)]['version'], 'f' * 16)

    def test_finish_leaves_other_runs_open_stamps_alone(self):
        other = self.entry(self.owner(OTHER), 'e' * 16)
        self.write({self.key(self.arch): other})
        documents.finish(self.project, RUN)
        self.assertEqual(documents.stamps(self.project)[self.key(self.arch)], other)

    def test_finish_leaves_settled_stamps_of_this_run_alone(self):
        settled = self.entry(self.owner(RUN), 'd' * 16, opened=False)
        self.write({self.key(self.arch): settled})
        documents.finish(self.project, RUN)
        self.assertEqual(documents.stamps(self.project)[self.key(self.arch)], settled)

    def test_finish_with_no_stamps_file_does_nothing_and_does_not_fail(self):
        documents.finish(self.project, RUN)
        self.assertEqual(documents.stamps(self.project), {})

    def test_finish_with_a_broken_stamps_file_does_not_fail(self):
        p = state.folder(self.project) / 'documents.json'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('{', encoding='utf-8')
        documents.finish(self.project, RUN)
        self.assertEqual(documents.stamps(self.project), {})

    def test_finish_drops_a_stamp_whose_document_is_gone(self):
        self.write({self.key(self.arch): self.entry(self.owner(RUN), 'a' * 16)})
        (self.project / self.arch).unlink()
        documents.finish(self.project, RUN)
        self.assertNotIn(self.key(self.arch), documents.stamps(self.project))

    def test_finish_with_a_different_started_at_is_another_run(self):
        other_time = {'run_id': RUN['run_id'], 'started_at': '2027-01-01T00:00:00'}
        self.write({self.key(self.req): self.entry(self.owner(other_time), 'b' * 16)})
        documents.finish(self.project, RUN)
        self.assertTrue(documents.stamps(self.project)[self.key(self.req)].get('open'))

    def test_code_changed_during_the_run_stays_listed_after_finish(self):
        vid = code_version.save(self.project, code_version.files(self.project))
        self.write({self.key(self.req): self.entry(self.owner(RUN), vid)})
        self.put('app.py', b'x = 9\n')
        documents.finish(self.project, RUN)
        version = documents.stamps(self.project)[self.key(self.req)]['version']
        self.assertEqual(code_version.changed(self.project, version, code_version.files(self.project)), ['app.py'])


if __name__ == '__main__':
    unittest.main()
