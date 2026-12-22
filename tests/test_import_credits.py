"""tools/import_aidlc.py writes CREDITS to docs/credits.md; the two must not drift apart."""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import import_aidlc  # noqa: E402


class ImportCredits(unittest.TestCase):
    def test_credits_constant_equals_credits_page(self):
        page = (ROOT / 'docs' / 'credits.md').read_text(encoding='utf-8')
        self.assertEqual(import_aidlc.CREDITS, page)


if __name__ == '__main__':
    unittest.main()
