<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 6de35cf1bb9df5041305d79969c3afb3888cbe50 -->
# Branching Strategies

A menu of common branching strategies, what they look like, and when to use them. `legion-pipeline-deploy` uses it to match the team's stated way of working (from `.legion/memory/` project notes or the user's answer) to one strategy, then writes the pipeline and branch rules to fit. See also `cicd-patterns.md` for the CI-flow context.

---

## Trunk-Based Development (default)

```
main ────────────────────────────────────────►
  ▲   ▲   ▲   ▲   ▲   ▲
  │   │   │   │   │   │   short-lived feature branches
  │   │   │   │   │   │   (1-2 days max), squash-merge to main
  unit-a  unit-c      unit-e
      unit-b  unit-d
```

**Shape.** All work merges to `main` via short-lived feature branches. Long-lived branches don't exist. Feature flags gate incomplete work in production.

**When to use.** Default for most teams. Especially when CI pipeline duration is short (under 30 minutes) and observability is good enough to detect production issues quickly.

**Common problems.**
- Teams with infrequent releases find it hard to "hold" features for a release window. Feature flags are the answer, not branches.
- Teams without good test coverage shouldn't trunk-base — every commit hits production-shaped pipelines, so flaky tests block everyone.

---

## GitHub Flow

```
main ────────────────────────────────────────►
  ▲       ▲       ▲       ▲
  │       │       │       │   feature branches with PRs
  │       │       │       │   (no time limit; can live longer than 1-2 days)
  feat-A  feat-B  feat-C  feat-D
```

**Shape.** `main` + indefinite feature branches. PRs merge to `main`. Branches can live longer than trunk-based — days to weeks for larger features. No `develop` or `release` branches.

**When to use.** Teams that want trunk-based discipline but need longer-lived feature branches. Open-source projects often use this.

**Common problems.**
- Branches that live too long accumulate merge debt. Discipline required to either land or close.
- Without feature flags, in-flight features block release of unrelated work.

---

## GitFlow

```
main         ────────────────────────────────►
              ▲           ▲
              │           │   release/v1.0   release/v1.1
develop ─────┴───────────┴────────────────────►
  ▲   ▲   ▲       ▲   ▲
  │   │   │       │   │       feature branches off develop
  │   │   │       │   │
  feat-A feat-B   feat-C feat-D
                    ▲
                    │ hotfix/v1.0.1 (off main, merged to both)
```

**Shape.** Two long-lived branches (`main` = production, `develop` = integration), plus `feature/*`, `release/*`, `hotfix/*` short-lived branches. Releases cut from `develop` → `release/*` → `main` with version tags.

**When to use.** Teams with strict release management — quarterly releases, regulated deployments, stable production while integration continues. Common in enterprise + financial services.

**Common problems.**
- Long-lived `develop` accumulates merge debt against `main` over a release cycle. Painful merges at release-cut time.
- Hotfixes require dual-merging (to both `main` and `develop`) — easy to miss the second merge.

---

## Release Branches

```
main         ────────────────────────────────►
              ▲                       ▲
              │                       │
release/v1.0 ┴──── (frozen for stabilisation) ──────►
  ▲   ▲
  │   │   bug fixes only on release branch
  │   │
  fix-A fix-B
              │
              └──► merge release/v1.0 → main + tag v1.0.0
```

**Shape.** Trunk-based or GitHub Flow on `main`, with a release branch cut at code-freeze. Stabilisation work (bug fixes only) happens on the release branch; new features continue on `main`.

**When to use.** Teams shipping versioned software where release stability matters more than continuous deployment — desktop apps, embedded software, enterprise products with hard release dates.

**Common problems.**
- Bug fixes on release branch must be cherry-picked or merged back to `main` so they don't regress in the next release.
- Long stabilisation periods can block feature work waiting for the release branch to merge back.

---

## Monorepo

```
main ────────────────────────────────────────►
  ▲   ▲   ▲   ▲
  │   │   │   │   feature branches with path-based scope
  │   │   │   │
  pkg-a/feat-1  pkg-b/feat-2  pkg-c/refactor  shared/lib-update
```

**Shape.** Single repo holding multiple packages/services. Branches scoped by path (changes within `packages/auth/` are one unit of work; changes spanning packages need explicit cross-package coordination). Can run trunk-based, GitHub Flow, or any of the above on top.

**When to use.** Teams with multiple closely-coupled services that benefit from atomic cross-service changes. Tooling support required: Nx, Turborepo, Pants.

**Common problems.**
- CI must be path-aware (only test packages with changes). Monolithic CI defeats the purpose.
- Cross-package changes can't be parallelised cleanly — they require coordinated merges.

---

---

## Choosing a strategy

Use the team's stated practice. If it is a hybrid, pick the closest fit and say so in the pipeline notes. If nothing is stated, default to trunk-based with squash merges into `main`.

## Quick decision matrix

| You want... | Use |
|---|---|
| Default for a new project | Trunk-Based |
| OSS-style PRs with longer-lived branches | GitHub Flow |
| Enterprise release management | GitFlow |
| Versioned releases with stabilisation periods | Release Branches |
| Multiple services in one repo | Monorepo (on top of one of the above) |

If unsure, choose Trunk-Based. It is the lowest-overhead strategy with the strongest CI/CD ecosystem support.
