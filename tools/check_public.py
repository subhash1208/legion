"""Fail if anything private or secret-looking is in the repo.

Usage: python tools/check_public.py [root]   (default: the repo root)
Personal and company terms are never written here: put them, one per line,
in <root>/.public-check.local (gitignored). A line `allow: <exact text>` permits that text, such as
the repo's own address, while the term stays private everywhere else.
"""
import re, sys
from pathlib import Path

LOCAL = '.public-check.local'
SKIP_DIRS = {'.git', '__pycache__', '.superpowers'}  # .superpowers: local plan workspace, never committed

PATTERNS = {
    'user path': r'(?i)\b[a-z]:[\\/](users|projects)\b',
    'email': r'[\w.+-]+@[\w-]+\.(com|in|io|org|net)\b',
    'token': r'BBDC-[\w+/=-]{8,}|gh[pousr]_\w{30,}|\bsk-[\w-]{20,}|AKIA[0-9A-Z]{16}',
    'private key': r'-----BEGIN [A-Z ]*PRIVATE KEY',
}

EXPLAIN = {
    'user path': ('A path into a personal folder names the owner and their machine.',
                  'Use a relative path or a placeholder such as <project>.'),
    'email': ('An email address identifies a person and draws spam.',
              'Remove it or use an example.com address.'),
    'token': ('This looks like a live access token. Anyone who reads the repo can use it.',
              'Remove it, revoke the token, and load it from the environment instead.'),
    'private key': ('A private key gives access to whatever trusts it.',
                    'Remove it and rotate the key.'),
    'private term': ('This word is on the private list in ' + LOCAL + '.',
                     'Reword or remove it.'),
}


def local_lines(root):
    f = root / LOCAL
    if not f.is_file():
        return []
    lines = (line.strip() for line in f.read_text(encoding='utf-8').splitlines())
    return [line for line in lines if line and not line.startswith('#')]


def local_terms(root):
    return [line for line in local_lines(root) if not line.startswith('allow:')]


def local_allowed(root):
    return [line.removeprefix('allow:').strip() for line in local_lines(root) if line.startswith('allow:')]


def problems(root, extra=None):
    root = Path(root)
    terms = list(extra or []) + local_terms(root)
    allowed = re.compile('|'.join(map(re.escape, local_allowed(root))), re.I) if local_allowed(root) else None
    # Leading boundary only: a term also catches longer forms of itself, but not words that merely end with it.
    patterns = dict(PATTERNS, **({'private term': r'(?i)\b(' + '|'.join(map(re.escape, terms)) + ')'} if terms else {}))
    found = []
    for f in sorted(root.rglob('*')):
        rel = f.relative_to(root)
        if not f.is_file() or SKIP_DIRS & set(rel.parts) or rel.as_posix() == LOCAL:
            continue
        text = f'{rel.as_posix()}\n' + f.read_text(encoding='utf-8', errors='replace')
        for number, line in enumerate(text.splitlines()):  # line 0 is the file's own path
            line = allowed.sub('', line) if allowed else line
            found += [f'{rel.as_posix()}:{number} {kind}' for kind, p in patterns.items() if re.search(p, line)]
    return found


def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    found = problems(root)
    for item in found:
        kind = item.split(' ', 1)[1]
        why, fix = EXPLAIN[kind]
        print(f'WHAT: {item}\nWHY:  {why}\nFIX:  {fix}\n')
    print(f'{len(found)} problem(s) found' if found else 'public content is clean')
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
