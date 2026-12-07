"""Copy the committed tracked files into an empty folder, ready to become the public repo.

Usage: python tools/export_public.py <empty-folder>
Only files git tracks are copied, byte for byte from the commit, and the tree must have no uncommitted edits. Left out: trials/results/, .superpowers/,
symlinks, submodules, files git lists but that are missing on disk, and anything that resolves outside the repo.
The copy is then checked with check_public, using this repo's private terms. The allow: lines in the private list are
the owner's own and can mask terms by design. Nothing here runs git init, gh or a push.
"""
import shutil, subprocess, sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import check_public  # noqa: E402

LOCAL = check_public.LOCAL


def _git(root, *args):
    try:
        r = subprocess.run(['git', '-c', 'core.quotepath=off', *args], cwd=root, capture_output=True)
    except OSError as err:
        raise ValueError(f'could not run git: {err}') from err
    if r.returncode:
        stderr = r.stderr.decode('utf-8', 'replace').strip()
        if 'not a git repository' in stderr:
            raise ValueError(f'{root} is not a git repository')
        raise ValueError(f'git failed in {root}: {stderr}')
    return r.stdout


def export(target, root=ROOT):
    target, root = Path(target), Path(root)
    if target.exists():
        if not target.is_dir():
            raise ValueError(f'{target} is not a folder')
        if any(target.iterdir()):
            raise ValueError(f'{target} is not empty')
    # Everything that can refuse runs before the target is created, so a refusal leaves nothing behind.
    if _git(root, 'status', '--porcelain', '--untracked-files=no').strip():
        raise ValueError('commit or discard your changes first')
    records = [r for r in _git(root, 'ls-files', '-s', '-z').decode('utf-8').split('\0') if r]
    tracked = {r.split('\t', 1)[1] for r in records}
    if LOCAL in tracked:
        raise ValueError(f'the private word list {LOCAL} is tracked; untrack it first')
    repo = root.resolve()
    to_copy, left_out = [], []
    for record in records:
        meta, rel = record.split('\t', 1)
        (mode, sha, _), src = meta.split(), root / rel
        if mode == '120000' or src.is_symlink():
            left_out.append(f'{rel} (symlink)')
        elif mode == '160000':
            left_out.append(f'{rel} (submodule)')
        elif not src.resolve().is_relative_to(repo):
            left_out.append(f'{rel} (points outside the repo)')
        elif rel.startswith('trials/results/'):
            left_out.append(f'{rel} (trial results)')
        elif '.superpowers' in PurePosixPath(rel).parts:
            left_out.append(f'{rel} (local plan workspace)')
        elif not src.is_file():
            left_out.append(f'{rel} (missing on disk)')
        else:
            to_copy.append((rel, sha))
    target.mkdir(parents=True, exist_ok=True)
    for rel, sha in to_copy:  # the committed bytes, never the checkout, which may be edited or line-ending converted
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(_git(root, 'cat-file', 'blob', sha))
    # The allow lines live in the source root only, so give the copy an allow-only file while checking it.
    allow = [line for line in check_public.local_lines(root) if line.startswith('allow:')]
    if allow:
        (target / LOCAL).write_text('\n'.join(allow) + '\n', encoding='utf-8')
    try:
        found = check_public.problems(target, extra=check_public.local_terms(root))
    finally:
        (target / LOCAL).unlink(missing_ok=True)
    if found:
        raise ValueError('public content check failed; the copied files are kept for review:\n' + '\n'.join(found))
    return left_out


def main(argv, root=ROOT):
    if len(argv) != 2:
        print('usage: python tools/export_public.py <empty-folder>')
        return 2
    try:
        left_out = export(Path(argv[1]), root)
    except ValueError as err:
        print(err)
        return 1
    copied = sum(1 for f in Path(argv[1]).rglob('*') if f.is_file())
    print(f'copied {copied} file(s) to {argv[1]}')
    for item in left_out:
        print(f'left out: {item}')
    print('public content is clean')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
