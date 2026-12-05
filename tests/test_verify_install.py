"""verify_install.handshake: a real stdio JSON-RPC initialize against tiny fake servers."""
import sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import verify_install  # noqa: E402

GOOD = '''import json, sys
sys.stdin.readline()
print(json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-06-18",
      "capabilities": {}, "serverInfo": {"name": "fake", "version": "1"}}}), flush=True)
'''
GARBAGE = 'import sys\nsys.stdin.readline()\nprint("not json at all", flush=True)\n'
SLEEPY = 'import time\ntime.sleep(30)\n'


class HandshakeTest(unittest.TestCase):
    def run_fake(self, source, timeout=60):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / 'fake_server.py'
            script.write_text(source, encoding='utf-8')
            return verify_install.handshake([sys.executable, str(script)], {}, timeout=timeout)

    def test_valid_initialize_result_passes(self):
        self.assertTrue(self.run_fake(GOOD))

    def test_garbage_then_exit_fails(self):
        self.assertFalse(self.run_fake(GARBAGE))

    def test_silent_server_times_out_quickly(self):
        start = time.monotonic()
        self.assertFalse(self.run_fake(SLEEPY, timeout=2))
        self.assertLess(time.monotonic() - start, 15)


class ServerConfigTest(unittest.TestCase):
    def test_missing_package_or_entry_is_a_plain_line_not_a_keyerror(self):
        for s in ({'entry': 'a.js'}, {'package': 'p'}, {}):
            self.assertIn('installer/data/mcp.json', verify_install.server_config_problem('x', s))
        self.assertIsNone(verify_install.server_config_problem('x', {'package': 'p', 'entry': 'a.js'}))
        self.assertFalse(verify_install.server_up('x', {}, 'x: Not checked'))  # no KeyError

    def test_missing_env_is_empty(self):
        self.assertFalse(verify_install.server_up('x', {'package': 'p', 'entry': 'a.js'}, 'x: failed'))


if __name__ == '__main__':
    unittest.main()
