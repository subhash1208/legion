"""Machine check for lite mode (spec 7.7): memory, disk type and CPU count. Every failure reads as unknown."""
from __future__ import annotations
import ctypes, os, re
from pathlib import Path, PurePath

LITE_RAM_GB = 8.0


def _win_ram() -> int:
    class Status(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                    ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong),
                    ('ullAvailPageFile', ctypes.c_ulonglong), ('ullTotalVirtual', ctypes.c_ulonglong),
                    ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
    s = Status()
    s.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.ullTotalPhys


def _ram_bytes(run, kind, meminfo, win_ram) -> int:
    try:
        if kind == 'windows':
            return int((win_ram or _win_ram)())
        if kind == 'macos':
            return int(run.run(['sysctl', '-n', 'hw.memsize'], timeout=30).out.strip())
        if meminfo is None:
            meminfo = Path('/proc/meminfo').read_text(errors='replace')
        return int(re.search(r'MemTotal:\s*(\d+)\s*kB', meminfo).group(1)) * 1024
    except Exception:
        return 0


def _disk(run, path: PurePath, kind: str) -> str:
    if kind == 'macos':
        return 'ssd'  # shortcut: every supported Mac ships an SSD; check diskutil if an external drive matters
    if kind == 'windows':
        letter = str(path)[:1].upper()
        if not letter.isalpha():
            return 'unknown'
        r = run.run(['powershell', '-NoProfile', '-Command',
                     f'(Get-Partition -DriveLetter {letter} | Get-Disk | Get-PhysicalDisk).MediaType'], timeout=60)
        media = r.out.strip().upper() if r.code == 0 else ''
        return {'HDD': 'hdd', 'SSD': 'ssd'}.get(media, 'unknown')
    if re.match(r'/mnt/[a-z](/|$)', str(path)):
        return 'unknown'  # a Windows drive seen from WSL
    src = run.run(['findmnt', '-no', 'SOURCE', '-T', str(path)], timeout=30)
    if src.code != 0 or not src.out.strip():
        return 'unknown'
    rota = run.run(['lsblk', '-ndo', 'ROTA', src.out.strip()], timeout=30)
    return {'1': 'hdd', '0': 'ssd'}.get(rota.out.strip() if rota.code == 0 else '', 'unknown')


def check(run, paths: list[PurePath], kind: str, *, meminfo: str | None = None, win_ram=None) -> dict:
    disks = []
    for p in paths:
        try: disks.append(_disk(run, p, kind))
        except Exception: disks.append('unknown')
    disk = 'hdd' if 'hdd' in disks else 'ssd' if disks and all(d == 'ssd' for d in disks) else 'unknown'
    return {'ram_gb': round(_ram_bytes(run, kind, meminfo, win_ram) / 2**30, 1), 'disk': disk, 'cpus': os.cpu_count() or 1}


def suggest_lite(m: dict) -> tuple[bool, str]:
    reasons = []
    if 0 < m.get('ram_gb', 0) <= LITE_RAM_GB:
        reasons.append(f'it has {LITE_RAM_GB:g} GB of memory or less ({m["ram_gb"]:g} GB)')
    if m.get('disk') == 'hdd':
        reasons.append('your files are on a spinning hard disk, which is slow')
    if not reasons:
        return False, 'This computer has room to run several agents at once.'
    return True, 'I suggest lite mode because ' + ' and '.join(reasons) + '.'
