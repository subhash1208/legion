"""Write the marketplace file for the product list repository (subhash1208/legion-marketplace), made from this repository's own.

  python tools/product_list.py ../legion-marketplace/.claude-plugin/marketplace.json

Run it on an up-to-date main, so only released entries go out. This repository keeps its own list, so installs that still use an
older address keep updating. Both name the same plugins; the ones that live here get their address written out.
"""
from __future__ import annotations
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def product_list(root: Path = ROOT) -> dict:
    data = json.loads((root / '.claude-plugin' / 'marketplace.json').read_text(encoding='utf-8'))
    repo, _, ref = json.loads((root / 'installer' / 'data' / 'plugins.json').read_text(encoding='utf-8'))['solis_source'].partition('#')
    for plugin in data['plugins']:
        if not isinstance(plugin['source'], str): continue  # already names its own repository
        path = plugin['source'][2:]  # './' or './bundles/x'
        plugin['source'] = ({'source': 'git-subdir', 'url': f'https://github.com/{repo}.git', 'path': path, 'ref': ref} if path
                            else {'source': 'github', 'repo': repo, 'ref': ref})
    return data


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print('usage: python tools/product_list.py <file to write>')
        return 2
    Path(argv[0]).write_bytes((json.dumps(product_list(), indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
    print(f'Wrote {argv[0]}. Look at the difference before you commit it.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
