"""Step: add the marketplaces and install Legion's plugins. Existing ones are left alone."""
from __future__ import annotations
import json, re
from pathlib import Path

from .claude_cli import ClaudeCli
from .steps import Context, Outcome, Status, Step

DATA = json.loads((Path(__file__).parent / 'data' / 'plugins.json').read_text(encoding='utf-8'))
# Claude Code installs these with legion@legion, even when the user already has the same plugin elsewhere
BUNDLED = set(json.loads((Path(__file__).resolve().parents[1] / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['dependencies'])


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
    def norm(s: str) -> str:
        s = s.strip().replace('\\', '/').rstrip('/').lower()
        s = re.sub(r'^https://github\.com/', '', s)
        return s[:-4] if s.endswith('.git') else s
    return norm(a) == norm(b)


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
        if other:
            name, market = p.rsplit('@', 1)[0], other.rsplit('@', 1)[1]
            if name in BUNDLED: notes.append(f'{name}: you also have it from {market}. Legion adds its own copy, so it loads twice. To keep one, run: claude plugin uninstall {other}')
            else: notes.append(f'{name}: already installed from {market}; left as it is.')
    if todo: ui.say("Adding the Legion plugin and its helpers: your crew's agents, skills and safety checks.")
    bad_markets, failed, wrong = set(), [], []
    for m, have_src in cli.marketplace_sources().items():
        if m in sources and m not in adds and any(p.endswith('@' + m) for p in todo) and not same_source(have_src, sources[m]):
            bad_markets.add(m)
            wrong.append(f'the marketplace "{m}" already points to {have_src}, but Legion expects {sources[m]}. '
                         f'To fix it, run: claude plugin marketplace remove {m}  then run the installer again')
    for m in adds:
        if m not in sources or cli.marketplace_add(sources[m]).code != 0:
            bad_markets.add(m)
            failed.append(f'marketplace {m}')
    for pid in todo:
        if pid.rsplit('@', 1)[1] in bad_markets: continue
        if cli.plugin_install(pid).code != 0: failed.append(pid)
    if failed or wrong:
        msg = [f'could not add {", ".join(failed)}. Run the installer again to retry.'] if failed else []
        return Outcome(Status.FAILED, '\n'.join([*msg, *(f'{w}.' for w in wrong), *notes]))
    msg = [f'{"Would install" if ctx.options.dry_run else "Installed"} {len(todo)} plugin(s): {", ".join(todo)}.'] if todo else []
    return Outcome(Status.DONE if todo else Status.ALREADY, '\n'.join(msg + notes))


STEP = Step('plugins', 'Plugins', 'Plugins are add-ons for Claude Code (agents, skills, safety checks); Legion and its helpers are added from their marketplaces.',
            True, step_plugins)
