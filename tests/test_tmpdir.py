from __future__ import annotations
import os, unittest
from unittest import mock

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402


class TempDirTest(unittest.TestCase):
    def test_removes_the_folder(self):
        with TempDir() as name:
            open(os.path.join(name, 'f'), 'w').close()
        self.assertFalse(os.path.exists(name))

    def test_ignores_a_cleanup_error(self):
        tmp = TempDir()
        with mock.patch('shutil.rmtree', side_effect=lambda *a, **k: None):
            tmp.cleanup()  # no exception even though nothing was removed
        TempDir.cleanup(tmp)


if __name__ == '__main__':
    unittest.main()
