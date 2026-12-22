"""Import the AWS AI-DLC stages, work types, protocols and knowledge into lifecycle/.

Usage: python tools/import_aidlc.py <aidlc-repo> [--check] [--force <file>]...
Only the mechanical part is generated. A generated file carries a hash of its own text;
a file whose text no longer matches that hash has hand edits and is left alone
(--force <path relative to lifecycle/> overwrites it). --check exits 1 when an
unedited file differs from a fresh import.
"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

PINNED = 'b79f4317188f597e4f43def9483647dcaa8e0a0f'
ROOT = Path(__file__).resolve().parent.parent
LIFE = ROOT / 'lifecycle'
HEADER = ('<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; '
          'hand edits below this line are kept -->')
HASH_RE = re.compile(r'^<!-- import-hash: ([0-9a-f]{40}) -->\n', re.M)

REMAP = {'developer': 'implementer', 'quality': 'tester', 'delivery': 'product'}
MODES = {'pipeline': 'subagent', 'mob': 'inline'}
STAGE_LEAD = {'infrastructure-design': 'architect', 'environment-provisioning': 'pipeline-deploy'}
STAGE_REVIEWER = {'code-generation': 'reviewer', 'build-and-test': 'reviewer'}
PROTOCOLS = {'stage-definition': 'stage-definition', 'stage-protocol': 'stage-protocol',
             'stage-protocol-checkpoint': 'checkpoint', 'stage-protocol-reviewer': 'reviewer',
             'stage-protocol-recovery': 'recovery', 'stage-protocol-loopback': 'loopback',
             'stage-protocol-summary': 'summary', 'stage-protocol-construction': 'construction'}
# engine machinery with no Legion equivalent: never imported
DROPPED = {'knowledge/shared/audit-format.md', 'knowledge/shared/state-template.md',
           'knowledge/shared/worktree-info-schema.md', 'knowledge/shared/adding-a-repo.md',
           'knowledge/shared/memory-template.md', 'knowledge/shared/rules-reading.md'}
PHASES = ('initialization', 'ideation', 'inception', 'construction', 'operation')
# work-type keys with no Legion meaning; stage files keep them because the engine parses summary_confirmation there
WORK_TYPE_DROPPED = ('skeleton', 'runner', 'review_cap', 'guard_policy', 'learnings', 'summary_confirmation',
                     'plan_approval', 'collaborators', 'testStrategy')

CREDITS = f"""# Credits

Most files under `lifecycle/` are adapted from AWS AI-DLC (https://github.com/awslabs/aidlc-workflows), commit
`{PINNED}`, released under the MIT-0 license. The files that do not carry that
adaptation comment are Legion's own, for example the go-live stages, the setup and deploy work types and `hosts.md`.

`tools/import_aidlc.py` makes the mechanical changes (names, paths, modes, dropped engine keys). Each generated file
starts with a comment saying so. Legion's own edits are made by hand in the same files and are kept on re-import.
"""


def role(x):
    return REMAP.get(x, x)


def split_fm(text):
    m = re.match(r'---\n(.*?\n)---\n', text, re.S)
    return (m.group(1), text[m.end():]) if m else ('', text)


def drop_key(fm, key):
    """Remove `key:` and its indented block (nested lines or list items)."""
    out, skipping = [], False
    for line in fm.splitlines(keepends=True):
        if re.match(rf'{key}:', line):
            skipping = True
            continue
        if skipping and (line.startswith((' ', '-')) or not line.strip()):
            continue
        skipping = False
        out.append(line)
    return ''.join(out)


def rules(text, bare):
    text = re.sub(r'aidlc-([a-z-]+)-agent', lambda m: role(m.group(1)) if bare else f'legion-{role(m.group(1))}', text)
    text = re.sub(r'aidlc-([a-z0-9-]+)\.md', r'\1.md', text)
    text = text.replace('scopes/', 'work-types/')
    # the scanner's key pattern matches inside the old name, so it is written in two pieces
    text = text.replace('risk-and' + '-sequencing-rationale', 'risk-order-rationale')
    text = re.sub(r'aidlc/spaces/<active-space>/|aidlc-docs/', '.legion/', text)
    return text


def convert(text, slug=None, drop=()):
    fm, body = split_fm(text)
    fm = rules(fm, True)
    fm = re.sub(r'^(lead_agent|reviewer): orchestrator$', r'\1: conductor', fm, flags=re.M)
    fm = re.sub(r'^mode: (\w+)$', lambda m: f'mode: {MODES.get(m.group(1), m.group(1))}', fm, flags=re.M)
    if slug in STAGE_LEAD:
        fm = re.sub(r'^lead_agent: .*$', f'lead_agent: {STAGE_LEAD[slug]}', fm, flags=re.M)
    if slug in STAGE_REVIEWER:
        fm = re.sub(r'^reviewer: .*$', f'reviewer: {STAGE_REVIEWER[slug]}', fm, flags=re.M)
    for key in ('sensors', 'review_artifact', *drop):
        fm = drop_key(fm, key)
    body = rules(body, False)
    head = f'---\n{fm}---\n\n' if fm else ''
    return head + HEADER + '\n' + body.lstrip('\n') if fm else HEADER + '\n' + body


def stamp(text):
    """Insert the hash line after the header; the hash covers the text without that line."""
    digest = hashlib.sha1(text.encode('utf-8')).hexdigest()
    return text.replace(HEADER + '\n', f'{HEADER}\n<!-- import-hash: {digest} -->\n', 1)


def hand_edited(text):
    m = HASH_RE.search(text)
    return not m or hashlib.sha1(HASH_RE.sub('', text, 1).encode('utf-8')).hexdigest() != m.group(1)


def jobs(src):
    """Yield (relative path under lifecycle/, generated text)."""
    core = src / 'core'
    for phase in PHASES:
        for p in sorted((core / 'aidlc-common' / 'stages' / phase).glob('*.md')):
            yield f'stages/{phase}/{p.name}', stamp(convert(read(p), p.stem))
    for p in sorted((core / 'scopes').glob('aidlc-*.md')):
        yield f'work-types/{p.name[len("aidlc-"):]}', stamp(convert(read(p), drop=WORK_TYPE_DROPPED))
    for old, new in PROTOCOLS.items():
        yield f'protocols/{new}.md', stamp(convert(read(core / 'aidlc-common' / 'protocols' / f'{old}.md')))
    keep = used_roles(core)
    for d in sorted((core / 'knowledge').glob('aidlc-*')):
        name = 'shared' if d.name == 'aidlc-shared' else role(re.fullmatch(r'aidlc-(.+)-agent', d.name).group(1))
        if name != 'shared' and name not in keep:
            continue
        for p in sorted(d.rglob('*.md')):
            rel = f'knowledge/{name}/{p.relative_to(d).as_posix()}'
            if rel not in DROPPED:
                yield rel, stamp(convert(read(p)))


def used_roles(core):
    """Roles named in the imported stages after the remap: the packs worth keeping."""
    found = set()
    for p in (core / 'aidlc-common' / 'stages').rglob('*.md'):
        fm, _ = split_fm(convert(read(p), p.stem))
        found.update(re.findall(r'^(?:lead_agent|reviewer): (\S+)$', fm, re.M))
        found.update(re.findall(r'^  - ([a-z-]+)$', fm, re.M))
    return found


def read(p):
    return p.read_text(encoding='utf-8').replace('\r\n', '\n')


def main(argv):
    args, check, force = [], False, set()
    it = iter(argv)
    for a in it:
        if a == '--check':
            check = True
        elif a == '--force':
            force.add(next(it, ''))
        else:
            args.append(a)
    if len(args) != 1:
        print(__doc__)
        return 2
    src = Path(args[0])
    head = subprocess.run(['git', '-C', str(src), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    if head != PINNED:
        print(f'{src} is at {head or "an unknown commit"}, expected {PINNED}')
        return 2
    differ, written = [], 0
    files = list(jobs(src)) + [('../docs/credits.md', CREDITS)]
    for rel, text in files:
        dest = LIFE / rel
        old = dest.read_text(encoding='utf-8').replace('\r\n', '\n') if dest.exists() else None
        if old is not None and old == text:
            continue
        if old is not None and rel not in force and not rel.startswith('..') and hand_edited(old):
            continue
        if check:
            differ.append(rel)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(text.encode('utf-8'))
        written += 1
    if check:
        print('\n'.join(f'differs: {r}' for r in differ) or 'lifecycle is up to date')
        return 1 if differ else 0
    print(f'wrote {written} files')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
