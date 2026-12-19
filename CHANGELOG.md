# Changelog

## 0.1.1

- A run that got stuck says why, and goes on once the stage is finished.
- `legion run wait --helper` lets the conductor wait for a background helper without sleeping.
- The safety guard no longer blocks a harmless search with escaped quotes.
- Practices discovery needs the three support reviews before it can finish.
- The release checklist says the default branch is `main`, and that every release raises the plugin version.

## 0.1.0 (unreleased)

- Install Legion as a Claude Code plugin with one command.
- Onboarding walks you through what Legion does and what it needs before any work starts.
- Project setup creates the working folder, its settings and its first plan for you.
- The lifecycle runner moves work through each stage and stops for your approval where a decision is yours.
- Going live is a separate, explicit step that needs your yes.
- Released under the Apache License 2.0.
- Safety guards block risky commands and protect secrets and settings files.
- Trials run a real end-to-end check on four sample projects and produce a scored report.
