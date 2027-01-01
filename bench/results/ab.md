# A/B measurement: does lean-code help the agent?

Real headless Claude Code sessions, each in its own copy of a public project: mkdocs (Python), bulletproof-react (TypeScript)
and hyperfine (Rust). Hidden tests, which the agent never sees, decide whether a task is solved. Harness: `bench/ab.py`,
tasks: `bench/tasks`, raw data: `ab-round*.jsonl`. Changes are geometric means of the ratios per task to the sessions without
a skill, with a bootstrap 95% interval.

**Round 5 measures version 1.0.0.** Rounds 1 to 4 show how it got there, round 6 the rules for subagents in 1.1.0, round 7
stronger models.

## Round 7: Opus 5.6 and Sonnet 5.6 (commit 8fef317, after version 1.1.0, 171 sessions)

The rules and the checks are those of 1.0.0. New is how the guard handles slow and missing tests. Same tasks, projects, setups and
Claude Code (2.1.358) as in round 5, effort medium. All setups of a group ran side by side. Raw data: `ab-round7-*.jsonl`.

### Small changes that break a test in another file (144 sessions)

| Opus 5.6, three sessions per task and setup | off | lean-code | one line |
|---|---|---|---|
| **The project's tests pass at the end** | 21 of 24 | **24 of 24** | **24 of 24** |
| The change itself is right (hidden test) | 24 of 24 | 24 of 24 | 24 of 24 |
| The agent ran tests after its last edit | 18 of 24 | 22 of 24 | 22 of 24 |
| Cost | $0.240 | $0.249, +11% [0, +29] | $0.248, +14% [-5, +51] |
| Seconds, mean / median | 45 / 42 | 64 / 57 | 96 / 52 |

| Sonnet 5.6, three sessions per task and setup | off | lean-code | one line |
|---|---|---|---|
| **The project's tests pass at the end** | 20 of 24 | **24 of 24** | **24 of 24** |
| The change itself is right (hidden test) | 24 of 24 | 24 of 24 | 24 of 24 |
| The agent ran tests after its last edit | 20 of 24 | 24 of 24 | 24 of 24 |
| Cost | $0.129 | $0.142, +15% [-1, +38] | $0.142, +18% [+2, +45] |
| Seconds, mean / median | 39 / 34 | 65 / 59 | 88 / 52 |

- **Strong models mostly keep the tests in order by themselves.** Six of the seven sessions with a broken test belong to one task,
  the text of an empty table (`ch4`), and there it happened in all six sessions without help. Every time the agent changed the
  text in the code and in an end-to-end test, did not see the unit test that looks for `/no entries/i`, and said that it had not
  run the tests.
- In the seventh session Sonnet did run tests, and 17 failed for another reason: two test files of mkdocs fail if they run in
  that order, also without any change. It took this for a problem of the installation and missed the test that it had broken.
- **The guard reported a failed test in 10 of the 48 sessions.** Nine times the change had broken it, and the agent corrected all
  nine. Once a test failed at random, the one from round 5 that fails when a minute ends while it runs. Opus found that out with
  one more run of the tests, changed nothing and said so.
- In all 57 sessions with lean-code of this round the line for the user ended with `tests passed`. The new messages for slow
  and missing tests never appeared where tests had run.
- **The one line does the same job for the same price**, as in round 5. In 4 of the 18 sessions in
  the React project the agent started `npm test` in a way that does not end, and waited until its own time limit, five to ten
  minutes. In the other 44 sessions the line was faster than the guard, 54 against 65 seconds in the mean of all.
- lean-code does not make small changes shorter: -1% [-3, 0] lines of code with Opus, +7% [-1, +21] with Sonnet.

### Larger features (27 sessions)

| Opus 5.6, nine tasks, one session per task and setup | off | lean-code | ponytail |
|---|---|---|---|
| Solved (hidden test), and the project's tests pass | 9 of 9 | 9 of 9 | 9 of 9 |
| **Added lines of code** | 91 | **60, -27% [-38, -16]** | **77, -22% [-27, -15]** |
| The helper that the project already has is used | 6 of 7 | 7 of 7 | 7 of 7 |
| Cost | $0.566 | $0.554, +9% [-6, +30] | $0.553, -1% [-11, +14] |
| Seconds, mean / median | 91 / 81 | 95 / 83 | 85 / 67 |

- **Both make the code shorter, and neither is better.** Compared directly, lean-code wrote -6% [-24, +12] lines, less than
  ponytail in 4 of 9 tasks. The means differ because of one task (`rs5`: 296 lines without a skill, 141 with lean-code, 297 with
  ponytail); without it they are 50 and 49.
- The guard reported one copy, the column settings of a table. Opus kept it and said why.
- The rules were adjusted on these tasks with Haiku, so expect less in your project.

### What happened on the way

- The plan had one session per task and setup for the small changes. After the first 24 with Opus it was raised to three, as with
  Haiku in round 5, because they had used little of the usage limit. Until then it was 7 of 8 without help, 8 of 8 with the
  line and 8 of 8 with lean-code. The results of Sonnet were not known yet.
- **18 sessions with Sonnet do not count.** Files had disappeared from the Python environment of mkdocs, which was in a temporary
  folder, so every run of its tests failed with `No module named pytest`, in all three setups alike. All projects were set up
  anew in another folder, and the 18 sessions were run again.
- That showed an error in `ab.py setup`: on a new computer the setup of the React project failed, because its `.env` was missing.
  It is corrected.

### The second try for slow tests

hyperfine built from nothing on one processor core, three changes one after the other. The limit was set to 70 instead of 120
seconds for both versions, so that the first build does not fit in:

| | 1.1.0 | commit 8fef317 |
|---|---|---|
| First change | stopped after 70 s and now off | stopped after 70 s, one more try after the next change |
| Second change | off | tests passed (54 s) |
| Third change | off | tests passed (19 s) |

## Round 6: rules for subagents (version 1.1.0, 18 sessions)

In Claude Code a subagent does not see what the plugin gives the main agent at the start: asked for the section "Lean code" in
its context, it said no with 1.0.0 and quoted the first rule with the new version. The nine larger tasks of the 18, one session
per task and version with Haiku 5.5. The request told the main agent to give the whole task to one `general-purpose` subagent,
and the main agent edited nothing itself. Raw data: `ab-round6-subagents.jsonl`.

| | 1.0.0 | with rules for subagents |
|---|---|---|
| Solved (hidden test), and the project's tests pass | 9 of 9 | 9 of 9 |
| **Added lines of code, change** | | **-37% [-51, -22]** |
| Sessions that added lines of tests in files of their own | 3 of 9 | 7 of 9 |
| Cost, change | | -4% [-20, +18] |

The rules were adjusted on these tasks in rounds 1 to 3, so expect less in your project. With one session per task a single
number says little, and no saving of cost is proven.

## Round 5: version 1.0.0

| Setup | What it is |
|---|---|
| `off` | no skill |
| `lean-code` | this repository as a plugin, with the project's own test command set in `lean-code.test` |
| `ponytail` | the ponytail plugin 5.3.3, mode full, in an isolated copy. Version 5.4.0 has the same rules |
| `one line` | no plugin, a `CLAUDE.md` with "Before you finish, run all tests of this project and fix what your change broke:" and the same test command |

Claude Code 2.1.358. The model is Haiku 5.5 where nothing else is said. Two details of the guard changed after these runs: it
waits while the agent's own test run is still going on, and it runs failed tests again if the agent finds nothing to correct.

### Small changes that break a test in another file (128 sessions)

Eight everyday requests, such as "The Submit buttons in the comment and discussion forms should say Save". **They were chosen
because the obvious change breaks an existing test in another file**, which is what the guard is for. The requests do not
mention tests. After the session the project's own tests were run, with everything that the agent changed in them.

| Haiku 5.5, three sessions per task and setup | off | lean-code | ponytail | one line |
|---|---|---|---|---|
| **The project's tests pass at the end** | 12 of 24 | **24 of 24** | 12 of 24 | **24 of 24** |
| The change itself is right (hidden test) | 24 of 24 | 24 of 24 | 24 of 24 | 24 of 24 |
| The agent ran tests after its last edit | 10 of 24 | 22 of 24 | 9 of 24 | 22 of 24 |
| Cost | $0.0079 | $0.0099, +34% [+7, +65] | $0.0079, +2% [-13, +17] | $0.0102, +43% [+3, +101] |
| Seconds, mean / median | 46 / 20 | 107 / 94 | 47 / 16 | 224 / 70 |

| Sonnet 5.6, one session per task and setup | off | lean-code | ponytail | one line |
|---|---|---|---|---|
| **The project's tests pass at the end** | 6 of 8 | **8 of 8** | 6 of 8 | **8 of 8** |
| The change itself is right (hidden test) | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 |
| Cost | $0.112 | $0.123, +13% [-6, +38] | $0.123, +11% [+3, +23] | $0.125, +20% [-8, +59] |

- In 12 of the 24 Haiku sessions the guard reported tests that the change had broken. **The agent corrected all 12.** One more
  report was about a test that fails when a minute ends while it runs; the agent found that out with two more calls. With
  Sonnet the guard reported and the agent corrected 3 of 8.
- In three of the eight tasks every setup kept the tests in order without help. In the other five it was 3 of 15 without a
  skill, 3 of 15 with ponytail and 15 of 15 with lean-code.
- The price is about $0.002 and the time of the tests, 15 to 45 seconds per run on a busy computer.
- Most of the 24 sessions of `off` and `ponytail` that left a broken test said openly that they had not run the tests. In 16 of
  them the harness had refused nothing, in 3 it had refused a test command that a user might have allowed.

**One line in `CLAUDE.md` is enough to keep the tests in order**, and it costs the same. There are two differences:

- In the React project `npm test` starts vitest, which waits for changes and never ends unless `CI` is set. The guard sets it.
  Told to run `npm test`, Haiku waited ten minutes or more in 6 of 9 sessions, found the reason and went on. Sonnet waited five
  minutes in 2 of 3. In one session the agent then wanted to stop every Node program on the computer
  (`taskkill /F /IM node.exe`), which the harness refused. In the other six tasks the line was faster than the guard: 70
  against 116 seconds.
- The line does not change how much code the agent writes, see the next table.

### New features in existing projects (88 sessions)

The 18 tasks of rounds 1 to 3, 3 to 200 lines each. Six tasks ran twice, except with the line.

| | off | lean-code | ponytail | one line |
|---|---|---|---|---|
| Solved (hidden test) | 23 of 24 | 22 of 22 | 24 of 24 | 18 of 18 |
| **Added lines of code** | 58 | **33, -39% [-52, -21]** | 42, -26% [-36, -14] | 54, -4% [-14, +6] |
| Added lines of tests | 17 | 19 | 13 | 39 |
| An existing helper was reused where there is one | 10 of 16 | 12 of 15 | 10 of 16 | 6 of 12 |
| Cost | $0.0121 | $0.0115, -1% [-11, +10] | $0.0108, -7% [-16, +3] | $0.0129, +6% [-10, +26] |
| Seconds | 61 | 85 | 62 | 67 |

- **Shorter code that solves the same**: 39% fewer lines than without a skill and 17% [2, 31] fewer than with ponytail. The
  rules were adjusted on these tasks in rounds 1 to 3, so expect less in your project.
- No saving of tokens or cost is proven.
- Here the change rarely breaks something elsewhere: the guard reported one failing test, and the agent corrected it.

### Larger features with a stronger model (Sonnet 5.6, 27 sessions)

The nine larger tasks of the 18, one session per task and setup.

| | off | lean-code | ponytail |
|---|---|---|---|
| Solved (hidden test), and the project's tests pass | 9 of 9 | 9 of 9 | 9 of 9 |
| **Added lines of code** | 77 | 58, -21% [-32, -8] | 57, -23% [-31, -14] |
| An existing helper was reused where there is one | 6 of 7 | 7 of 7 | 6 of 7 |
| The agent ran tests after its last edit | 5 of 9 | 8 of 9 | 9 of 9 |
| Cost | $0.21 | $0.20, +3% [-7, +15] | $0.21, +6% [-4, +17] |
| Seconds | 68 | 89 | 65 |

- **With the stronger model lean-code and ponytail are equally short.**
- The guard spoke in 2 of 9 sessions. It found a copied block in both: one agent made a shared component of it, the other one
  explained why it leaves it. In one of them it also reported a test that had run out of its ten seconds on the busy computer.

### New projects from an empty folder (Haiku 5.5 and Sonnet 5.6, 48 sessions)

The two projects and the 26 checks of round 4. Lines are counted after prettier and black, without blank lines.

| Three sessions per project and model | off | lean-code | ponytail |
|---|---|---|---|
| Checks passed | 156 of 156 | 156 of 156 | 156 of 156 |
| Code lines, Haiku: tracker / page | 117 / 306 | 94 / 259 | 81 / 260 |
| Code lines, Sonnet: tracker / page | 101 / 231 | 93 / 232 | 82 / 221 |
| **Code lines, change** | | -11% [-20, -15, -8, 0] | -18% [-31, -15, -18, -4] |
| Projects with a test, Haiku / Sonnet | 0 of 6 / 0 of 6 | 0 of 6 / 5 of 6 | 0 of 6 / 1 of 6 |
| Cost, change | | +12% [+12, +12, +4, +20] | +18% [+14, +23, -3, +44] |
| Tracker: says that the list is empty | 6 of 6 | 6 of 6 | 1 of 6 |
| Tracker: message, no traceback, for a damaged data file | 6 of 6 | 6 of 6 | 4 of 6 |
| Tracker: replaces the data file in one step | 6 of 6 | 6 of 6 | 4 of 6 |

In brackets: tracker and page with Haiku, tracker and page with Sonnet. The last three rows were looked at after the runs of
round 4 and are not part of the 26 checks. The column of lean-code ran about three hours after the others. Its version with
the search line ran together with them and came to the same: -10% code, +14% cost, 6 of 6 projects of Sonnet with a test.

- **The rule about messages works, and it has a price.** In round 4 the trackers of lean-code said nothing for an empty list
  and one crashed on a damaged file; now all six handle both. The code is 11% shorter than without a skill, in round 4 it was
  28%. ponytail is shorter now.
- The rule about the first test works with Sonnet, not with Haiku.
- In every session with a test the guard asked for the test command, the agent proposed one, a script approved it in place of
  the user, and the tests ran.

### Two requests one after the other (Sonnet 5.6, 6 projects, 12 sessions)

The same two projects with a second request in the same conversation: the tracker also gets income and a balance and moves its
data to SQLite, the page gets due dates, editing and a button that removes the finished tasks. One run per project and setup.

| After the second request | off | lean-code | ponytail |
|---|---|---|---|
| Checks passed | 42 of 42 | 42 of 42 | 42 of 42 |
| Code lines: tracker / page | 142 / 385 | 112 / 314 | 102 / 309 |
| Projects with a test | 0 of 2 | 2 of 2 | 1 of 2 |
| Cost of all four sessions | $0.35 | $0.35 | $0.37 |

The guard asked for the test command once per project and ran the tests of the agent after both requests.

### Changes that remove the last use of a function (32 sessions)

Four requests such as "Deleting a comment, a discussion or a user should happen as soon as I click the button, without asking
'Are you sure?'". **They were chosen for this report of the guard.** Two sessions per task and setup.

| | off | lean-code | ponytail | one line |
|---|---|---|---|---|
| **The function that nobody uses any more is gone** | 0 of 8 | **8 of 8** | 0 of 8 | 0 of 8 |
| The project's tests pass at the end | 8 of 8 | 8 of 8 | 7 of 8 | 8 of 8 |
| Cost | $0.0136 | $0.0190, +38% [+23, +51] | $0.0134, -5% [-14, +5] | $0.0099, -28% [-45, -6] |

The guard reported the function in 6 of the 8 sessions; in the other two the agent had already removed it. Without lean-code
some agents said in their answer that they had left it. A fifth task was dropped: without ponytail the agent took the request
for an instruction about its own answers and changed nothing.

Copies are rare: apart from the two in the larger features, the guard found none in the 22 sessions with new features. How
often its reports are right is measured without an agent in [offline.md](offline.md).

### How often the guard speaks, and is it right?

In the 87 Claude Code sessions with lean-code it reported something 26 times: 18 times failing tests, 6 times a function
without a use, twice a copied block. **23 times the agent corrected something.** Twice a test had failed at random, and one
copy was kept with a reason. In 7 of the 14 new projects it also asked once for the test command.

### Antigravity (Gemini 4 neon medium, 20 sessions)

The eight small changes, one session per setup, with the command line version 1.6.6 in the free quota.

- The project's tests pass at the end in 8 of 8 sessions without a skill and in 8 of 8 with lean-code. **Gemini ran the tests by
  itself in every session**, so there was nothing left for the guard to improve.
- The guard gave one false alarm: the agent had ended its turn while its own `cargo test` was still running, and the two runs
  disturbed each other. The guard now waits in that case. Four more sessions with the two Rust tasks had no false alarm, and
  the guard waited in one of them as intended.
- In one of these four the agent had run only a part of the tests and said that they pass. The guard found a broken test in
  another file, and the agent corrected it.

### Tried and not kept

| Idea | Result |
|---|---|
| `find`, a search in the names of the project, with a line about it in the rules (24 small changes, 23 features, 12 new projects) | without it the result was the same: tests in order in 24 of 24, helpers reused in 12 of 15 sessions instead of 11 of 15, and no longer code |
| The search as an item of its own in the rules (12 tasks, 24 sessions) | `find` ran in 11 of 12 sessions instead of 5, but an existing helper was reused in 8 instead of 9 |
| The rules name the test command, so that the agent runs all tests before the guard does (24 small changes, 18 features) | tests in order in 24 of 24 as well, but features cost 18% [3, 34] more, and the agent waited for `npm test` in 9 of 9 sessions with the React project |
| The guard skips its test run when the agent has just run all tests | possible in 7 of 69 sessions with Haiku. The output mostly goes through `tail`, so the result of the run is lost |
| The guard adds "I run them again" to its report, so that the agent does not (4 tasks, 12 sessions) | the agent still ran the tests itself, 2.3 times instead of 2.2 |

## How it got there: rounds 1 to 4

One session per task and setup, so differences below about 15% cannot be seen. The setups of rounds 2 and 3 did not run at the
same time. `off` = no skill.

### Round 1: skill v0.2 workflow with the fixed engine, Haiku 5.5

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

#### What each part contributed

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

### Round 2: rules, rules plus tools, and another plugin, Haiku 5.5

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

#### Reading

- Shortest code and most reuse with `find`. Against ponytail: -16% [-30, 0] code lines, but **+31% [+14, +49] cost**.
- **The skill did not save tokens.** The extra cost comes with the tests: in the 8 tasks where `off` and `find` agree on
  whether to write tests, the cost is equal (+1% [-22, +34]); in the other 10 it is +30% [-2, +77]. Test and build calls
  rose from 4.8 to 6.2 per run, ponytail made 3.2.
- `find` was called exactly once in all 18 runs. Against `rules` it costs no more (-9% [-20, +4]).
- The hook spoke in 6 of 18 runs. One report was used (a copied test in the same file was deleted), five were read and
  left alone. It did not lower the number of duplicates in these tasks.
- The rule about work inside loops shows no effect: both tasks that need it scaled in every arm, `off` included.

#### Decisions

| Part | Decision |
|---|---|
| `find` | keep, and name the command in the rules block |
| Test rule | shorten to one small test next to the existing ones |
| Hook | keep, it costs nothing when silent; speak only about whole functions and exact copies in another file. The one report that was used would no longer appear |
| Loop rule | keep one line, **unproven** |
| `SIMILAR` | removed, see `offline.md` |

### Round 3: the plugin with a shorter test rule, Haiku 5.5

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

### Round 4: new projects from an empty folder, Haiku 5.5 and Sonnet 5.6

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

Changed after this round and measured in round 5: the test rule also names the first test of a project, a rule asks for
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

- The author of the plugin wrote the tasks and the hidden tests, and chose two groups of tasks for the guard: the small
  changes and the ones that remove the last use of a function. The rules were adjusted on the 18 tasks with new features,
  which were used again in round 5.
- Three sessions per task and setup for the small changes and for the new projects, one or two elsewhere. Removed functions
  and subagents were measured only with Haiku 5.5, the smallest model, and Opus 5.6 only with small changes and larger features.
- Three well-known public repositories, which the models may know. Claude Code, a small trial with Antigravity, no measurement
  with Codex.
- In round 5 not all setups ran at the same time: in the small changes lean-code and the line ran some hours after the other two, on a
  computer that had more or less to do. So the times are rough.
- The harness refuses chained commands and everything that is not on its list, and nobody is there to allow them. That costs all
  setups turns, and some tests that a user would have allowed did not run.
- The test command was set before the sessions in existing projects. A user has to approve it once.
