"""Write the marketplace file for the product list repository (subhash1208/legion-marketplace), made from this repository's own.

  python tools/product_list.py ../legion-marketplace/.claude-plugin/marketplace.json
  python tools/product_list.py --check

Run the write on an up-to-date main, so only released entries go out. This repository keeps its own list, so installs that still use an
older address keep updating. Both name the same plugins; the ones that live here get their address written out, and the Solis ones
carry their version as the last key. --check builds the same list from Solis's released main on GitHub and fails unless the public
list matches it. It reads only the two addresses from this checkout.
"""
from __future__ import annotations
import http.client, json, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
USAGE = 'usage: python tools/product_list.py <file to write> | --check'
API = 'https://api.github.com/repos/{repo}/contents/{path}?ref={ref}'
BRING = ('on an up-to-date main, run python tools/product_list.py ../legion-marketplace/.claude-plugin/marketplace.json, '
         'look at the difference, and open a pull request on {repo}.')


def read_local(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def address(value: str) -> tuple[str, str]:
    repo, _, ref = value.partition('#')
    return repo, ref


def product_list(read=read_local) -> dict:
    """The list for Solis's main; read(path) returns each JSON file, so --check can build it from GitHub."""
    data = read('.claude-plugin/marketplace.json')
    repo, ref = address(read('installer/data/plugins.json')['solis_source'])
    for plugin in data['plugins']:
        if not isinstance(plugin['source'], str): continue  # already names its own repository
        path = plugin['source'][2:]  # './' or './bundles/x'
        plugin['source'] = ({'source': 'git-subdir', 'url': f'https://github.com/{repo}.git', 'path': path, 'ref': ref} if path
                            else {'source': 'github', 'repo': repo, 'ref': ref})
        file = '/'.join(p for p in (path, '.claude-plugin', 'plugin.json') if p)
        version = read(file).get('version')
        if not version: raise ValueError(f'{file} has no version')
        # claude.ai fetches a new Solis only when this list changes; Claude Code uses plugin.json's version first.
        plugin['version'] = version
    return data


def fetch(repo: str, path: str, ref: str):
    """Return the parsed JSON of a file at a ref, from GitHub's contents API (not its cached raw host)."""
    request = urllib.request.Request(API.format(repo=repo, path=path, ref=ref),
                                     headers={'Accept': 'application/vnd.github.raw', 'User-Agent': 'solis-product-list'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode('utf-8'))


def label(name) -> str:
    return 'an entry without a name' if name is None else str(name)


def check() -> int:
    try:
        sources = read_local('installer/data/plugins.json')
        solis, ref = address(sources['solis_source'])
        public_repo, public_ref = address(sources['legion_marketplace_source'])
        expected = product_list(lambda path: fetch(solis, path, ref))
        public = fetch(public_repo, '.claude-plugin/marketplace.json', public_ref)
        if not isinstance(public, dict) or not isinstance(public.get('plugins'), list) or not all(
                isinstance(p, dict) and isinstance(p.get('name', ''), str) for p in public['plugins']):
            raise ValueError('the public list does not have the expected shape')
        released = {p['name']: p for p in expected['plugins'] if 'version' in p}
        version = released['solis']['version']
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as error:
        print(f'Could not compare the lists: {error}. Check the network and this checkout, or wait if GitHub says rate limit, then run the check again.')
        return 1
    if public == expected:
        print(f'The public list and Solis both say {version}.')
        return 0
    problems = []
    for entry in public['plugins']:
        name = entry.get('name')
        if name in released and entry.get('version') != released[name]['version']:
            problems.append((f"the public list says {entry.get('version', 'no version')} for {name}, "
                             f"but Solis's released plugin.json says {released[name]['version']}.",
                             'claude.ai fetches a new Solis only when the list changes, so users stay on the old version.',
                             BRING.format(repo=public_repo)))

    def unversioned(plugins: list) -> list:
        """Plugins without the Solis versions, which the version message above already covers."""
        return [{k: v for k, v in p.items() if k != 'version' or p.get('name') not in released} for p in plugins]

    mine, theirs = unversioned(expected['plugins']), unversioned(public['plugins'])
    names = [p.get('name') for p in public['plugins']]
    changed = [k for k in dict.fromkeys([*expected, *public]) if k != 'plugins' and (k in expected, expected.get(k)) != (k in public, public.get(k))]
    changed += [label(p.get('name')) for p in mine if p not in theirs]
    changed += [label(p.get('name')) for p in theirs if p not in mine]
    changed += [label(n) for n in dict.fromkeys(names) if names.count(n) > 1]
    if not changed and mine != theirs: changed = ['the order of its plugins']
    if changed:
        problems.append((f"the public list differs from released Solis in {', '.join(dict.fromkeys(changed))}.",
                         'users install what the public list names, so a new plugin or a moved pin must go there too.',
                         BRING.format(repo=public_repo)))
    for what, why, fix in problems:
        print(f'WHAT: {what}\nWHY:  {why}\nFIX:  {fix}\n')
    return 1


def main(argv: list[str]) -> int:
    if argv == ['--check']: return check()
    if len(argv) != 1 or argv[0].startswith('-'):
        print(USAGE)
        return 2
    Path(argv[0]).write_bytes((json.dumps(product_list(), indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
    print(f'Wrote {argv[0]}. Look at the difference before you commit it.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
