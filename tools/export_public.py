"""Copy the tracked files into an empty folder, ready to become the public repo.

Usage: python tools/export_public.py <empty-folder>
Only files git tracks are copied. trials/results/ and .superpowers/ are left out, and so is any file git lists but
is missing on disk. The copy is then checked with check_public, using this repo's private terms and allow lines.
It never runs git init, gh or a push.
"""
import shutil, subprocess, sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import check_public  # noqa: E402

LOCAL = check_public.LOCAL


def export(target, root=ROOT):
    target = Path(target)
    if target.exists():
        if not target.is_dir():
            raise ValueError(f'{target} is not a folder')
        if any(target.iterdir()):
            raise ValueError(f'{target} is not empty')
    else:
        target.mkdir(parents=True)
    listed = subprocess.run(['git', '-c', 'core.quotepath=off', 'ls-files', '-z'], cwd=root, check=True,
                            capture_output=True).stdout
    left_out = []
    for rel in filter(None, listed.decode('utf-8').split('\0')):
        if rel.startswith('trials/results/'):
            left_out.append(f'{rel} (trial results)')
        elif '.superpowers' in PurePosixPath(rel).parts:
            left_out.append(f'{rel} (local plan workspace)')
        elif not (root / rel).is_file():
            left_out.append(f'{rel} (missing on disk)')
        else:
            dst = target / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / rel, dst)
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
