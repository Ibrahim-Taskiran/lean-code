# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [1.1.1] - 2027-01-01

### Fixed

- Tests that take more than 120 seconds get a second try after the next change before they stay off. A first run that had to
  build everything, for example with `cargo test`, turned them off for good.
- The line for the user says `no tests ran` instead of `tests passed` if the output of cargo, node, vitest, jest, mocha or
  unittest says that there was no test.
- In a project with a `uv.lock` the proposed test command is `uv run python -m pytest -q`.
- `bench/ab.py setup` copies the `.env` of the React project before it runs its tests, so it works on a new computer.

### Measured

- 171 sessions with Opus 5.6 and Sonnet 5.6 (`bench/results/ab.md`, round 7). In tasks that break a test in another file, all tests
  passed at the end in 48 of 48 sessions with lean-code and in 41 of 48 without. With Opus larger features got 27% shorter.

## [1.1.0] - 2026-12-31

### Added

- `{files}` in the test command stands for the changed files, so that vitest and jest run only the tests that belong to them.
  If all tests take more than 120 seconds, the agent proposes such a command once, and the user approves or declines it.
- Subagents get the rules in Claude Code and Codex. Until now only the main agent had them. In nine tasks with Haiku the code of
  subagents was 37% shorter (`bench/results/ab.md`, round 6). In Codex, trust the new hook in `/hooks`.

## [1.0.0] - 2026-12-31

### Added

- `SAME`: `check` reports a new function whose body equals an existing one, also with other names.
- `UNUSED`: `check` reports functions whose last use the change removed.
- Guard: a hook at the end of a turn (`lean.py hook`) for Claude Code, Codex and Antigravity that checks what changed since
  its last check in the session, also when the agent has committed it. The agent hears about each new problem once, the user
  gets one line (not in Antigravity, which has no place for it).
  - It runs the tests with the command from `git config lean-code.test`. In a project with tests the agent proposes the
    command once, and the user approves or declines it.
  - It looks for copies (`SAME`, exact `DUP`) and for unused functions.
- The plugin gives the agent the rules at session start, unless `AGENTS.md` or `CLAUDE.md` has them.
- Rules for naming and for the messages that a user needs.
- The JavaScript inside `.html` files is indexed and checked.
- Plugin manifests for Claude Code, Codex and Antigravity; CI on Linux, Windows and macOS.
- Offline benchmark (`bench/offline.py`) and A/B harness (`bench/ab.py`) with their results.

### Removed

- `find` and its line in the rules: without them agents reused existing code just as often and wrote no more
  (`bench/results/ab.md`, round 5). The agent searches with its own tools.
- `SIMILAR`: 74% false alarms on unseen repositories, also after limiting it to identical names.
- `CCN` / lizard check, the `impact` stub and the `references/` files: no use in 15 measured tasks.
- The rules about loops and complexity: the two tasks that need them were solved well without them.

### Changed

- Python 3.9 is enough, the version that comes with the developer tools of macOS.
- The design document is short and in English (`docs/design.md`). The first draft, in Turkish, is in the git history.
- `SKILL.md` is a five-line rules block plus the optional check; no step is mandatory. The rule about tests also covers new
  projects.
- `DUP` reports exact copies from 50 tokens (was 39), only blocks that are mostly new, a pair of changed files once,
  and no data tables.

### Fixed

- An index that is damaged or was written by another version is rebuilt instead of reused.
- `check` no longer takes minutes on large files with many repeats, such as data tables.
- Security: files in the scanned project could run or steer the tools (a local `lizard.py`, `.ctags.d/`, and on
  Windows a planted `git.exe` / `ctags.exe`).
- No `__pycache__` is written into a project's copy of the skill.
- `--root` pointing at a subdirectory of a git repository silently missed changes.
- `check` prints a note for paths it cannot check instead of looking clean; paths may be relative to the root, or go through a
  symbolic link or a short Windows name.
- `check` stops with an explanation in a folder without git that has more than 5000 files, for example your home folder,
  instead of reading all of it. `lean.py` without a command shows the help.
- An installed copy of the skill is no longer indexed or checked as project code.
- `install --copy` refreshes an earlier copy.
- `.tsx`, `.mts` and `.cts` files, arrow functions and exported constants are indexed.
- Multi-line imports and a UTF-8 BOM no longer count as code; a copy never spans an import block.
- `test.js`, `tests.py` and `spec.rb` count as test files, not only files in a test folder or with a prefix.

## [0.2.0] - 2026-12-02

### Added

- `install` command: writes the rules block into `AGENTS.md` / `CLAUDE.md` and links the skill folder
  for Claude, Codex or Antigravity (`--link`, `--user`).
- `index` command: incremental, git-aware symbol index in `.lean-code/`.
- `find` command: looks up existing functions, classes and helpers by name and tokens.
- `check` command: reports SIMILAR symbols, DUP and PATTERN copied code, and CCN complexity over the limit.

### Fixed

- `install`: junction created with normalized paths on Windows; `--user` leaves project rules untouched.
