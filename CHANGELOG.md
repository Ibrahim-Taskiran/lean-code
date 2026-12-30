# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Claude Code plugin and marketplace manifests; CI on Linux, Windows and macOS.
- Accented identifiers are folded (`günlükRapor` matches "gunluk rapor").

### Fixed

- Security: files in the scanned project could run or steer the tools (`lizard.py`, `.ctags.d/`, and on Windows
  a planted `git.exe` / `ctags.exe`).
- `--root` pointing at a subdirectory of a git repository silently missed changes.
- `check` prints a note for paths it cannot check instead of looking clean; paths may be relative to the root.
- An installed copy of the skill is no longer indexed or checked as project code.
- `install --copy` refreshes an earlier copy.

## [0.2.0] - 2026-12-02

### Added

- `install` command: writes the rules block into `AGENTS.md` / `CLAUDE.md` and links the skill folder
  for Claude, Codex or Antigravity (`--link`, `--user`).
- `index` command: incremental, git-aware symbol index in `.lean-code/`.
- `find` command: looks up existing functions, classes and helpers by name and tokens.
- `check` command: reports SIMILAR symbols, DUP and PATTERN copied code, and CCN complexity over the limit.

### Fixed

- `install`: junction created with normalized paths on Windows; `--user` leaves project rules untouched.
