"""Fingerprints of the project's code files, kept as versions, and the document fingerprints the stamps point at."""
from __future__ import annotations
import hashlib, itertools, json, os, re, subprocess, sys
from pathlib import Path

from engine import setup, state
from installer.floor import write_atomic

MAX_BYTES = 1 << 20
MAX_FILES = 20000  # at this many files the version is unknown
WALK_DEPTH = 40  # folders deep, for the walk without git; setup.has_code keeps its own limit
GIT_TIMEOUT = 10  # seconds; a slow git falls back to the walk
STAMPS = 'documents.json'
VERSIONS = 'code-versions'
MORE_SUFFIXES = {'.cob', '.cbl', '.cpy', '.f', '.f90', '.f95', '.for', '.pas', '.dpr', '.adb', '.ads', '.erl', '.hrl',
                 '.hs', '.ml', '.mli', '.fsx', '.nim', '.sv', '.vhd', '.vhdl', '.sol', '.jl', '.lisp', '.cl', '.scm',
                 '.rkt', '.tcl', '.awk', '.bash', '.zsh', '.fish', '.vbs', '.ahk', '.gd', '.cls', '.trigger', '.abap',
                 '.asm', '.s', '.wgsl', '.glsl', '.hlsl', '.ejs', '.hbs', '.erb', '.j2', '.jinja', '.twig', '.liquid',
                 '.pug', '.haml', '.styl', '.jsp', '.aspx', '.asp', '.ascx', '.xaml', '.cljs', '.cljc', '.edn', '.hx',
                 '.cr', '.d', '.rmd', '.qml', '.pyx', '.pxd', '.ino'}
KEPT_SUFFIXES = setup.CODE_SUFFIXES | MORE_SUFFIXES | {'.html', '.htm', '.css', '.scss', '.less', '.json', '.yaml', '.yml', '.toml',
                                       '.xml', '.gradle', '.csproj', '.graphql', '.proto', '.prisma', '.lua', '.kts',
                                       '.r', '.zig', '.astro', '.razor', '.cshtml', '.bat', '.cmd', '.psm1', '.ipynb',
                                       '.m', '.mm', '.pl', '.groovy', '.clj', '.fs', '.vb', '.sass', '.mdx'}
KEPT_NAMES = {'Dockerfile', 'Makefile', 'requirements.txt', 'Gemfile', 'go.mod'}
LOCK_SUFFIXES = ('.lock', '-lock.json', '-lock.yaml', '-lock.yml', '.lock.json')
GIT_SKIP = {'.git', '.solis', '.legion', '.claude', 'node_modules', 'vendor', '.venv', 'venv', '__pycache__'}
WALK_SKIP = setup.SKIP_DIRS | {'.mypy_cache', '.pytest_cache', '.ruff_cache', '.nuxt', '.turbo', '.svelte-kit', '.cache',
                               'coverage', '.idea', '.vscode', 'obj', 'bin', 'out', 'tmp'}
KEY_WORDS = ('credential', 'secret', 'serviceaccount', 'privatekey', 'adminsdk', 'apikey', 'keystore')
TOKEN_WORDS = ('token', 'password')
TOKEN_SUFFIXES = ('.json', '.yaml', '.yml', '.toml', '.xml')
VERSION = re.compile(r'[0-9a-f]{16}')


def _norm(name: str) -> str:
    return re.sub(r'[-_. ]', '', name.lower())


def _key_name(name: str) -> bool:
    """True for a name that looks like a key or a password file; such a file is never opened."""
    low, norm = name.lower(), _norm(name)
    if low.startswith('.env') or any(w in norm for w in KEY_WORDS):
        return True
    return low.endswith(TOKEN_SUFFIXES) and any(w in norm for w in TOKEN_WORDS)


def _kept(name: str) -> bool:
    """True for a code file name: not a lock file, not a key, and of a kept type."""
    low = name.lower()
    if _key_name(name) or low.endswith(LOCK_SUFFIXES) or name == 'go.sum':
        return False
    return Path(name).suffix.lower() in KEPT_SUFFIXES or name in KEPT_NAMES


def _secret_folder(name: str) -> bool:
    norm = _norm(name)
    return 'secret' in norm or 'credential' in norm


def _utf8(text: str) -> str:
    return text.encode('utf-8', 'backslashreplace').decode('utf-8')


def _hash(data: bytes) -> str:
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()[:16]


def _code_digest(path: Path) -> str | None:
    """The digest of one code file; None when it is a link or gone. Raises OSError when it cannot be read."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        st = path.stat()
        if st.st_size > MAX_BYTES:  # a big file counts by its size and modification time
            return hashlib.sha256(f'{st.st_size}:{st.st_mtime_ns}'.encode('ascii')).hexdigest()[:16]
        return _hash(path.read_bytes())
    except FileNotFoundError:  # gone since it was listed: it counts as deleted
        return None


def document_digest(project, rel: str) -> str | None:
    """The short sha256 of a document's contents with no size limit; a link is followed only inside the project."""
    root = Path(project).resolve()
    try:
        path = (root / rel).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return None
        return _hash(path.read_bytes())
    except (OSError, ValueError):
        return None


def _listed(root: Path) -> tuple[list, bool]:
    """The paths git lists for the work tree (ignored files left out) and whether git gave them; else the walk."""
    try:
        run = subprocess.run(['git', '-c', 'core.fsmonitor=false', 'ls-files', '-co', '--exclude-standard', '-z'],
                             cwd=root, capture_output=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        run = None
    if run is not None and run.returncode == 0:  # an empty listing means a parent repository ignores this folder
        listed = [p.rstrip('/') for p in run.stdout.decode('utf-8', 'surrogateescape').split('\0') if p]
        if listed:
            return listed, True
    walked = itertools.islice(setup.code_files(root, keep=_kept, skip=WALK_SKIP, depth=WALK_DEPTH), MAX_FILES + 1)
    return [p.relative_to(root).as_posix() for p in walked], False


def _scan(root: Path, prefix: str, seen: set, out: dict) -> bool:
    """Add the code files under root to out, keyed by the whole path; False when the version is unknown."""
    real = os.path.realpath(root)
    if real in seen:  # a link back to a folder already read
        return True
    seen.add(real)
    listed, from_git = _listed(root)
    skip = GIT_SKIP if from_git else WALK_SKIP
    for rel in listed:
        key, full = prefix + rel, root / rel
        whole = key.split('/')  # the rules look at the whole path, so a nested repository is covered too
        if full.is_dir() and not full.is_symlink() and not setup.is_junction(full):  # a nested repository or submodule
            if not any(p in skip for p in whole) and not _scan(full, key + '/', seen, out):
                return False
            continue
        if any(p in skip for p in whole[:-1]) or not _kept(whole[-1]):
            continue
        # a config file in a secrets or credentials folder is never opened; source files there are code
        if whole[-1].lower().endswith(TOKEN_SUFFIXES) and any(_secret_folder(p) for p in whole[:-1]):
            continue
        try:
            d = _code_digest(full)
        except OSError as exc:
            print(f'Warning: {_utf8(key)} could not be read ({exc}), so the code version is unknown.', file=sys.stderr)
            return False
        if d is not None:
            if len(out) >= MAX_FILES:
                print('Warning: too many code files to compare documents.', file=sys.stderr)
                return False
            out[_utf8(key)] = d
    return True


def _folder(project) -> Path:
    return state.folder(project) / VERSIONS


def files(project) -> dict[str, str] | None:
    """Relative posix path to digest for each code file; None when the folder has too many files to tell."""
    out = {}
    return out if _scan(Path(project), '', set(), out) else None


def version_id(files: dict) -> str:
    """The 16-hex id of a file list: the same files always give the same id."""
    return hashlib.sha256(json.dumps(sorted(files.items())).encode('utf-8')).hexdigest()[:16]


def read_stamps(project) -> dict:
    """The stamps file as {path inside the Solis folder: stamp}; broken or missing reads as none."""
    try:
        data = json.loads((state.folder(project) / STAMPS).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_stamps(project, data: dict) -> None:
    write_atomic(state.folder(project) / STAMPS, json.dumps(data, indent=2, sort_keys=True) + '\n')


def _stamped_versions(project) -> set[str]:
    return {s['version'] for s in read_stamps(project).values()
            if isinstance(s, dict) and isinstance(s.get('version'), str)}


def save(project, files: dict) -> str:
    """Write this file list as a version once, then delete every version no stamp names. Returns the id."""
    vid = version_id(files)
    folder = _folder(project)
    if not (folder / f'{vid}.json').exists():
        write_atomic(folder / f'{vid}.json', json.dumps({'files': files}, sort_keys=True))
    keep = _stamped_versions(project) | {vid}
    for f in folder.glob('*.json'):
        if VERSION.fullmatch(f.stem) and f.stem not in keep:
            f.unlink()
    return vid


def load(project, version) -> dict | None:
    """The file list of a saved version, or None when it is not on disk."""
    if not VERSION.fullmatch(str(version)):
        return None
    try:
        data = json.loads((_folder(project) / f'{version}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    files = data.get('files') if isinstance(data, dict) else None
    return files if isinstance(files, dict) else None


def changed(project, version, now: dict) -> list[str] | None:
    """Paths added, changed or deleted since that version, sorted; None when the version is not on disk."""
    old = load(project, version)
    if old is None:
        return None
    return sorted(p for p in old.keys() | now.keys() if old.get(p) != now.get(p))
