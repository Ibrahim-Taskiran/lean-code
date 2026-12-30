# lean-code

AI writes short code that fits your project and does not repeat it. When the agent is done, a guard checks the
result without spending tokens.

For **Claude Code** and **Codex** (plugin with guard) and **Antigravity** (rules and commands). Works with any language.

1. **Rules** (five lines, always loaded): search the project first, write the smallest change, name things in the
   project's words, keep the messages that a user needs, one small test.
2. **`find`**: one command that answers "does this already exist?" with paths and lines instead of file contents.
3. **Guard** (Claude Code, Codex): runs when the agent stops and checks the files that changed:
   - **Tests**: it runs your test command. If a test fails, only the lines of the failure go to the agent.
   - **Copies**: a new function does exactly what an existing one does, or a block is copied from another file.
   - **Unused**: the change removed the last use of a function, but the function is still there.

   It also reads the JavaScript inside HTML pages.

The agent hears about each problem once, and nothing at all if the change is clean, so that costs 0 tokens. You get one
line after each change to the code. The model does not see it:

```text
lean-code: files 3, +42 -10 | tests passed (8 s) | copies 0 | unused 0
```

**Why, if there is [ponytail](https://github.com/DietrichGebert/ponytail)?** ponytail gives advice before the agent
writes. lean-code gives proof when the agent is done. The rules alone are no reason to switch: the difference in code
length is not certain (next section). Installing both brought no advantage in four small new projects.

## Does it help?

18 tasks in three public repositories, Claude Haiku 5.5, hidden tests, one run per task. Change against no skill, with a
95% interval:

| | no skill | lean-code | ponytail 5.3.3 |
|---|---|---|---|
| Hidden tests passed | 17/18 | 17/18 | 18/18 |
| Added code lines | 58.7 | 36.6, **-39% [-49, -29]** | 43.2, -32% [-40, -23] |
| Existing helper reused | 6/12 | 9/12 | 7/12 |
| Cost | $0.0136 | $0.0123, 0% [-19, +23] | $0.0109, -11% [-26, +5] |

So it gives **shorter code at about the same cost**. It is not proven to save tokens, and the differences to ponytail are
not certain. `find` ran in only 7 of the 18 sessions and reuse was not better in those, so its benefit is not proven. One
model and one run per task is a small sample, and the columns did not run at the same time.

**New projects.** Haiku 5.5 and Sonnet 5.6 built an expense tracker for the terminal and a to-do page from an empty folder,
one run each. Sums of the two projects:

| | no skill | lean-code | ponytail | both |
|---|---|---|---|---|
| Hidden checks passed, both models | 52/52 | 52/52 | 52/52 | 52/52 |
| Code lines, Haiku | 439 | **307** | 337 | 338 |
| Code lines, Sonnet | 323 | **251** | 270 | 298 |
| Cost, Haiku | $0.0099 | $0.0081 | $0.0102 | $0.0095 |
| Cost, Sonnet | $0.132 | $0.117 | $0.134 | $0.132 |

lean-code was the shortest in all four comparisons. Its tokens went from -43% to +55% depending on the project, so a saving
is not proven here either. Short had a price: lean-code said nothing about an empty list, one version ended in a traceback
on a damaged data file, one could lose data if it crashed while saving, and there were no tests. The code without a skill
only lacked the tests. The guard had nothing to report.

Two of the five rules were changed because of that. **Both tables show the rules before this change; the new ones have not
been measured yet.**

**The guard** in the first runs only looked for copies; it spoke in 2 of 18 and the agent left the code as it was. The tests
and the search for unused functions are newer and have not been measured with an agent yet. What is known:

- 28 of 105 benchmark sessions, with and without a skill, ended without a test run after the last edit. Of 66 results that
  were checked with the project's own tests, 3 were broken: two with an older lean-code, one with ponytail.
- In 1954 commits of eight public repositories it calls 30 functions unused; 28 of them were never used again. The check was
  written with these repositories in view, so expect less elsewhere. In commits written with AI it would have spoken about
  unused functions in 2.5% and about copies in 6%.

All numbers, misses and raw data: [A/B](bench/results/ab.md), [offline](bench/results/offline.md).

## Install

Needs Python 3.10+, nothing else. With [universal-ctags](https://github.com/universal-ctags/ctags) the symbols are more
exact; without it a regex fallback covers about 20 languages.

**Claude Code**

```text
/plugin marketplace add Ibrahim-Taskiran/lean-code
/plugin install lean-code@lean-code
```

**Codex**

```sh
codex plugin marketplace add Ibrahim-Taskiran/lean-code
codex plugin add lean-code@lean-code
```

Then open `/hooks` in Codex and trust the two hooks, also after an update. Without that Codex does not run them.

**Turn on the tests** (once per project). When the guard sees that your project has tests, the agent proposes this command
and you approve it (one short extra step per project). If you decline, it does not ask again and only looks for copies and
unused functions. You can also set the command yourself, change it, or remove it with `--unset`:

```sh
git config lean-code.test "npm test"
```

The guard runs without a permission prompt. So it runs only the command in your `.git/config`; a cloned repository cannot
bring its own. **You approve the command, not the code that it starts.** If the agent or a pulled branch changes the test
script, the guard runs the new one without asking. Turn it off before you work on code that you do not trust:
`git config --unset lean-code.test`. If you let the agent run every git command without asking, you will not see the
question either.

Tests that take more than 120 seconds are stopped and stay off until another command is set, for example one that runs only
the fast tests.

**Antigravity, or any of the three without the plugin**

```sh
git clone https://github.com/Ibrahim-Taskiran/lean-code
cd your-project
python /path/to/lean-code/lean-code/scripts/lean.py install --link antigravity   # or claude, codex
```

This places the skill folder as a symlink (Windows: junction) and writes the rules into `AGENTS.md` / `CLAUDE.md`.
`--copy` copies the folder instead; run it again to refresh the copy. `--user` installs for your user and leaves the
project's files alone.

To add the guard to Claude Code without the plugin, put this in `.claude/settings.json`:

```json
{ "hooks": { "Stop": [ { "hooks": [ { "type": "command", "timeout": 180,
  "command": "python \"$CLAUDE_PROJECT_DIR/.claude/skills/lean-code/scripts/lean.py\" hook" } ] } ] } }
```

The index lives in `<project>/.lean-code/` and ignores itself in git. Nothing leaves your computer.

## Commands

```text
lean.py find "parse date time" "format money"   # one group per need, at most 8 hits each
lean.py check [files]                           # default: files changed in git; no output means no problems
```

```text
# parse date time
src/utils/date.py:42 parse_date(text: str, fmt: str = ISO) -> date
~ scripts/legacy/conv.js:9 toDate(s)            <- "~" = regex fallback, less exact

SAME     sumLines (src/new.ts:1) = totalOrders (src/api/orders.ts:2)
DUP      src/api/orders.ts:88-101 ≈ src/api/invoices.ts:40-53 (56 tokens, exact)
PATTERN  src/api/x.ts:10-30 ≈ 7 files (95 tokens, exact)
UNUSED   formatTotal (src/utils/money.ts:14), only tests use it
```

## How it works

- **Index**: SQLite. `git diff` and `git status` name the changed files, so an update costs only those.
- **find**: words from names, paths and doc comments. It matches words, not meaning: on repositories it was not tuned on,
  the right symbol was in the first 8 hits for 60% of the needs.
- **SAME**: a hash of each function body with parameters and local variables numbered, so renamed copies match.
  17% false alarms on unseen repositories.
- **DUP / PATTERN**: winnowing fingerprints (k=20, w=20), extended token by token. Exact copies from 50 tokens, renamed
  copies from 78. Imports, types, data tables, generated files and tests are ignored. `DUP` had 8% false alarms.

- **UNUSED**: a name that the change removed somewhere and that is now nowhere else in the project outside comments and
  tests. Text and templates count as a use.
- **Guard**: a hook at the end of a turn. It checks what changed since its last check, also if the agent has committed it.
  In a project with 1300 code files it takes 0.2 s without changes, 0.5 s for one file, 2 s for ten, 10 s the first time.

## Limits

- On Windows, the Codex sandbox could not start a Python installed under the user profile, so `find` and `check` did not
  run there.
- In repositories with more than 5000 files the guard only runs the tests. Run `lean.py index` once to enable the rest.
  It also only runs the tests if more than 60 files changed.
- `UNUSED` compares names. A function that only a framework calls can be reported although it is needed.
- Tests that need a running editor or device, for example Unity tests, are not suited for the guard. Decline the question.
- Codex on Windows needs the `py` launcher for the guard. `codex exec` does not show the line for the user.
- Two agents that work in the same folder at the same time hear about each other's changes.
- Copies between classes under the same method name are only found from 50 tokens.

## Development

`python -m unittest discover -s tests`. Design document (Turkish): [docs/lean-code-tasarim-dokumani.md](docs/lean-code-tasarim-dokumani.md).

MIT License.
