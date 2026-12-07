"""A TemporaryDirectory that ignores cleanup errors (a hook or Windows can still hold a file); the 3.10+ keyword is missing on 3.9."""
from __future__ import annotations

import os, shutil, tempfile


class TempDir(tempfile.TemporaryDirectory):
    def cleanup(self):
        self._finalizer.detach()
        if os.path.exists(self.name):
            shutil.rmtree(self.name, ignore_errors=True)
