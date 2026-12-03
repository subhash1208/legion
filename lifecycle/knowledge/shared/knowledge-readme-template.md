<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 1345216b6714c28a466425f353867dcddeec1637 -->
# Team Knowledge

Add markdown files here to extend AI-DLC agent behavior for your project.

## How It Works

Files placed in these directories are loaded by agents during every stage (after the built-in methodology). Use them for:
- Company coding standards and conventions
- Architectural decisions and tech stack preferences
- Domain-specific terminology and business rules
- Project-specific patterns and anti-patterns

## Directory Structure

> This table is a snapshot — the authoritative mapping lives in each agent's frontmatter at `{{HARNESS_DIR}}/agents/*.md`.

| Directory | Purpose | Example files |
|-----------|---------|---------------|
| `shared/` | Team-wide standards | coding-standards.md, api-conventions.md |
| `legion-architect/` | Architecture decisions | tech-stack.md, infrastructure-preferences.md |
| `legion-implementer/` | Coding patterns | db-conventions.md, error-handling.md |
| `legion-tester/` | Testing standards | test-strategy.md, coverage-requirements.md |
| `legion-design/` | UX/UI guidelines | design-system.md, accessibility.md |
| `legion-product/` | Product context | roadmap.md, personas.md |
| `legion-devsecops/` | Security policies | security-baseline.md, compliance-rules.md |
| `legion-operations/` | Ops runbooks | monitoring.md, incident-response.md |
| `legion-compliance/` | Compliance standards | data-governance.md, audit-requirements.md |
| `legion-aws-platform/` | Cloud infrastructure | account-structure.md, service-limits.md |
| `legion-pipeline-deploy/` | CI/CD configuration | pipeline-standards.md, deployment-gates.md |
| `legion-product/` | Project management | sprint-cadence.md, definition-of-done.md |

## Format

Any `.md` file placed in a directory is loaded. No special naming required. Keep files focused — one topic per file works best.
