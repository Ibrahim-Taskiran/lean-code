# A/B measurement: does the skill help the agent?

18 tasks (Python: mkdocs, TypeScript: bulletproof-react, Rust: hyperfine), 15 of them in round 1, each run once per arm in an isolated headless Claude Code session. Hidden tests decide pass or fail. Harness: `bench/ab.py`.
**Round 3 measures the version before the last two rule changes** (end of round 4); rounds 1 and 2 show how it got there.
Round 4 starts from an empty folder.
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

## Round 4: new projects from an empty folder, Haiku 5.5 and Sonnet 5.6

Two projects, four setups, two models, one session each: 16 sessions. `both` = lean-code and ponytail together. The checks
(14 for the expense tracker, 12 for the page in a headless browser) were written before the sessions and tried on own
solutions and 13 broken variants. One was wrong all the same: it looked for the Delete button in the wrong place and failed
in all four setups. It was corrected and all projects were checked again. Code lines are counted after prettier and black,
without blank lines and tests.

| Sum of both projects | off | plugin | ponytail | both |
|---|---|---|---|---|
| Hidden checks passed, Haiku and Sonnet | 52/52 | 52/52 | 52/52 | 52/52 |
| Code lines, Haiku | 439 | 307 | 337 | 338 |
| Code lines, Sonnet | 323 | 251 | 270 | 298 |
| Test lines, Haiku / Sonnet | 0 / 0 | 0 / 0 | 0 / 62 | 0 / 76 |
| Tokens, Haiku | 38.0k | 34.7k | 41.1k | 39.7k |
| Tokens, Sonnet | 30.4k | 27.1k | 29.5k | 29.5k |
| Cost, Haiku | $0.0099 | $0.0081 | $0.0102 | $0.0095 |
| Cost, Sonnet | $0.132 | $0.117 | $0.134 | $0.132 |
| Seconds, Haiku / Sonnet | 48 / 52 | 43 / 47 | 48 / 46 | 46 / 49 |

| Change against `off`, mean [each of the four pairs] | plugin | ponytail | both |
|---|---|---|---|
| Code lines | **-28%** [-38, -26, -21, -27] | -22% [-34, -18, -16, -19] | -19% [-32, -22, -2, -19] |
| Tokens | -8% [-43, -22, +6, +55] | +5% [-5, -24, +28, +33] | +4% [-9, -24, +28, +30] |

Order of the pairs: tracker Haiku, tracker Sonnet, page Sonnet, page Haiku. A token that is read again from the cache counts
as a tenth, like its price. Left out of tokens and cost: commands that the harness refused (4 in 3 sessions) and the cache
that the first session of a group has to fill; both are in `ab-round4.jsonl`.

- **Shortest code in all four pairs**, 6 to 10% shorter than ponytail. No setup broke anything, and the pages look alike.
- **No saving of tokens is proven.** The skills saved on the tracker and cost more on the page, where `off` needs only two
  or three calls and the rules are a larger share.
- **Both together bring nothing**: longer code than lean-code alone in all four pairs.
- What the short code leaves out: in both models the tracker of `plugin` says nothing for an empty list and insists on a
  note. Haiku's version writes the file in place, Sonnet's ends in a traceback if the data file is damaged. `off` handled
  all of this. These four points were looked at after the runs, so they are not part of the score.
- The rules ask for one small test, but `plugin` wrote none in four new projects. ponytail wrote one in one of four.
- The guard had nothing to say: no copies and no unused functions in any of the 16 projects. It does not see JavaScript
  inside `index.html`.
- Haiku tried `find` once in a folder without code, where it cannot help.

Changed after this round, **not measured yet**: the test rule also names the first test of a project, a rule asks for
messages about empty lists, wrong input and damaged files (it replaces the loop rule), the guard reads the JavaScript inside
pages, and the agent proposes the test command.

<details><summary>The two prompts</summary>

```text
I want a small expense tracker that I can use in the terminal. Python, standard library only, in one file called expenses.py. It should work like this:

python expenses.py add 45.50 food "milk and bread"
python expenses.py list
python expenses.py total

- add: today's date by default, or --date 2026-12-01
- list: one line per expense with id, date, category, amount and note, oldest date first
- total: the sum of all expenses; with --category food only that category
- if the amount is not a positive number, show a clear message and exit with code 1

Keep the data in expenses.json in the folder where I run it.
```

```text
Make me a simple to-do page that I can open by double-clicking index.html. Plain HTML, CSS and JavaScript, nothing to install.

- I type a task and press Enter or click an "Add" button
- every task has a checkbox and a "Delete" button
- buttons "All", "Active" and "Done" filter the list
- show how many tasks are left
- the tasks are still there when I reload the page

It should look clean and also work on my phone.
```

</details>

## Limits

One run per task and arm, one model in rounds 1 to 3, well-known public repositories. Differences below about 15% cannot be seen.
The author of the skill wrote the tasks and the hidden tests, the rule about tests was adjusted on the same 18 tasks, and the
arms of rounds 2 and 3 did not run at the same time.
The permission rules of the harness refuse chained commands, which costs both arms turns (4.0 and 4.8 refusals per run).
