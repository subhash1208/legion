"""tests/tmpdir.TempDir: the folder is removed after read-only files, after a failing test and after a failing setUpClass."""
import os, stat, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tmpdir import TempDir  # noqa: E402


class CleanupHelper(unittest.TestCase):
    def test_cleanup_removes_read_only_files_and_nested_folders(self):
        tmp = TempDir()
        nested = Path(tmp.name, 'a', 'b')
        nested.mkdir(parents=True)
        (nested / 'x').write_text('x')
        os.chmod(nested / 'x', stat.S_IREAD)
        tmp.cleanup()
        self.assertFalse(os.path.exists(tmp.name))

    def test_folder_is_removed_after_a_failing_test_when_cleaned_in_tear_down(self):
        class Failing(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                cls.tmp = TempDir(dir=Path(__file__).parent, prefix='_hooks_')
                (Path(cls.tmp.name) / 'f').write_text('x')

            @classmethod
            def tearDownClass(cls):
                cls.tmp.cleanup()

            def test_fails(self):
                self.fail('boom')

        result = unittest.TestResult()
        unittest.defaultTestLoader.loadTestsFromTestCase(Failing).run(result)
        self.assertEqual(len(result.failures), 1)
        self.assertFalse(os.path.exists(Failing.tmp.name))

    def test_folder_is_removed_when_set_up_class_fails_after_it_was_made(self):
        class SetupFails(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                cls.tmp = TempDir(dir=Path(__file__).parent, prefix='_hooks_')
                cls.addClassCleanup(cls.tmp.cleanup)
                raise RuntimeError('git is missing')

            def test_never_runs(self):
                pass

        result = unittest.TestResult()
        unittest.defaultTestLoader.loadTestsFromTestCase(SetupFails).run(result)
        self.assertEqual(len(result.errors), 1)
        self.assertFalse(os.path.exists(SetupFails.tmp.name))


if __name__ == '__main__':
    unittest.main()
