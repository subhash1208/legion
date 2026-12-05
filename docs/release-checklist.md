# Release checklist: 0.1.0

Work through these in order. Each step needs the one before it.

1. Trials report passed. Run `python -m trials.run` (see [trials/run.py](../trials/run.py)), then `python -m trials.score <stamp_dir>` (see [trials/score.py](../trials/score.py)), and read the report it writes.
2. Lawyer review of [LICENSE-EXCEPTION.md](../LICENSE-EXCEPTION.md).
3. Export with `python tools/export_public.py <empty-folder>` into an empty folder. Read the copied files and the "public content is clean" line.
4. Create the new GitHub repo (owner), with default branch `develop`.
5. Protect `main` and `develop`: no direct pushes, required checks from `.github/workflows/pr-checks.yml`, and review from `.github/CODEOWNERS`.
6. Install the CLA Assistant app and link the CLA.
7. Push the exported content to the new repo.
8. Make the repo public. This needs the owner's yes at that moment.
9. Tag `v0.1.0` on `main`.
