"""The environment every hook subprocess in the tests gets: a temp LEGION_HOME, never the real one (a guard's ask writes there)."""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

_BASE = Path(tempfile.mkdtemp(prefix='legion-test-home-'))
atexit.register(shutil.rmtree, str(_BASE), True)
TEST_HOME = _BASE / 'home'
TEST_HOME.mkdir()
TEST_LEGION_HOME = _BASE / 'legion-home'


def hook_env(**extra):
    """os.environ with LEGION_HOME pointed at the test folder; extra keys win."""
    env = {**os.environ, 'LEGION_HOME': str(TEST_LEGION_HOME), 'LEGION_NO_UPDATE_CHECK': '1'}  # no network from a hook test
    env.update(extra)
    return env
