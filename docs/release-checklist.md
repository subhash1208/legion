# Release checklist

Work through these in order. Each step needs the one before it.

1. Trials report passed. Run `python -m trials.run` (see [trials/run.py](../trials/run.py)), then `python -m trials.score <stamp_dir>` (see [trials/score.py](../trials/score.py)), and read the report it writes.
2. Export with `python tools/export_public.py <empty-folder>` into an empty folder. Read the copied files and the "public content is clean" line.
3. In the copy's `.github/CODEOWNERS`, replace `@OWNER` with your GitHub name. [CODEOWNERS: the file that names who must approve each change.] If you make the existing repo public instead of an export, change `* @OWNER` in the repo's own `.github/CODEOWNERS` to your GitHub name before step 9.
4. Create the new GitHub repo (owner), empty. Or skip this step and use the existing private repo `subhash1208/legion`, if the owner decides to make that one public.
5. Push the export as `develop`, and push the same commit as `main`. Skip this if you are using the existing repo, because both branches are already there.
6. `develop` is the default branch, so outside PRs open against it; installs and updates name `main` (`subhash1208/legion#main`), so users still get releases only. Work lands on `develop` and reaches `main` by pull request.
7. Protect `main` and `develop`: no direct pushes, required checks from `.github/workflows/pr-checks.yml` [required checks: automated tests that must pass before a merge], and review from `.github/CODEOWNERS`.
8. No CLA for the first release: contributions come in under Apache 2.0 section 5 (see CONTRIBUTING.md). If a CLA is wanted later, install the CLA Assistant app and link it. [CLA: a contributor agreement that lets the owner accept outside contributions.]
9. Make the repo public. This needs the owner's yes at that moment.
10. The setup-script route is tested: a real cloud session with the script from [docs/cloud.md](cloud.md) finished all six steps on 2026-12-22 (Legion 0.3.6). What remains is a project thread: in a project whose settings use the environment, confirm the script runs and Legion's commands appear, and that a safety check blocks a test command. Then start a second session and confirm Legion is still there and current. In a session, check that `whoami` and `HOME` match where the install wrote, so `~/.claude` has the plugins and `~/.legion/python` is readable. If plugins installed by a setup script do not reach the session, the fallback is a SessionStart hook in the user's project (decided then). Do not use the Plugins page on claude.ai for this: it skips Legion because of its `bin/` folder.
11. Raise the version in .claude-plugin/plugin.json for every release, or `claude plugin update` keeps the old copy. Run `python tools/bump_version.py patch` for fixes only, or `python tools/bump_version.py feature` for anything new a user can use. It also adds the CHANGELOG section, which you fill in. The release PR's first line says which one and why. Users also re-run the installer, which refreshes the legion command's copy in ~/.legion/app.
12. Tag `v<version>` on `main`, where <version> is the one in .claude-plugin/plugin.json.
