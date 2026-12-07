# Release checklist: 0.1.0

Work through these in order. Each step needs the one before it.

1. Trials report passed. Run `python -m trials.run` (see [trials/run.py](../trials/run.py)), then `python -m trials.score <stamp_dir>` (see [trials/score.py](../trials/score.py)), and read the report it writes.
2. Lawyer review of [LICENSE-EXCEPTION.md](../LICENSE-EXCEPTION.md).
3. Export with `python tools/export_public.py <empty-folder>` into an empty folder. Read the copied files and the "public content is clean" line.
4. In the copy's `.github/CODEOWNERS`, replace `@OWNER` with your GitHub name. [CODEOWNERS: the file that names who must approve each change.]
5. Create the new GitHub repo (owner), empty.
6. Push the export as `develop`, and push the same commit as `main`.
7. Set `develop` as the default branch.
8. Protect `main` and `develop`: no direct pushes, required checks from `.github/workflows/pr-checks.yml` [required checks: automated tests that must pass before a merge], and review from `.github/CODEOWNERS`.
9. Install the CLA Assistant app and link the CLA. [CLA: a contributor agreement that lets the owner accept outside contributions.]
10. Make the repo public. This needs the owner's yes at that moment.
11. Open a real cloud session with the setup script from [docs/cloud.md](cloud.md); confirm Legion's commands appear and a safety check blocks a test command. Then start a second session and confirm Legion is still there and current. In a session, check that `whoami` and `HOME` match where the install wrote, so `~/.claude` has the plugins and `~/.legion/python` is readable. If plugins installed by a setup script do not reach the session, the fallback is a SessionStart hook in the user's project (decided then).
12. Tag `v0.1.0` on `main`.
