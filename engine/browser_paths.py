"""Path checks for `solis browser`: a network path is refused before it is touched, and links are read one at a time."""
from __future__ import annotations
import os, re, stat
from pathlib import Path

NETWORK = re.compile(r'[\\/]{2}')  # \\host, //host, \\?\ and \\.\ all start with two slashes
LINK_TAGS = (0xA000000C, 0xA0000003)  # Windows reparse tags of a symlink and a junction
MAX_HOPS = 40  # a longer chain of links is refused


def is_network(text: str) -> bool:
    """True for a path that starts with two slashes of either kind; resolving it would open a share."""
    return NETWORK.match(text) is not None


def link_target(path: Path) -> str | None:
    """Where a symlink or junction at path points, read without following it; None when path is not one."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_reparse_tag', 0) in LINK_TAGS:
        return os.readlink(path)
    return None


def real_local(text: str) -> Path | None:
    """The path with each link read by readlink, so no share is opened; None when refused or unreadable."""
    if is_network(text) or '://' in text or '\0' in text:  # a URL-like text is never a file; refused before any access
        return None
    try:
        todo = list(Path(os.getcwd(), text).parts)  # '..' stays in place and is applied to the real folder above it
        cur, hops = Path(todo.pop(0)), 0
        while todo:
            name = todo.pop(0)
            if name == '..':
                cur = cur.parent
                continue
            nxt = cur / name
            target = link_target(nxt)
            if target is None:
                cur = nxt
                continue
            hops += 1
            if target.startswith('\\\\?\\') and not target[4:].upper().startswith('UNC\\'):
                target = target[4:]  # a junction reads back as \\?\C:\... for a local folder
            if hops > MAX_HOPS or is_network(target):
                return None
            todo[:0] = list(Path(target).parts)
            if Path(target).is_absolute():
                cur = Path(todo.pop(0))
        return cur
    except (OSError, ValueError):
        return None


def inside(path: str | Path, root: Path) -> bool:
    """True when path, with its links followed safely, is root or a file or folder under it."""
    real, base = real_local(str(path)), real_local(str(root))
    return real is not None and base is not None and real.is_relative_to(base)


def named_inside(text: str, root: Path) -> bool:
    """True when the path as written, links not followed, is root or under it."""
    path, base = os.path.normcase(os.path.abspath(text)), os.path.normcase(os.path.abspath(str(root)))
    return path == base or path.startswith(base.rstrip(os.sep) + os.sep)
