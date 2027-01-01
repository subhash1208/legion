# Release checklist

Work through these in order. Each step needs the one before it.

1. Trials report passed. Run `python -m trials.run` (see [trials/run.py](../trials/run.py)), then `python -m trials.score <stamp_dir>` (see [trials/score.py](../trials/score.py)), and read the report it writes.
2. On `develop`, run `python tools/check_public.py` and read its "public content is clean" line.
3. Bump the version on `develop` with `python tools/bump_version.py patch` or `feature` (see step 12), fill in the new CHANGELOG section, and get it into `develop` through a pull request.
4. Open a pull request from `develop` into `main`: the release PR. Its first line says which bump and why. The required checks from `.github/workflows/pr-checks.yml` must pass first.
5. The owner merges the release PR into `main` once the required checks pass. `.github/CODEOWNERS` names `@subhash1208` as the reviewer. `main` then holds the release that installs and updates name.
6. Tag `v<version>` on `main`, where <version> is the one in .claude-plugin/plugin.json, and make a GitHub release page for that tag. Copy its notes from that version's section of CHANGELOG.md.
7. `main` is the default branch, because claude.ai ignores `#main` in a marketplace address and follows the default branch; installs and updates in Claude Code name `main` (`subhash1208/legion-marketplace#main`, whose list takes Solis from `main` of `subhash1208/legion-solis`). Both ways, users get releases only. Outside PRs must pick `develop` as their base; the PR checks refuse the rest. Work lands on `develop` and reaches `main` by pull request.
8. Protect `main` and `develop`: changes arrive by pull request, and the required checks from `.github/workflows/pr-checks.yml` [required checks: automated tests that must pass before a merge] must pass; `.github/CODEOWNERS` names who is asked to review. Contributions come into `develop`, are tested there, then released to `main`. Protect `main` of `subhash1208/legion-marketplace` too: its list decides what every install downloads.
9. No CLA for the first release: contributions come in under Apache 2.0 section 5 (see CONTRIBUTING.md). If a CLA is wanted later, install the CLA Assistant app and link it. [CLA: a contributor agreement that lets the owner accept outside contributions.]
10. Check that the repo is public (if it is not: Settings, Change visibility). This is the same repo, with no export. Changing its visibility needs the owner's yes at that moment.
11. The setup-script route is tested: a real cloud session with the script from [docs/cloud.md](cloud.md) finished all six steps on 2026-12-22 (Legion 0.3.6). Then test a project thread: in a project whose settings use the environment, confirm the script runs, and add Solis on claude.ai (Customize, Plugins, the marketplace `subhash1208/legion-marketplace`, then the `solis` plugin). Confirm Solis's commands appear, that a safety check blocks a test command, and that the check asks in the chat. Check a chat yes in two places: a real laptop chat and a real project thread. In each, a reply `yes` plus the check's code must run that one call. Then start a second session and confirm Solis is still there and current. In a session, check that `whoami` and `HOME` match where the install wrote, so `~/.claude` has the plugins and `~/.solis/python` is readable. If plugins installed by a setup script do not reach the session, the fallback is a SessionStart hook in the user's project (decided then).
12. Raise the version in .claude-plugin/plugin.json for every release, or `claude plugin update` keeps the old copy. `bump_version.py` raises two plugin.json files together: the plugin itself and the `solis-full` bundle under `bundles/`, which must carry the same version. Run `python tools/bump_version.py patch` for fixes only, or `python tools/bump_version.py feature` for anything new a user can use. It also adds the CHANGELOG section, which you fill in. The release PR's first line says which one and why. Users also re-run the installer, which refreshes the solis command's copy in ~/.solis/app.

## Names that are never reused

Old installs and links still use these, so nothing else may take them:

- The GitHub address `subhash1208/legion`. GitHub forwards it to `subhash1208/legion-solis`, and that ends for good as soon as a new repository, fork or template takes the name.
- The GitHub addresses `subhash1208/legion-solis` and `subhash1208/legion-marketplace`. Every install updates from them.
- The old plugin names `legion` and `legion-full` are listed under `renames` in the marketplace file. Never delete a line there and never reuse those names.

## After each release

- Every release changes the public list, because claude.ai fetches a new Solis only when the list changes. Right after the merge, on an up-to-date `main`, with a clone of `subhash1208/legion-marketplace` next to this folder, run `python tools/product_list.py ../legion-marketplace/.claude-plugin/marketplace.json`, look at the difference, and bring it to that repo's `main` by pull request.
- Then run `python tools/product_list.py --check`; the release is not done until it passes and names the new version.
- Repeat the claude.ai step in item 11, so the `solis` plugin there is current. If **Sync automatically** is off for the marketplace, press **Check for updates** first. Then start a new chat to get a new version.
- Change the first line of the cloud setup script to the new version, for example `# Solis 0.11.0`, so cloud environments install it. See [cloud.md](cloud.md#update-solis-in-the-cloud).
