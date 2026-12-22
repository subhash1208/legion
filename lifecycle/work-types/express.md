---
name: express
depth: Minimal
keywords:
  - express
  - lightweight
description: "Lightest run: requirements to deploy, no design pass"
skeleton: off
runner: true
review_cap: none
guard_policy: off
learnings: off
summary_confirmation: off
plan_approval: off
collaborators: off
---

<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 23832a92865378d7a4b3884c03ef251b78dedbca -->
# express work type

`express` answers the community request for a lightweight run. It follows a
straight line from requirements to code, test, and deploy without a design
pass.

Plan approval follows the approvals profile (see code-generation Step 3), not
this file: under the default profile no plan stop is needed, and you can ask to
see or go over the plan at any time.

## Why these stages, why skip those

Requirements Analysis establishes the contract, Code Generation implements
it, Build and Test verifies it, and the go-live tail can deploy and watch the
result. The `review_cap: none` key is not read by the engine, so the reviewer lines of the stages it runs still apply. Minimal testing still
requires requirement-driven unit tests with a happy-path floor per component.

`express` skips Units Generation, so no unit breakdown exists. Reverse Engineering remains CONDITIONAL
to provide brownfield understanding when existing code is present. The deploy
tail is also CONDITIONAL and self-skips when there is nothing to deploy. Its
stages use the approved requirements, workspace deployment configuration, build
results, and prior tail artifacts when full design producers are intentionally
absent.

## Membership

The grid contains the three Initialization stages, Reverse Engineering,
Requirements Analysis, Code Generation, Build and Test, and the five go-live
stages: Go-Live Offer, Hosting Choice, Deploy Ready, Go-Live and Watch Setup.
Every other stage is SKIP.
