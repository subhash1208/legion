"""Pending ask records: expired ones are cleaned while scanning, a chat yes is spent once, and two guards of one call both pass."""
import datetime, json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
from transcript_support import Chat, human, said, shown, write, stamp  # noqa: F401  (sets up the import paths)

import _askbox  # noqa: F401  (the guard's ask path imports it too)
import _hooklib
from engine import asks

ROOT = Path(__file__).resolve().parents[1]
RID = re.compile(r'Reply yes ([0-9a-f]{4}) to run')
OLD = (datetime.datetime.now().astimezone() - datetime.timedelta(days=2)).isoformat()


class Pending(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.project = self.tmp / 'legion', self.tmp / 'proj'
        self.project.mkdir()
        self.key = asks.project_key(self.project)
        self.env = mock.patch.dict(os.environ, {'LEGION_HOME': str(self.home), 'CLAUDE_PROJECT_DIR': str(self.project)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.transcript = self.tmp / 'session.jsonl'

    def record(self, target='git status', created=None, pid=None):
        r = {'project': self.key, 'session': 's1', 'tool': 'Bash', 'target': target, 'reason': 'why',
             'created': created or asks.now_iso(), 'stage': 0}
        if pid is None:
            return asks.new_pending(self.home, r)
        (self.home / 'asks').mkdir(parents=True, exist_ok=True)
        asks.pending_path(self.home, pid).write_text(json.dumps({**r, 'id': pid}), encoding='utf-8')
        return {**r, 'id': pid}

    def fresh_ids(self):
        return sorted(r['id'] for r in asks.fresh_pending(self.home, self.key, 's1', 'Bash', 'git status'))

    def hold(self, command='git status'):
        """What a guard gets back: None when the call may go on, else the block text (ask_user turns an error into a block)."""
        data = {'cwd': str(self.project), 'session_id': 's1', 'transcript_path': str(self.transcript)}
        return _hooklib.ask_user('why', 'Bash', {'command': command}, data)

    def block(self):
        msg = self.hold()
        self.assertIsInstance(msg, str)
        return RID.search(msg).group(1)

    def say(self, pid, typed=None):
        rec = json.loads(asks.pending_path(self.home, pid).read_text(encoding='utf-8'))
        created = datetime.datetime.fromisoformat(rec['created'])
        entries = [said(created + datetime.timedelta(seconds=1), shown(pid, 'git status', 'why')),
                   human(created + datetime.timedelta(seconds=2), typed or f'yes {pid}')]
        write(self.transcript, entries)


class Scanning(Pending):
    def test_expired_four_hex_record_is_deleted_while_scanning(self):
        self.record(pid='abcd', created=OLD)
        self.record(pid='ef01')
        self.assertEqual(self.fresh_ids(), ['ef01'])
        self.assertFalse(asks.pending_path(self.home, 'abcd').exists())

    def test_once_files_and_odd_names_are_never_deleted(self):
        (self.home / 'asks').mkdir(parents=True, exist_ok=True)
        once = asks.once_path(self.home, self.key, 'git status')
        once.write_text(json.dumps({'created': OLD}), encoding='utf-8')
        odd = self.home / 'asks' / 'notes.json'
        odd.write_text(json.dumps({'created': OLD}), encoding='utf-8')
        self.fresh_ids()
        self.assertTrue(once.exists())
        self.assertTrue(odd.exists())


class Spending(Pending):
    def test_spend_deletes_the_record(self):
        rec = self.record()
        self.assertTrue(asks.spend_pending(self.home, rec['id']))
        self.assertFalse(asks.pending_path(self.home, rec['id']).exists())

    def test_spend_of_a_record_already_gone_is_true(self):  # the other guard of the same call spent the same yes
        self.assertTrue(asks.spend_pending(self.home, 'abcd'))

    def test_spend_marks_used_when_the_record_cannot_be_deleted(self):
        rec = self.record()
        with mock.patch.object(Path, 'unlink', side_effect=PermissionError('locked')):
            self.assertTrue(asks.spend_pending(self.home, rec['id']))
        self.assertTrue(json.loads(asks.pending_path(self.home, rec['id']).read_text(encoding='utf-8'))['used'])
        self.assertEqual(self.fresh_ids(), [])  # a used record never approves again

    def test_spend_refuses_when_it_cannot_delete_or_mark(self):
        rec = self.record()
        with mock.patch.object(Path, 'unlink', side_effect=PermissionError('locked')), \
                mock.patch('engine.asks.write_atomic', side_effect=OSError('read-only')):
            self.assertFalse(asks.spend_pending(self.home, rec['id']))


class Holding(Pending):
    def test_yes_approves_once_and_saves_no_rule(self):
        pid = self.block()
        self.say(pid)
        self.assertIsNone(self.hold())
        self.assertFalse(asks.pending_path(self.home, pid).exists())
        self.assertEqual(asks.read_store(self.home), {'projects': {}, 'all': {}, 'sessions': {}})

    def test_cannot_delete_and_cannot_mark_blocks(self):
        pid = self.block()
        self.say(pid)
        with mock.patch.object(Path, 'unlink', side_effect=PermissionError('locked')), \
                mock.patch('engine.asks.write_atomic', side_effect=OSError('read-only')):
            msg = self.hold()
        self.assertTrue(isinstance(msg, str) and msg)  # blocked: a non-empty block, not None (the guard would let None through)

    def test_two_guards_pass_when_the_record_vanishes_before_spending(self):
        pid = self.block()
        self.say(pid)
        real = asks.fresh_pending

        def vanishing(*args):
            found = real(*args)
            asks.drop_pending(self.home, pid)  # the other guard spends it between the read and this guard's spend
            return found
        with mock.patch('engine.asks.fresh_pending', side_effect=vanishing):
            self.assertIsNone(self.hold())
        self.assertIsNone(self.hold())  # the second guard passes on the same yes

    def test_used_record_does_not_approve_again_after_the_once_window(self):
        pid = self.block()
        self.say(pid)
        with mock.patch.object(Path, 'unlink', side_effect=PermissionError('locked')):
            self.assertIsNone(self.hold())  # approved, record marked used
        asks.once_path(self.home, self.key, 'git status').write_text(json.dumps({'created': OLD}), encoding='utf-8')
        again = self.hold()
        self.assertIsInstance(again, str)
        self.assertNotEqual(RID.search(again).group(1), pid)

    def test_token_is_written_before_the_yes_is_spent(self):
        self.say(self.block())
        seen = []

        def spend(home, rid):
            seen.append(asks.once_path(home, self.key, 'git status').exists())
            return True
        with mock.patch('engine.asks.spend_pending', side_effect=spend):
            self.assertIsNone(self.hold())
        self.assertEqual(seen, [True])

    def test_failed_spend_removes_the_token_and_blocks(self):
        self.say(self.block())
        with mock.patch('engine.asks.spend_pending', return_value=False):
            msg = self.hold()
        self.assertIsInstance(msg, str)
        self.assertFalse(asks.once_path(self.home, self.key, 'git status').exists())


class ParallelGuards(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.project = self.tmp / 'legion', self.tmp / 'proj'
        self.project.mkdir()
        self.transcript = self.tmp / 'session.jsonl'
        self.command = 'tee ~/.claude/projects/s/a.jsonl ' + 'x' * 100000  # run-guard and settings-guard both ask for it

    def env(self):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_PLUGIN_ROOT', 'LEGION_HOME', 'CLAUDE_PROJECT_DIR')}
        env.update(LEGION_HOME=str(self.home), CLAUDE_PROJECT_DIR=str(self.project), LEGION_NO_UPDATE_CHECK='1',
                   HOME=str(self.tmp / 'userhome'), USERPROFILE=str(self.tmp / 'userhome'))
        return env

    def payload(self):
        return json.dumps({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': self.command},
                           'cwd': str(self.project), 'session_id': 's1', 'transcript_path': str(self.transcript)}).encode()

    def start(self, name):
        return subprocess.Popen([sys.executable, '-B', str(ROOT / 'hooks' / f'{name}.py')], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env())

    def test_two_guard_processes_on_one_yes_both_pass_ten_rounds_in_a_row(self):
        for n in range(10):
            with self.subTest(round=n):
                self.one_round(n)

    def one_round(self, n):
        self.home, self.transcript = self.tmp / f'legion{n}', self.tmp / f'session{n}.jsonl'
        ids = []
        for name in ('run-guard', 'settings-guard'):  # each guard asks and writes its own record for this call
            p = self.start(name)
            _, err = p.communicate(self.payload())
            self.assertEqual(p.returncode, 2, err)
            ids.append(RID.search(err.decode('utf-8')).group(1))
        records = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((self.home / 'asks').glob('*.json'))]
        named = next(r for r in records if r['id'] == ids[-1])  # the yes names this record, so its question is what Claude showed
        latest = max(datetime.datetime.fromisoformat(r['created']) for r in records)
        question = shown(named['id'], self.command, named['reason'])
        write(self.transcript, [said(latest + datetime.timedelta(seconds=1), question),
                                human(latest + datetime.timedelta(seconds=2), f'yes {ids[-1]}')])
        procs = [self.start(name) for name in ('run-guard', 'settings-guard')]  # started together, racing for the yes
        for p in procs:  # both payloads go in before either is waited for, so the two really run at once
            p.stdin.write(self.payload())
            p.stdin.close()
        for p in procs:
            out, err = p.stdout.read(), p.stderr.read()
            p.stdout.close()
            p.stderr.close()
            self.assertEqual(p.wait(timeout=120), 0, err)
            self.assertIn(b'"permissionDecision": "allow"', out)


if __name__ == '__main__':
    unittest.main()
