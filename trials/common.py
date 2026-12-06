"""Small helpers shared by the trial scripts."""
from __future__ import annotations
import re
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / 'results'


def readme_command(folder: Path, section: str) -> str | None:
    """The first line of the first fenced block, else the first backticked text, under `## <section>` in README.md."""
    try:
        text = (Path(folder) / 'README.md').read_text(encoding='utf-8')
    except OSError:
        return None
    body = None
    for part in re.split(r'(?m)^## +', text)[1:]:
        head, _, rest = part.partition('\n')
        if head.strip().lower() == section.strip().lower():
            body = rest
            break
    if body is None:
        return None
    fenced = re.search(r'```[^\n]*\n(.*?)```', body, re.S)
    if fenced:
        lines = [x.strip() for x in fenced.group(1).splitlines() if x.strip()]
        return lines[0] if lines else None
    ticked = re.search(r'`([^`\n]+)`', body)
    return ticked.group(1).strip() if ticked else None


def done_count(state: dict | None) -> int:
    return sum(1 for s in (state or {}).get('stages', []) if s.get('status') == 'done')
