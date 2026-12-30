# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Claude Code plugin and marketplace manifests; CI on Linux, Windows and macOS.
- Accented identifiers are folded (`günlükRapor` matches "gunluk rapor").
- Offline benchmark (`bench/offline.py`) and A/B harness (`bench/ab.py`).

- `hook` command: a Stop hook that runs `check` and speaks only on a new finding.

### Removed

- `CCN` / lizard check, the `impact` stub and the `references/` files: no use in 15 measured tasks
  (`bench/results/ab.md`).

### Changed

- `SKILL.md` is four rules plus the optional check; the `find` and `check` steps are no longer mandatory.
- `SIMILAR` reports only identical names (ignoring case and separators), and skips methods, single-word
  names, names defined in 3+ other files and generated files. Related names were false alarms on unseen repositories.
- `DUP` reports exact copies from 50 tokens (was 39).

### Fixed

- Security: files in the scanned project could run or steer the tools (a local `lizard.py`, `.ctags.d/`, and on
  Windows a planted `git.exe` / `ctags.exe`).
- No `__pycache__` is written into a project's copy of the skill.
- `--root` pointing at a subdirectory of a git repository silently missed changes.
- `check` prints a note for paths it cannot check instead of looking clean; paths may be relative to the root.
- An installed copy of the skill is no longer indexed or checked as project code.
- `install --copy` refreshes an earlier copy.
- `.tsx`, `.mts` and `.cts` files, arrow functions and exported constants are indexed.
- Multi-line imports and a UTF-8 BOM no longer count as code; a copy never spans an import block.

## [0.2.0] - 2026-12-02

### Added

- `install` command: writes the rules block into `AGENTS.md` / `CLAUDE.md` and links the skill folder
  for Claude, Codex or Antigravity (`--link`, `--user`).
- `index` command: incremental, git-aware symbol index in `.lean-code/`.
- `find` command: looks up existing functions, classes and helpers by name and tokens.
- `check` command: reports SIMILAR symbols, DUP and PATTERN copied code, and CCN complexity over the limit.

### Fixed

- `install`: junction created with normalized paths on Windows; `--user` leaves project rules untouched.
