# Details

## Commands

The guard runs by itself. To look for copies and unused functions by hand, use `lean.py` in the folder `lean-code/scripts` of
the plugin:

```text
lean.py check [files]     # default: files changed in git; no output means no problems
```

```text
SAME     sumLines (src/new.ts:1) = totalOrders (src/api/orders.ts:2)
DUP      src/api/orders.ts:88-101 ≈ src/api/invoices.ts:40-53 (56 tokens, exact)
PATTERN  src/api/x.ts:10-30 ≈ 7 files (95 tokens, exact)
UNUSED   formatTotal (src/utils/money.ts:14), only tests use it
```

## How it works

- **Index**: an SQLite file. `git diff` and `git status` name the changed files, so an update costs only those. With
  [universal-ctags](https://github.com/universal-ctags/ctags) the symbols are more exact; without it regular expressions
  cover about 20 languages. In HTML pages the JavaScript inside `<script>` is read, and the markup counts as a use.
- **SAME**: a hash of each function body with parameters and local variables numbered, so renamed copies match.
  17% false alarms on unseen repositories. Methods with the same name in two classes are left out because that is usually
  intended; `DUP` still finds them from 50 tokens.
- **DUP / PATTERN**: fingerprints of 20 tokens (winnowing), extended token by token. Exact copies from 50 tokens, renamed
  copies from 78. Imports, types, data tables, generated files and tests are ignored. `DUP` had 8% false alarms.
- **UNUSED**: a name that the change removed somewhere and that is now nowhere else in the project outside comments and
  tests. Text and templates count as a use.
- **Guard**: a hook at the end of a turn. It checks what changed since its last check in this session, also when the agent
  has committed it, but not what was pulled or what is inside a git submodule. It runs the tests first and then looks for
  copies and unused functions. The tests run with `CI=1` and without input, so that vitest and others do not wait for
  changes, and they are stopped after 120 seconds, twice in a row at most. If the agent's own test run or a subagent is still
  going on, the guard waits until the agent comes back. It sends the agent back three times per turn at most. In a project
  with 1300 code files it takes 0.2 s without changes, 0.5 s for one file, 2 s for ten and 10 s the first time, plus the time
  of your tests.

## Only the tests of the changed files

If all tests take too long, put `{files}` into the command. The guard replaces it with the files that changed since its last
check:

```sh
git config lean-code.test "npx vitest related --run {files}"
git config lean-code.test "npx jest --findRelatedTests --passWithNoTests {files}"
```

Both runners follow the imports to find the tests that reach a changed file. In three old sessions with a React project that
way found the same broken tests as the whole suite, in 5 to 9 seconds instead of 12 to 24. Your line then says `related tests
passed` or `no related tests`, because it is a weaker proof: a test that reaches the code without an import, for example
through a server or a command, is not found, and neither is one that breaks because a file was deleted. So keep the whole
suite if it is fast enough.

The paths are absolute, and the command starts in the top folder of the project. Do not put it into quotes of another shell,
such as `sh -c '...'`. If a file name has a character that a shell could take for a command, such as `&`, or if more files
changed than fit into one command, the guard does not run it and says so.

## What it stores

| Where | What |
|---|---|
| `<project>/.lean-code/` | the index. It ignores itself in git and can be deleted at any time |
| `<project>/.git/lean-code/` | what was checked and said, one small file per session |
| `<project>/.git/config` | `lean-code.test`: your test command. `lean-code.asked`: the question about it was asked |

`git config --remove-section lean-code` removes both settings, then the agent asks again.

## Differences between the agents

| | Claude Code | Codex | Antigravity |
|---|---|---|---|
| Rules and guard, rules for subagents | yes | after you trust the hooks in `/hooks` | yes |
| Line for the user | yes | yes, but not with `codex exec` | no, it has no place for one |
| Setting the test command | the agent asks, you approve | the agent asks, you approve | the agent shows it, you run it in a terminal |
| Tested with | 2.1.358 | 0.174.0 | command line version 1.6.6; the desktop app is not tested |

- **Codex on Windows**: the guard needs the `py` launcher. The sandbox could not start a Python that is installed under the
  user profile, so the agent could not run `lean.py check` itself there. The guard runs outside the sandbox.
- **Subagents** in Claude Code and Codex get the rules when they start, except those that only read (`Explore`, `Plan`). The
  guard checks their work at the end of the turn of the main agent. In Codex this follows its documentation and is not tested
  in a session yet.
- **Antigravity**: a subagent gets the rules, and the guard checks its work together with the turn of the main agent.

## Without the plugin

The rules work in every agent that reads `AGENTS.md` or `CLAUDE.md`. To write them there:

```sh
git clone https://github.com/Ibrahim-Taskiran/lean-code
cd your-project
python /path/to/lean-code/lean-code/scripts/lean.py install                 # the rules
python /path/to/lean-code/lean-code/scripts/lean.py install --link claude   # and the skill folder; also codex, antigravity
```

`--link` links the skill folder into your project. `--copy` copies the folder instead; run it again to refresh the copy.
`--user` installs for your user and leaves the project's files alone.

To add the guard to Claude Code as well, put this in `.claude/settings.json`:

```json
{ "hooks": { "Stop": [ { "hooks": [ { "type": "command", "timeout": 180,
  "command": "python \"$CLAUDE_PROJECT_DIR/.claude/skills/lean-code/scripts/lean.py\" hook" } ] } ] } }
```

For any other agent, `lean.py check` prints what the guard would say about copies and unused functions.
