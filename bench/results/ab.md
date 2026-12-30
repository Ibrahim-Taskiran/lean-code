# A/B measurement: does the skill help the agent?

18 tasks (Python: mkdocs, TypeScript: bulletproof-react, Rust: hyperfine), 15 of them in round 1, each run once per arm in an isolated headless Claude Code session. Hidden tests decide pass or fail. Harness: `bench/ab.py`.
**Round 3 measures the released version**; rounds 1 and 2 show how it got there.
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

## Round 2: rules, rules plus tools, and another plugin, Haiku 5.5

- `rules` = the five-line rules block only.
- `find` = the same block, one line that names the `find` command, and the silent Stop hook.
- `ponytail` = the ponytail plugin 5.3.3, mode full, in an isolated copy (`rival` in the data).
- `off` = no skill. For the 15 older tasks these are the runs of round 1; same CLI version (2.1.358).

| Metric (18 tasks) | off | rules | find | ponytail |
|---|---|---|---|---|
| Hidden tests passed | 17/18 | 18/18 | 18/18 | 18/18 |
| Added code lines | 58.7 | 37.0, -40% [-51, -28] | 35.6, **-43% [-53, -31]** | 43.2, -32% [-40, -23] |
| Existing helper reused | 6/12 | 9/12 | **11/12** | 7/12 |
| Added test lines | 24.2 | 31.6 | 27.8 | 12.7 |
| Tasks with test edits | 9 | 16 | 17 | 10 |
| Cost | $0.0136 | $0.0142, **+28% [+2, +61]** | $0.0138, +16% [-5, +43] | $0.0109, **-11% [-26, +5]** |
| Total tokens | 463k | 459k, +29% [-4, +75] | 429k, +12% [-14, +48] | 333k, -18% [-37, +5] |
| Output tokens | 9.1k | 9.2k, +23% [-1, +54] | 9.6k, +21% [0, +50] | 7.1k, -18% [-31, -4] |
| Turns | 20.7 | 22.3, +25% [+1, +57] | 21.1, +16% [-9, +47] | 16.8, -15% [-28, 0] |
| Duplicate reports left (`check`) | 5 | 5 | 6 | 3 |

The mean and the change can point in different directions: the change weighs every task the same, the mean follows the
expensive ones.

### Reading

- Shortest code and most reuse with `find`. Against ponytail: -16% [-30, 0] code lines, but **+31% [+14, +49] cost**.
- **The skill did not save tokens.** The extra cost comes with the tests: in the 8 tasks where `off` and `find` agree on
  whether to write tests, the cost is equal (+1% [-22, +34]); in the other 10 it is +30% [-2, +77]. Test and build calls
  rose from 4.8 to 6.2 per run, ponytail made 3.2.
- `find` was called exactly once in all 18 runs. Against `rules` it costs no more (-9% [-20, +4]).
- The hook spoke in 6 of 18 runs. One report was used (a copied test in the same file was deleted), five were read and
  left alone. It did not lower the number of duplicates in these tasks.
- The rule about work inside loops shows no effect: both tasks that need it scaled in every arm, `off` included.

### Decisions

| Part | Decision |
|---|---|
| `find` | keep, and name the command in the rules block |
| Test rule | shorten to one small test next to the existing ones |
| Hook | keep, it costs nothing when silent; speak only about whole functions and exact copies in another file. The one report that was used would no longer appear |
| Loop rule | keep one line, **unproven** |
| `SIMILAR` | removed, see `offline.md` |

## Round 3: the released plugin, Haiku 5.5

`plugin` = this repository loaded as a plugin, with the decisions above. 18 new runs; the other columns are the runs of
rounds 1 and 2 (same CLI version, not run at the same time).

| Metric (18 tasks) | off | plugin | find (round 2) | ponytail |
|---|---|---|---|---|
| Hidden tests passed | 17/18 | 17/18 | 18/18 | 18/18 |
| Added code lines | 58.7 | 36.6, **-39% [-49, -29]** | 35.6 | 43.2 |
| Existing helper reused | 6/12 | 9/12 | 11/12 | 7/12 |
| Added test lines | 24.2 | 15.8 | 27.8 | 12.7 |
| Tasks with test edits | 9 | 12 | 17 | 10 |
| Cost | $0.0136 | $0.0123, **0% [-19, +23]** | $0.0138 | $0.0109 |
| Total tokens | 463k | 375k, -5% [-27, +24] | 429k | 333k |
| Output tokens | 9.1k | 8.5k, +1% [-20, +25] | 9.6k | 7.1k |
| Turns | 20.7 | 17.8, -2% [-22, +24] | 21.1 | 16.8 |
| Duplicate reports left (`check`) | 5 | 5 | 6 | 3 |

- **The shorter test rule worked**: -66% [-83, -38] test lines and -14% [-27, 0] cost against `find` of round 2. The
  skill now costs about the same as no skill. It still does not save tokens for certain.
- Against ponytail: -11% [-23, +4] code lines and +12% [-5, +35] cost. Neither difference is certain.
- **`find` ran in only 7 of 18 runs** (an 8th call was refused by the harness), in round 2 it was 18 of 18. Two things differ: the plugin prints the rules from a
  SessionStart hook while round 2 had them in `CLAUDE.md`, and the search line is no longer an item of its own. We do not
  know which one matters. Reuse was 3 of 5 with `find` and 6 of 7 without it, so its benefit is unproven.
- The failed test is `rs5`: the program prints `-99.88%`, the hidden test accepts one decimal place, which the prompt does
  not ask for. The existing helper would have given that format, but it was not reused. The test was left as it is.
- The guard spoke in 2 of 18 runs, about table columns and loading code that the project repeats everywhere. The agent
  read both reports and left the code alone. So far there is no measured benefit; it costs nothing when silent.

## Limits

One run per task and arm, one model, well-known public repositories. Differences below about 15% cannot be seen.
The permission rules of the harness refuse chained commands, which costs both arms turns (4.0 and 4.8 refusals per run).
