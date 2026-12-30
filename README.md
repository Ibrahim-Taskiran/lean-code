# lean-code

AI writes short, fast code that fits your project and does not repeat it. When the agent is done, a guard checks the
result without spending tokens.

For **Claude Code** (plugin with guard), **Codex** and **Antigravity** (rules and commands). Works with any language.

1. **Rules** (five lines, always loaded): search the project first, write the smallest change, name things in the
   project's words, no search or I/O inside a loop over unbounded data, one small test.
2. **`find`**: one command that answers "does this already exist?" with paths and lines instead of file contents.
3. **Guard** (Claude Code): runs when the agent stops. Silent if the changes are clean, so it costs 0 tokens. It speaks
   once when a new function does exactly what an existing one does, or when a block is copied from another file.

## Does it help?

18 tasks in three public repositories, Claude Haiku 5.5, hidden tests, one run per task. Change against no skill, with a
95% interval:

| | no skill | lean-code 1.0 | ponytail 5.3.3 |
|---|---|---|---|
| Hidden tests passed | 17/18 | 17/18 | 18/18 |
| Added code lines | 58.7 | 36.6, **-39% [-49, -29]** | 43.2, -32% [-40, -23] |
| Existing helper reused | 6/12 | 9/12 | 7/12 |
| Cost | $0.0136 | $0.0123, 0% [-19, +23] | $0.0109, -11% [-26, +5] |

So it gives **shorter code at about the same cost**. It is not proven to save tokens, and the differences to ponytail are
not certain. No benefit was measured for two parts: the guard spoke in 2 of the 18 runs and the agent left the code as it
was, and the two tasks that need the rule about loops were solved well without it. One model and one run per task is a
small sample. All numbers, misses and raw data: [A/B](bench/results/ab.md), [offline](bench/results/offline.md).

## Install

Needs Python 3.10+, nothing else. With [universal-ctags](https://github.com/universal-ctags/ctags) the symbols are more
exact; without it a regex fallback covers about 20 languages.

**Claude Code**

```text
/plugin marketplace add Ibrahim-Taskiran/lean-code
/plugin install lean-code@lean-code
```

**Codex, Antigravity, or Claude Code without the plugin**

```sh
git clone https://github.com/Ibrahim-Taskiran/lean-code
cd your-project
python /path/to/lean-code/lean-code/scripts/lean.py install --link codex   # or claude, antigravity
```

This places the skill folder as a symlink (Windows: junction) and writes the rules into `AGENTS.md` / `CLAUDE.md`.
`--copy` copies the folder instead; run it again to refresh the copy. `--user` installs for your user and leaves the
project's files alone.

To add the guard to Claude Code without the plugin, put this in `.claude/settings.json`:

```json
{ "hooks": { "Stop": [ { "hooks": [ { "type": "command", "timeout": 60,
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
```

## How it works

- **Index**: SQLite. `git diff` and `git status` name the changed files, so an update costs only those.
- **find**: words from names, paths and doc comments. It matches words, not meaning: on repositories it was not tuned on,
  the right symbol was in the first 8 hits for 60% of the needs.
- **SAME**: a hash of each function body with parameters and local variables numbered, so renamed copies match.
  17% false alarms on unseen repositories.
- **DUP / PATTERN**: winnowing fingerprints (k=20, w=20), extended token by token. Exact copies from 50 tokens, renamed
  copies from 78. Imports, types, data tables, generated files and tests are ignored. `DUP` had 8% false alarms.

## Limits

- On Windows, the Codex sandbox could not start a Python installed under the user profile, so `find` and `check` did not
  run there.
- The guard skips the first index of repositories with more than 5000 files. Run `lean.py index` once to enable it.
- Copies between classes under the same method name are only found from 50 tokens.

## Development

`python -m unittest discover -s tests`. Design document (Turkish): [docs/lean-code-tasarim-dokumani.md](docs/lean-code-tasarim-dokumani.md).

MIT License.
