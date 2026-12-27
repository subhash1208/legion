"""Where Claude Code gets Solis from: comparing addresses, and moving the saved one to the present address without losing plugins.

Tried with claude 2.1.358: an address is refused while the entry saved in settings.json names another one. While the two differ, also
only in the branch or in the form (owner/repo or a URL), Claude Code ignores the marketplace and its plugins. Without an entry
everything keeps working, and adding the new address keeps every plugin. Removing the marketplace would uninstall them all."""
from __future__ import annotations
import copy, json, os, re, sys
from pathlib import Path
from typing import Mapping

from . import floor, update_check
from .claude_cli import ClaudeCli
from .paths import claude_home, solis_home
from .steps import Context

UNREADABLE = (floor.FloorError, OSError, ValueError)  # ValueError: not JSON or not UTF-8
FOLDERS = ('directory', 'file')  # the kinds of source on this computer


def _key(source: str) -> tuple[str, str | None]:
    """(repo or folder, branch) of a source, spelled one way for comparing."""
    s, ref = update_check.split_ref(source.strip())
    s = re.sub(r'^https://github\.com/', '', s.replace('\\', '/').rstrip('/').lower())
    return s[:-4] if s.endswith('.git') else s, ref


def same_source(a: str, b: str) -> bool:
    """Whether two sources name the same repo or folder (all of Solis's addresses are one); a pinned branch (#ref) is ignored."""
    a, b, own = _key(a)[0], _key(b)[0], update_check.OWN_REPOS
    return a == b or (a in own and b in own)


def outdated(have: str, want: str) -> bool:
    """Whether have is want under an older address or without want's branch. Another branch was chosen on purpose and is not outdated."""
    return same_source(have, want) and _key(have)[1] in (None, _key(want)[1]) and _key(have) != _key(want)


def without_entry(settings: dict) -> tuple[dict, bool]:
    """Settings without Solis's marketplace entry; an emptied extraKnownMarketplaces is dropped. (settings, whether removed)"""
    out = copy.deepcopy(settings)
    markets = out.get('extraKnownMarketplaces')
    if not isinstance(markets, dict) or 'legion' not in markets: return out, False
    del markets['legion']
    if not markets: del out['extraKnownMarketplaces']
    return out, True


def option(name: str) -> str:
    """An installer option as this system's setup script spells it: --auto-update, or -AutoUpdate for install.ps1."""
    return '-' + ''.join(word.title() for word in name.split('-')) if os.name == 'nt' else f'--{name}'


def github_source(source: str) -> dict:
    """The form in which Claude Code saves an owner/repo source."""
    repo, ref = update_check.split_ref(source)
    return {'source': 'github', 'repo': repo, **({'ref': ref} if ref else {})}


def saved_form(env: Mapping[str, str], in_use: str) -> dict | None:
    """The source to save for the address in use, exactly as Claude Code's own list has it; None for a folder or when it is not known."""
    known = _known(env).get('source')
    if in_use and isinstance(known, dict) and known.get('source') not in FOLDERS and _key(_saved_address({'source': known})) == _key(in_use):
        return known
    return github_source(in_use) if update_check.REPO.match(update_check.split_ref(in_use)[0]) else None


def _saved_address(entry) -> str:
    """The address a saved entry names; '' when it names none."""
    src = entry.get('source') if isinstance(entry, dict) else None
    if not isinstance(src, dict): return ''
    name = str(src.get('repo') or src.get('url') or src.get('path') or '')
    return name + (f'#{src["ref"]}' if name and src.get('ref') else '')


def _other_choice(entry, source: str) -> str:
    """What to do when the saved entry is someone's own choice, which Claude Code prefers over source; '' when it is not."""
    saved, src = _saved_address(entry), entry.get('source') if isinstance(entry, dict) else None
    remove = 'remove "legion" under extraKnownMarketplaces there'
    if saved and _key(saved) != _key(source) and not outdated(saved, source):
        return f'settings.json names another address for it, {saved}. To use that one, run the installer with ' \
               f'{option("marketplace-source")} {saved}. Otherwise {remove}'
    kind = src.get('source') if isinstance(src, dict) and not saved else None
    if isinstance(kind, str) and kind not in ('github', 'git', 'url', *FOLDERS):
        return f'settings.json has an entry of another kind for it, {kind}. To use Solis\'s own, {remove}'
    return ''


def save_settings(ctx: Context, path: Path, merged: dict) -> None:
    """Write Claude Code's settings, keeping a one-time backup of the user's original."""
    floor.backup_once(solis_home(ctx.env), path)
    floor.write_json_atomic(path, merged, user_file=True)


def _known(env: Mapping[str, str]) -> dict:
    """What Claude Code's own list says about Solis's marketplace; {} when it cannot be read."""
    try: found = json.loads((claude_home(env) / 'plugins' / 'known_marketplaces.json').read_text(encoding='utf-8'))['legion']
    except (OSError, ValueError, KeyError, TypeError): return {}
    return found if isinstance(found, dict) else {}


def with_branch(env: Mapping[str, str], listed: str) -> str:
    """The listed address with its branch; a claude that does not list the branch still keeps it in its own file."""
    if not listed or update_check.split_ref(listed)[1]: return listed
    source = _known(env).get('source')
    ref = source.get('ref') if isinstance(source, dict) else None
    return f'{listed}#{ref}' if isinstance(ref, str) and ref else listed


def auto_update_on(ctx: Context, settings: dict) -> bool:
    """Whether Claude Code updates Solis by itself: said in settings, or else in its own list, where its /plugin menu may save it."""
    markets = settings.get('extraKnownMarketplaces')
    entry = markets.get('legion') if isinstance(markets, dict) else None
    return (entry if isinstance(entry, dict) and 'autoUpdate' in entry else _known(ctx.env)).get('autoUpdate') is True


def _printable(text: str) -> str:
    """Text from outside with what this terminal cannot show replaced, so printing it never stops the installer."""
    code = getattr(sys.stdout, 'encoding', None) or 'utf-8'
    return text.encode(code, 'replace').decode(code, 'replace')


def reason(output: str) -> str:
    """The line of claude's error output that says what went wrong: git's own, else claude's, else the last one."""
    lines = [x for x in (line.strip(' \u2718') for line in output.splitlines()) if x]
    firsts = [next((x for x in lines if x.startswith(words)), '') for words in (('fatal:',), ('Failed to', 'Cannot'))]
    return _printable(next((x for x in [*firsts, *lines[-1:]] if x), '')[:200])


def add_solis(ctx: Context, cli: ClaudeCli, source: str) -> tuple[bool, str, str]:
    """Add Solis's marketplace at source, or move it there. (whether it is there now, why not, warning about the saved entry)

    The saved entry is taken out first. Its other keys come back afterwards with the new address, or all of it when nothing moved."""
    if ctx.options.dry_run: return cli.marketplace_add(source).code == 0, '', ''
    path = claude_home(ctx.env) / 'settings.json'
    try: settings = floor.read_settings(path)
    except UNREADABLE as e: return False, f'{path.name} could not be read: {e}', ''
    rest, found = without_entry(settings)
    entry = settings['extraKnownMarketplaces']['legion'] if found else None
    if _other_choice(entry, source): return False, _printable(_other_choice(entry, source)), ''
    auto, added, why, warning = auto_update_on(ctx, settings), False, '', ''
    try:
        if found: save_settings(ctx, path, rest)
        r = cli.marketplace_add(source)
        added = r.code == 0
        why = '' if added else reason(f'{r.err}\n{r.out}')
    except UNREADABLE as e:
        why = reason(str(e))
    finally:  # also when stopped with Ctrl+C
        now = with_branch(ctx.env, cli.marketplace_sources().get('legion', ''))  # what counts is the address really in use now
        if now and update_check.REPO.match(update_check.split_ref(source)[0]):
            (repo, ref), (want, want_ref) = _key(now), _key(source)
            added = repo == want and (ref == want_ref or (added and ref is None))  # None: the branch is not known
        if (found or auto) and not _put_back(ctx, path, {'legion': entry} if found else {}, source if added else now, added, auto):
            warning = ('Automatic updates may be off now. To turn them on, run the installer with ' + option('auto-update') + '.' if auto else
                       "Solis's saved marketplace entry could not be put back in settings.json. Solis works without it.")
    return added, why, warning


def _put_back(ctx: Context, path: Path, taken: dict, in_use: str, added: bool, auto: bool) -> bool:
    """Save the entry that belongs to the address now in use; taken holds the one taken out, if any. (whether that worked)

    It always names that address: with another one, or none, Claude Code would ignore Solis or even all settings."""
    entry = taken.get('legion')
    others = {k: v for k, v in entry.items() if k != 'source'} if isinstance(entry, dict) else {}
    form, src = saved_form(ctx.env, in_use), entry.get('source') if isinstance(entry, dict) else None
    fits = form and isinstance(src, dict) and all(src.get(k) == form.get(k) for k in ('source', 'repo', 'url', 'ref'))
    try:
        settings = floor.read_settings(path)
        markets = settings.get('extraKnownMarketplaces', {})
        if added:
            current = markets.get('legion') if isinstance(markets.get('legion'), dict) else {}
            wanted = {**current, **others, **({'autoUpdate': True} if auto else {})}
            if form and (wanted or taken): wanted['source'] = form
            if 'source' not in wanted: return True  # nothing to keep, or a folder Claude Code saved no entry for
        elif not taken: return True
        elif form and isinstance(entry, dict) and not fits:
            wanted = {**others, 'source': form}  # it did not fit before either, so Solis was switched off
        else: wanted = entry
        if 'legion' not in markets or markets['legion'] != wanted:
            markets['legion'] = wanted
            settings['extraKnownMarketplaces'] = markets
            save_settings(ctx, path, settings)
    except (*UNREADABLE, AttributeError, TypeError):
        return False
    return True
