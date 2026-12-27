# Pinned community plugins

Solis's own marketplace (`.claude-plugin/marketplace.json`) lists the community plugins at one reviewed
commit each. Anthropic's official marketplace (`claude-plugins-official`) stays unpinned.

## Source format (verified 2026-12-03)
From https://code.claude.com/docs/en/plugins/marketplace-reference.md ("Plugin sources"):
- `{"source": "github", "repo": "owner/repo", "ref": "...", "sha": "..."}` for a plugin that is a whole repository.
- `{"source": "git-subdir", "url": "owner/repo", "path": "plugins/name", "sha": "..."}` for a plugin in a
  subdirectory of another repository (`url` takes a git URL or `owner/repo`).
- `ref` is a branch or tag and is optional. `sha` is a full 40-character lowercase commit; with both set, `sha` is checked out.
  We set only `sha`.

## Pins
| Plugin | Repo | Path |
| --- | --- | --- |
| ponytail | DietrichGebert/ponytail | repo root |
| property-based-testing | trailofbits/skills | plugins/property-based-testing |
| mutation-testing | trailofbits/skills | plugins/mutation-testing |
| pstack | michael-denyer/pstack-claude | plugins/pstack |

## Moving a pin
`python tools/plugin_pins.py check`, read each compare link, then `python tools/plugin_pins.py bump <plugin> <sha>`.
Users get their list from `subhash1208/legion-marketplace`, so after the release a moved pin goes there too, with `tools/product_list.py`: see
"After each release" in [release-checklist.md](release-checklist.md#after-each-release).
