"""Makes a folder link for tests: a symlink, or a junction on Windows. A test is skipped when the system refuses."""
import os, subprocess


def make_link(test, link, target):
    """Creates target as a folder and link pointing at it; skips the test when no link can be made."""
    target.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        try: os.symlink(target, link, target_is_directory=True)
        except OSError as e: test.skipTest(f'no symlink rights here: {e}')
    elif subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)], capture_output=True).returncode:
        test.skipTest('no junction rights here')
