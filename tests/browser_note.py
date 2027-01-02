"""One stderr line per real-browser test file, so a CI log shows whether the browser tests ran or were skipped."""
import os, sys


def ran(test_file, browser_path):
    print(f'[browser tests] {os.path.basename(test_file)}: ran with {browser_path}', file=sys.stderr, flush=True)


def skipped(test_file, reason):
    print(f'[browser tests] {os.path.basename(test_file)}: skipped: {reason}', file=sys.stderr, flush=True)
