"""Step: add the marketplaces and install Legion's plugins. Existing ones are left alone."""
import json
from pathlib import Path

from .claude_cli import ClaudeCli
from .steps import Context, Outcome, Status, Step

DATA = json.loads((Path(__file__).parent / 'data' / 'plugins.json').read_text(encoding='utf-8'))


def plan(installed_ids: set[str], marketplaces: set[str], wanted: list[str]) -> tuple[list[str], list[str]]:
    """(marketplace names to add, plugin ids to install), in order, skipping what is already there."""
    todo = [p for p in wanted if p not in installed_ids]
    adds = list(dict.fromkeys(m for m in (p.rsplit('@', 1)[1] for p in todo) if m not in marketplaces))
    return adds, todo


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
                if pid not in have and ui.ask_yes_no(f'Also install {name}? (optional)'): extras.append(pid)
        else:
            notes.append(f'Optional extras not installed. To add them: --with {",".join(optional)}')
    sources = {**DATA['marketplaces'], 'legion': opts.marketplace_source or DATA['legion_marketplace_source']}
    adds, todo = plan(have, cli.marketplace_names(), DATA['mandatory'] + extras)
    if todo: ui.say("Adding the Legion plugin and its helpers: your crew's agents, skills and safety checks.")
    bad_markets, failed = set(), []
    for m in adds:
        if m not in sources or cli.marketplace_add(sources[m]).code != 0:
            bad_markets.add(m)
            failed.append(f'marketplace {m}')
    for pid in todo:
        if pid.rsplit('@', 1)[1] in bad_markets: continue
        if cli.plugin_install(pid).code != 0: failed.append(pid)
    if failed:
        return Outcome(Status.FAILED, '\n'.join([f'could not add {", ".join(failed)}. Run the installer again to retry.', *notes]))
    msg = [f'installed {len(todo)} plugin(s).'] if todo else []
    return Outcome(Status.DONE if todo else Status.ALREADY, '\n'.join(msg + notes))


STEP = Step('plugins', 'Plugins', 'Legion and the helper plugins it relies on are added from their marketplaces.',
            True, step_plugins)
