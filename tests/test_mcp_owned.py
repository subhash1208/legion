"""MCP step records a memory server registered before, when its command runs from Legion's folder; not one from elsewhere."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from fake_claude import FakeClaude  # noqa: E402
from installer import mcp  # noqa: E402
from installer.steps import Context, Options  # noqa: E402
from installer.ui import Ui  # noqa: E402


class McpOwnedMemory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'First Last' / '.legion'

    def go(self, fake, **opts):
        ctx = Context(Ui(True, False, out=lambda t: None), fake, {'LEGION_HOME': str(self.home)}, Options(**opts))
        return mcp.step_mcp(ctx)

    def recorded(self):
        p = self.home / 'installed.json'
        return json.loads(p.read_text(encoding='utf-8')).get('mcp', []) if p.exists() else []

    def test_memory_registered_from_legion_home_is_recorded(self):
        self.go(FakeClaude(mcps=['memory'], commands={'memory': f'node {self.home}/app/mcp/memory/index.js'}))
        self.assertIn('memory', self.recorded())

    def test_dry_run_with_memory_registered_writes_no_record(self):
        self.go(FakeClaude(mcps=['memory'], commands={'memory': f'node {self.home}/app/mcp/memory/index.js'}), dry_run=True)
        self.assertFalse((self.home / 'installed.json').exists())

    def test_memory_registered_from_elsewhere_is_not_recorded(self):
        self.go(FakeClaude(mcps=['memory'], commands={'memory': 'node /elsewhere/memory/index.js'}))
        self.assertNotIn('memory', self.recorded())


if __name__ == '__main__':
    unittest.main()
