---
name: deploy
depth: Standard
keywords:
  - deploy
  - go-live
  - redeploy
description: Put this project on the internet, or update it there
skeleton: off
existing_code: true
runner: true
review_cap: advisory
summary_confirmation: off
plan_approval: off
---

# deploy work type

Deploy puts an existing project on the internet, or updates the copy that is already live. It asks once whether to go live, then picks a host that fits the stack and the monthly budget. Nothing goes live until you say yes, and it runs with /legion:deploy.
