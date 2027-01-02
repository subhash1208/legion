<!-- Adapted from AWS AI-DLC b79f431 (MIT-0) by tools/import_aidlc.py; hand edits below this line are kept -->
<!-- import-hash: 0d552ed433e4064829181f6202c05786043af69a -->
# Construction Protocol

Construction turns the inception design into working, tested code. It runs once for the whole project, in plan order: functional design, NFR requirements, NFR design, infrastructure design, code generation, build and test, CI pipeline (stages absent from the work type are skipped).

## Units

The unit list from units-generation is the map of the work. A stage does not run once per unit as a separate cycle; the lead covers every unit inside the one stage, in dependency order, so a unit is designed and built after the units it depends on. Write one section per unit in each artifact.

## Order of work

1. Design stages first (functional design, NFR requirements and design, infrastructure design). Each unit's design must be complete enough to implement without guessing.
2. Code generation: plan first, then build. Where the project is large, build a thin working skeleton (project layout, shared contracts, one path end to end) before filling in the units, so the structure is proved early.
3. Code goes in the project's source tree, never in `.solis/`. Documentation about the code goes under `.solis/construction/<slug>/`.
4. Tests are written by `solis-tester` only. Implementers do not edit tests.
5. Build and test runs the whole project: build, every test, and the quality targets. Failures caused by the code are fixed and rerun; a failure caused by a design flaw is a loopback (`solis run reopen <slug> --reason "..."`).

## Approvals

Under approvals=strict the engine stops at each gate for the user. Otherwise Construction continues without stopping, and the summary is one line per stage. Spending money, deploying, and anything irreversible still need `solis run approve ... --said "<user's words>"`.

## Checkpoints

After each stage pass the gate with `solis run done <slug>` (see the checkpoint protocol). Between stages, the project must still build; do not leave a stage with code that does not compile.

## Reviews

Stages with a reviewer follow the reviewer protocol: the conductor dispatches the reviewer; each round starts with `solis run review <slug>`, which the engine counts up to `reviewer_max_iterations`, and the lead fixes the findings.
