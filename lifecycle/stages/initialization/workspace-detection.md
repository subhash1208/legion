---
slug: workspace-detection
phase: initialization
execution: ALWAYS
condition: Scans and classifies workspace — auto-proceeds (no approval gate)
lead_agent: conductor
support_agents: []
mode: inline
produces:
  - workspace-detection
consumes: []
requires_stage:
  - workspace-scaffold
scopes:
  - enterprise
  - feature
  - mvp
  - poc
  - bugfix
  - refactor
  - infra
  - security-patch
  - classic
  - workshop
  - express
  - setup
  - deploy
inputs: none (scans filesystem)
outputs: workspace classification (greenfield/brownfield), technology stack detection
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 4ba3754cec5d80bb8f284c2117584b66e962cab2 -->
# Workspace Detection

Decide whether this is a greenfield project (nothing built yet) or a brownfield project (existing code to understand and change), and note the technology in use. The conductor does this by looking at the folder; no approval is needed.

## Steps

### Step 1: Scan the Workspace

Look at the top-level files and the usual source folders (`src/`, `app/`, `lib/`, `pages/`, `components/`, `tests/`). Skip `node_modules/`, `.git/`, `dist/`, `build/`, `.next/`, `target/`, `vendor/`, `.legion/`, and the assistant's own folders (`.claude/` and similar).

Look for:
- Folder structure, top level and key subfolders
- Configuration files (`package.json`, `pom.xml`, `build.gradle`, `Cargo.toml`, `pyproject.toml`, and so on)
- Build and delivery files (Makefile, Dockerfile, docker-compose, CI configs)
- Dependency and lock files
- Source code and the languages it is written in
- `.gitmodules` submodule declarations
- Test setup (test folders, test config, coverage config)
- Documentation (README, `docs/`, wiki)

If nothing shows at the top level, look up to three levels down in container folders (for example `services/api/src/main.py`). Do not descend below the first folder that has code. Name each nested project root you find.

### Step 2: Decide the Project Type

**Brownfield** if any of these is true:
- Source files exist (`.js`, `.ts`, `.jsx`, `.tsx`, `.py`, `.java`, `.go`, `.rs`, `.rb`, `.cs`, `.cpp`, `.c`, `.kt`, `.swift`, `.php`), scripts included (`.sh`, `.ps1`), and infrastructure code (`.tf`, `.hcl`, `.bicep`)
- An application framework is configured (next.config, vite.config, angular.json, and so on)
- A package manifest lists real application dependencies
- Application source folders exist (`src/`, `app/`, `lib/`, `pages/`, `components/`)
- `.gitmodules` declares at least one submodule path (the code is declared even if not checked out)

**Greenfield** only if all of these are true:
- No source files in any recognized language
- No application framework configuration
- No package manifest, or one with only scaffolding and dev tooling
- No application source folders

These do not make a project brownfield: a README, `.gitignore`, a LICENSE, editor config, empty folders, CI boilerplate without application code, and Legion's own `.legion/` folder.

### Step 3: Respect the User's Word

If the user has said in their own words that this is existing code, or that it is a new project (for example a fresh `create-next-app` scaffold they want treated as new), their word wins over the scan. Record who decided: "workspace scan" or "the user".

### Step 4: Note the Technology

Write down the languages (main and secondary), frameworks, build tools and package managers, and test setup (frameworks, runners, coverage tools). Later stages read this from the conductor's summary and from `.legion/inception/reverse-engineering/` when it exists.

### Step 5: Submodule Warning

If `.gitmodules` lists submodules whose folders are empty, tell the user in one plain line to run `git submodule update --init --recursive` before reverse engineering, because that stage needs the code on disk. Do not run it for them and do not stop for it.

### Step 6: Write the Result

Write `workspace-detection.md` (its path is in the stage's `Writes` line). Its first line is `kind: greenfield` or `kind: brownfield`, then a blank line, then one section, `## Classification`: why, who decided (the workspace scan or the user), and the technology you noted.

### Step 7: Continue

State the result in one line, for example "Existing code found: TypeScript, Next.js, Jest." Then continue with `legion run done workspace-detection`. This stage has no approval.
