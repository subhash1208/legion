"""Step: add the marketplaces and install Solis's plugins. Existing ones are left alone."""
from __future__ import annotations
import copy, json
from pathlib import Path

from . import floor, receipt, update_check
from .claude_cli import ClaudeCli
from .marketplace import add_solis, auto_update_on, option, outdated, reason, same_source, save_settings, saved_form, with_branch
from .paths import claude_home, solis_home
from .steps import Context, Outcome, Status, Step

DATA = json.loads((Path(__file__).parent / 'data' / 'plugins.json').read_text(encoding='utf-8'))
OLD_PLUGINS = ('legion@legion', 'legion-full@legion')


def plan(installed_ids: set[str], marketplaces: set[str] | None, wanted: list[str]) -> tuple[list[str], list[str]]:
    """(marketplace names to add, plugin ids to install), in order, skipping what is already there. None: unreadable list."""
    todo = [p for p in wanted if p not in installed_ids and not same_name(p, installed_ids)]
    # an installed plugin does not load without its marketplace, so that is added again too
    need = todo if marketplaces is None else [p for p in wanted if p in todo or p in installed_ids]
    adds = list(dict.fromkeys(m for m in (p.rsplit('@', 1)[1] for p in need) if m not in (marketplaces or ())))
    return adds, todo


def same_name(plugin_id: str, installed_ids: set[str]) -> str | None:
    """The installed id with the same plugin name from another marketplace, if any (it is left alone)."""
    name = plugin_id.rsplit('@', 1)[0]
    return next((i for i in sorted(installed_ids) if i != plugin_id and i.rsplit('@', 1)[0] == name), None)


def merge_auto_update(settings: dict, form: dict) -> tuple[dict, bool]:
    """Settings with Solis's marketplace set to auto-update, keeping any source already there. (settings, whether changed)"""
    out = copy.deepcopy(settings)
    markets = out.setdefault('extraKnownMarketplaces', {})
    if not isinstance(markets, dict):
        raise floor.FloorError('"extraKnownMarketplaces" is not an object')
    entry = markets.setdefault('legion', {})
    if not isinstance(entry, dict):
        raise floor.FloorError('"extraKnownMarketplaces.legion" is not an object')
    entry.setdefault('source', form)
    if entry.get('autoUpdate') is True: return out, False
    entry['autoUpdate'] = True
    return out, True


def offer_auto_update(ctx: Context, source: str) -> str:
    """One note line on Claude Code's automatic updates for Solis; asks, applies or stays quiet as the options say."""
    form = saved_form(ctx.env, source)
    if not form: return ''  # a folder has nothing to update from, and with an unknown address a saved entry could switch Solis off
    path, ui, opts = claude_home(ctx.env) / 'settings.json', ctx.ui, ctx.options
    try:
        settings = floor.read_settings(path)
        if auto_update_on(ctx, settings): return ''
        want = opts.auto_update or (ui.interactive and not ui.assume_yes and ui.ask_yes_no(
            'Keep Solis up to date automatically? Claude Code will download new Solis versions in the background.'))
        if not want:
            return ('Automatic updates are off. Solis will tell you when a new version is out. '
                    f'To turn them on later: run the installer with {option("auto-update")}.')
        if opts.dry_run: return 'Would turn on automatic updates for Solis.'
        save_settings(ctx, path, merge_auto_update(settings, form)[0])
        receipt.note(solis_home(ctx.env), auto_update=('legion' not in (settings.get('extraKnownMarketplaces') or {})) or None)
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


def move_note(source: str, moved: bool, why: str, dry_run: bool) -> str:
    if dry_run: return f"Would move Solis's marketplace to its new address, {source}."
    if moved: return f"Solis's marketplace has a new address, and your plugins now update from it: {source}."
    return (f"Solis's marketplace has a new address, but moving to it did not work this time{f' ({why})' if why else ''}. "
            'Updates still come from the old address, and the next solis update tries again.')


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
            notes.append(f'Optional extras not installed. To add them: {option("with")} {",".join(optional)}')
    sources = {**DATA['marketplaces'], 'legion': opts.marketplace_source or DATA['legion_marketplace_source']}
    adds, todo = plan(have, cli.marketplace_names_or_none(), DATA['mandatory'] + extras)
    for p in DATA['mandatory'] + extras:
        other = same_name(p, have)
        if other and p not in have:
            name, market = p.rsplit('@', 1)[0], other.rsplit('@', 1)[1]
            where = 'your claude.ai account' if market == 'synced' else market
            notes.append(f'{name}: already installed from {where}; left as it is.')
    if todo: ui.say("Adding the Solis plugin and its helpers: your crew's agents, skills and safety checks.")
    bad_markets, failed, wrong = set(), [], []
    registered, changed, not_moved = cli.marketplace_sources(), bool(todo), False
    if 'legion' in registered: registered['legion'] = with_branch(ctx.env, registered['legion'])
    in_use = registered.get('legion', '')  # the address Claude Code really has
    for m, have_src in registered.items():
        if m == 'legion' and sources[m] == DATA['legion_marketplace_source'] and outdated(have_src, sources[m]):
            moved, why, warning = add_solis(ctx, cli, sources[m])
            notes[:0] = [x for x in (move_note(sources[m], moved, why, opts.dry_run), warning) if x]
            changed, not_moved = changed or moved or bool(warning), not moved
            if moved: in_use = sources[m]
            continue
        ref = update_check.split_ref(sources[m])[1] if m == 'legion' else None
        if ref and same_source(have_src, sources[m]) and not update_check.split_ref(have_src)[1]:
            notes.append(f"Your Solis install follows GitHub's default branch, not {ref}. "
                         f'To move it to {ref}: solis uninstall, then run the installer again.')
        if m in sources and m not in adds and any(p.endswith('@' + m) for p in todo) and not same_source(have_src, sources[m]):
            bad_markets.add(m)
            wrong.append(f'the marketplace "{m}" already points to {have_src}, but Solis expects {sources[m]}. '
                         f'To fix it, run: claude plugin marketplace remove {m}  then run the installer again')
    added_markets, installed = [], []
    for m in adds:
        if m == 'legion':
            added, why, warning = add_solis(ctx, cli, sources[m])
            if warning: notes.append(warning)
            if added: in_use = sources[m]
        else:
            r = cli.marketplace_add(sources[m])
            added, why = r.code == 0, reason(f'{r.err}\n{r.out}')
        if added:
            added_markets.append(m)
            if not any(p.endswith('@' + m) for p in todo):
                notes.insert(0, f'{"Would put" if opts.dry_run else "Put"} back the marketplace "{m}", so the plugins you have from it work.')
        else:
            if why: notes.insert(0, f'Why the marketplace "{m}" could not be added: {why}.')
            bad_markets.add(m)
            failed.append(f'marketplace {m}')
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
    auto = offer_auto_update(ctx, in_use)
    if auto: notes.append(auto)
    msg = [f'{"Would install" if ctx.options.dry_run else "Installed"} {len(todo)} plugin(s): {", ".join(todo)}.'] if todo else []
    status = Status.DONE if changed or added_markets else Status.SKIPPED if not_moved else Status.ALREADY
    return Outcome(status, '\n'.join(msg + notes))


STEP = Step('plugins', 'Plugins', 'Plugins are add-ons for Claude Code (agents, skills, safety checks); Solis and its helpers are added from their marketplaces.',
            True, step_plugins)
