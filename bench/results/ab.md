# A/B measurement: does the skill help the agent?

15 tasks (Python: mkdocs, TypeScript: bulletproof-react, Rust: hyperfine; 6 small, 6 medium, 3 large), each run once
per arm in an isolated headless Claude Code session. Hidden tests decide pass or fail. Harness: `bench/ab.py`.
Changes are geometric means of per-task ratios to the arm without the skill, with a bootstrap 95% interval.

## Round 1: skill v0.2 workflow with the fixed engine, Haiku 5.5

`on` = skill folder plus rules block: load `SKILL.md`, run `find` before and `check` after.

| Metric | off | on | Change |
|---|---|---|---|
| Hidden tests passed | 14/15 | 14/15 | same |
| Added code lines | 63.7 | 46.2 | **-29% [-41%, -15%]** |
| Added test lines | 29.0 | 11.3 | -60% [-85%, +8%] |
| Cost | $0.0156 | $0.0144 | 0% [-13%, +13%] |
| Total tokens | 537k | 458k | -7% [-21%, +10%] |
| Turns | 23.5 | 23.3 | +5% [-11%, +23%] |
| Existing helper reused | 6/11 | 7/11 | no evidence |

## What each part contributed

| Part | Evidence | Decision |
|---|---|---|
| "Write minimal" rules | Only part that can explain the shorter code: `find` rarely changed what was reused | keep, shorten |
| Same rules, side effect | Less test code in 9 of the 10 tasks where either arm wrote tests; `rs5` ended with code that does not compile | add "less code, not less work" |
| `check` as a step | Ran in 9 tasks. 0 useful findings: 4 `CCN` lines about functions that were already complex, 5 `SIMILAR` lines about trait methods. Often retried because it was chained with other commands | no longer a step; silent Stop hook instead |
| `CCN` / lizard | see above | removed |
| `SIMILAR` for methods | the same name in two types is polymorphism | removed for methods |
| `references/complexity-patterns.md` | read in 0 of 15 tasks | removed, one rule line kept |
| `references/checklist.md` | read in 1 of 15 tasks, after `find` was refused | removed |
| `find` | Ran in 10 tasks. The expected helper was in the output in 5 of 8 cases, and reuse was +1 of 11 | open: round 2 |
| Loading `SKILL.md` | 13 of 15 tasks, one extra call and about 780 tokens | rules block alone may be enough: round 2 |

## Limits

One run per task and arm, one model, well-known public repositories. Differences below about 15% cannot be seen.
The permission rules of the harness refuse chained commands, which costs both arms turns (4.0 and 4.8 refusals per run).
