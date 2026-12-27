"""Step: add the marketplaces and install Solis's plugins. Existing ones are left alone."""
from __future__ import annotations
import copy, json, re
from pathlib import Path

from . import floor, receipt, update_check
from .claude_cli import ClaudeCli
from .paths import claude_home, solis_home
from .steps import Context, Outcome, Status, Step

DATA = json.loads((Path(__file__).parent / 'data' / 'plugins.json').read_text(encoding='utf-8'))
OLD_PLUGINS = ('legion@legion', 'legion-full@legion')


def plan(installed_ids: set[str], marketplaces: set[str], wanted: list[str]) -> tuple[list[str], list[str]]:
    """(marketplace names to add, plugin ids to install), in order, skipping what is already there."""
    todo = [p for p in wanted if p not in installed_ids and not same_name(p, installed_ids)]
    adds = list(dict.fromkeys(m for m in (p.rsplit('@', 1)[1] for p in todo) if m not in marketplaces))
    return adds, todo


def same_name(plugin_id: str, installed_ids: set[str]) -> str | None:
    """The installed id with the same plugin name from another marketplace, if any (it is left alone)."""
    name = plugin_id.rsplit('@', 1)[0]
    return next((i for i in sorted(installed_ids) if i != plugin_id and i.rsplit('@', 1)[0] == name), None)


def same_source(a: str, b: str) -> bool:
    """Whether two sources name the same repo or folder (Solis's two addresses are one); a pinned branch (#ref) is ignored."""
    def norm(s: str) -> str:
        s = update_check.split_ref(s.strip())[0].replace('\\', '/').rstrip('/').lower()
        s = re.sub(r'^https://github\.com/', '', s)
        s = s[:-4] if s.endswith('.git') else s
        return update_check.OWN_REPOS[0] if s in update_check.OWN_REPOS else s
    return norm(a) == norm(b)


def merge_auto_update(settings: dict, source: str) -> tuple[dict, bool]:
    """Settings with Solis's marketplace set to auto-update, keeping any source already there. (settings, whether changed)"""
    repo, ref = update_check.split_ref(source)
    out = copy.deepcopy(settings)
    markets = out.setdefault('extraKnownMarketplaces', {})
    if not isinstance(markets, dict):
        raise floor.FloorError('"extraKnownMarketplaces" is not an object')
    entry = markets.setdefault('legion', {})
    if not isinstance(entry, dict):
        raise floor.FloorError('"extraKnownMarketplaces.legion" is not an object')
    entry.setdefault('source', {'source': 'github', 'repo': repo, **({'ref': ref} if ref else {})})
    if entry.get('autoUpdate') is True: return out, False
    entry['autoUpdate'] = True
    return out, True


def unmerge_auto_update(settings: dict) -> tuple[dict, bool]:
    """Settings without Solis's marketplace entry; an emptied extraKnownMarketplaces is dropped. (settings, whether removed)"""
    out = copy.deepcopy(settings)
    markets = out.get('extraKnownMarketplaces')
    if not isinstance(markets, dict) or 'legion' not in markets: return out, False
    del markets['legion']
    if not markets: del out['extraKnownMarketplaces']
    return out, True


def _save_settings(ctx: Context, path: Path, merged: dict) -> None:
    """Write Claude Code's settings, keeping a one-time backup of the user's original."""
    floor.backup_once(solis_home(ctx.env), path)
    floor.write_json_atomic(path, merged, user_file=True)


def repin_saved_source(ctx: Context, source: str) -> str | None:
    """Point a saved settings entry for Solis's repo at our ref, so marketplace add is not refused. Note line; None on failure."""
    repo, ref = update_check.split_ref(source)
    if not ref or not update_check.REPO.match(repo): return ''
    path = claude_home(ctx.env) / 'settings.json'
    try:
        settings = floor.read_settings(path)
        markets = settings.get('extraKnownMarketplaces')
        entry = markets.get('legion') if isinstance(markets, dict) else None
        src = entry.get('source') if isinstance(entry, dict) else None
        if not isinstance(src, dict) or not same_source(str(src.get('repo', '')), repo) or src.get('ref') == ref: return ''
        if ctx.options.dry_run: return f"Would point Solis's saved marketplace entry in settings.json at {source}."
        merged = copy.deepcopy(settings)
        merged['extraKnownMarketplaces']['legion']['source'] = {**src, 'source': 'github', 'repo': repo, 'ref': ref}
        _save_settings(ctx, path, merged)
    except (floor.FloorError, OSError, UnicodeDecodeError):
        return None
    return f"Pointed Solis's saved marketplace entry in settings.json at {source}."


def offer_auto_update(ctx: Context, source: str) -> str:
    """One note line on Claude Code's automatic updates for Solis; asks, applies or stays quiet as the options say."""
    if not update_check.REPO.match(update_check.split_ref(source)[0]): return ''  # a local or non-GitHub source has no marketplace to update
    path, ui, opts = claude_home(ctx.env) / 'settings.json', ctx.ui, ctx.options
    try:
        settings = floor.read_settings(path)
        markets = settings.get('extraKnownMarketplaces')
        if isinstance(markets, dict) and isinstance(markets.get('legion'), dict) and markets['legion'].get('autoUpdate') is True:
            return ''
        want = opts.auto_update or (ui.interactive and not ui.assume_yes and ui.ask_yes_no(
            'Keep Solis up to date automatically? Claude Code will download new Solis versions in the background.'))
        if not want:
            return ('Automatic updates are off. Solis will tell you when a new version is out. '
                    'To turn them on later: run the installer with --auto-update.')
        if opts.dry_run: return 'Would turn on automatic updates for Solis.'
        _save_settings(ctx, path, merge_auto_update(settings, source)[0])
        receipt.note(solis_home(ctx.env), auto_update=('legion' not in (markets or {})) or None)
    except (floor.FloorError, OSError, UnicodeDecodeError) as e:
        return f'Could not turn on automatic updates ({e}). You can turn them on in Claude Code: /plugin, Marketplaces, legion.'
    return ('Automatic updates are on: Claude Code downloads new Solis versions in the background. '
            'After one arrives, ask Claude to update Solis, or run solis update in your own terminal, to refresh the solis command.')


def update_old(cli: ClaudeCli, present: set[str]) -> list[str]:
    """Update the old legion plugins still installed. They are never removed: an old copy from claude.ai would come back."""
    notes = []
    for pid in OLD_PLUGINS:
        if pid in present and cli.plugin_update(pid).code != 0:
            notes.append(f'The old legion plugin could not be updated, so questions may come twice. Run: claude plugin update {pid}')
    return notes


def step_plugins(ctx: Context) -> Outcome:
    cli, ui, opts = ClaudeCli(ctx.run), ctx.ui, ctx.options
    optional = DATA['optional']
    extras, notes = [], []
    have = cli.plugin_ids()
    for name in opts.with_optional:
        if name in optional: extras.append(optional[name])
        else: notes.append(f'Unknown extra: {name}')
    if not opts.with_optional:
        if ui.interactive and not ui.assume_yes:
            for name, pid in optional.items():
                if pid not in have and not same_name(pid, have) and ui.ask_yes_no(f'Also install {name}? (optional)'): extras.append(pid)
        else:
            notes.append(f'Optional extras not installed. To add them: --with {",".join(optional)}')
    sources = {**DATA['marketplaces'], 'legion': opts.marketplace_source or DATA['legion_marketplace_source']}
    adds, todo = plan(have, cli.marketplace_names(), DATA['mandatory'] + extras)
    for p in DATA['mandatory'] + extras:
        other = same_name(p, have)
        if other and p not in have:
            name, market = p.rsplit('@', 1)[0], other.rsplit('@', 1)[1]
            where = 'your claude.ai account' if market == 'synced' else market
            notes.append(f'{name}: already installed from {where}; left as it is.')
    if todo: ui.say("Adding the Solis plugin and its helpers: your crew's agents, skills and safety checks.")
    bad_markets, failed, wrong = set(), [], []
    for m, have_src in cli.marketplace_sources().items():
        ref = update_check.split_ref(sources[m])[1] if m == 'legion' else None
        if ref and same_source(have_src, sources[m]) and not update_check.split_ref(have_src)[1]:
            notes.append(f"Your Solis install follows GitHub's default branch, not {ref}. "
                         f'To move it to {ref}: solis uninstall, then run the installer again.')
        if m in sources and m not in adds and any(p.endswith('@' + m) for p in todo) and not same_source(have_src, sources[m]):
            bad_markets.add(m)
            wrong.append(f'the marketplace "{m}" already points to {have_src}, but Solis expects {sources[m]}. '
                         f'To fix it, run: claude plugin marketplace remove {m}  then run the installer again')
    repin = repin_saved_source(ctx, sources['legion']) if 'legion' in adds else ''
    if repin: notes.append(repin)
    added_markets, installed = [], []
    for m in adds:
        if m not in sources or cli.marketplace_add(sources[m]).code != 0:
            bad_markets.add(m)
            failed.append(f'marketplace {m}')
            if m == 'legion' and repin is None: notes.append('If this keeps failing, run solis uninstall, then the installer again.')
        else: added_markets.append(m)
    for pid in todo:
        if pid.rsplit('@', 1)[1] in bad_markets: continue
        if cli.plugin_install(pid).code != 0: failed.append(pid)
        else: installed.append(pid)
    if not opts.dry_run:  # the dry runner reports every change as done, so it records nothing
        receipt.note(solis_home(ctx.env), marketplaces=added_markets, plugins=installed)
    if failed or wrong:
        msg = [f'could not add {", ".join(failed)}. Run the installer again to retry.'] if failed else []
        return Outcome(Status.FAILED, '\n'.join([*msg, *(f'{w}.' for w in wrong), *notes]))
    present = cli.plugin_ids()
    if not opts.dry_run and 'solis@legion' in present:
        notes += update_old(cli, present)
    auto = offer_auto_update(ctx, opts.marketplace_source or DATA['legion_marketplace_source'])
    if auto: notes.append(auto)
    msg = [f'{"Would install" if ctx.options.dry_run else "Installed"} {len(todo)} plugin(s): {", ".join(todo)}.'] if todo else []
    return Outcome(Status.DONE if todo else Status.ALREADY, '\n'.join(msg + notes))


STEP = Step('plugins', 'Plugins', 'Plugins are add-ons for Claude Code (agents, skills, safety checks); Solis and its helpers are added from their marketplaces.',
            True, step_plugins)
