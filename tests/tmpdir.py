"""A TemporaryDirectory that ignores cleanup errors (a hook or Windows can still hold a file); the 3.10+ keyword is missing on 3.9."""
from __future__ import annotations

import os, shutil, stat, tempfile
from pathlib import Path


def _unlock(func, path, _exc):
    """rmtree handler: a read-only file (git objects on Windows) is made writable and removed; anything else is skipped."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


class TempDir(tempfile.TemporaryDirectory):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = str(Path(self.name).resolve())  # the long spelling: Windows TEMP may be a short name such as RUNNER~1

    def cleanup(self):
        self._finalizer.detach()
        if os.path.exists(self.name):
            shutil.rmtree(self.name, onerror=_unlock)
