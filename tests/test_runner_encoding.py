"""Runner decodes a child's output as UTF-8, whatever the Windows code page, and never raises on bad bytes."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from installer.runner import Runner

UTF8_CHILD = r"import sys; sys.stdout.buffer.write('\u2718 ok\n'.encode('utf-8')); sys.stderr.buffer.write('\u2718 err\n'.encode('utf-8'))"
BAD_BYTES_CHILD = r"import sys; sys.stdout.buffer.write(b'\xff')"


class RunnerEncodingTest(unittest.TestCase):
    def test_runner_decodes_utf8_stdout_and_stderr(self):
        r = Runner().run([sys.executable, '-c', UTF8_CHILD])
        self.assertEqual(r.code, 0)
        self.assertIn('\u2718 ok', r.out)
        self.assertIn('\u2718 err', r.err)

    def test_runner_replaces_undecodable_bytes_instead_of_raising(self):
        r = Runner().run([sys.executable, '-c', BAD_BYTES_CHILD])
        self.assertEqual(r.code, 0)
        self.assertIn('\ufffd', r.out)


if __name__ == '__main__':
    unittest.main()
