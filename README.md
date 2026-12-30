# lean-code

A language-agnostic agent skill for **Claude Code, Codex and Antigravity** (open `SKILL.md` format).
It makes AI-written code shorter, duplicate-free and algorithmically sane **without raising total token use**:

- `find`: before writing, ask the project "does this already exist?" in ~200 tokens instead of reading files.
- `check`: after writing, report only problems in the changed lines: similar existing symbols, copied code
  (winnowing fingerprints), and over-complex functions (`lizard`, optional).
- A short complexity gate and "write minimal" rules in `SKILL.md`.

Design document (Turkish): [docs/lean-code-tasarim-dokumani.md](docs/lean-code-tasarim-dokumani.md).

## Requirements

Python 3.10+ (stdlib only). Optional: [universal-ctags](https://github.com/universal-ctags/ctags) (better symbols),
`pip install lizard` (complexity check). Missing tools are skipped; a regex fallback covers ~20 languages.

## Install

Claude Code, as a plugin:

```text
/plugin marketplace add Ibrahim-Taskiran/lean-code
/plugin install lean-code@lean-code
```

Any tool, from a clone:

```sh
git clone https://github.com/Ibrahim-Taskiran/lean-code
cd your-project
python /path/to/lean-code/lean-code/scripts/lean.py install --link claude          # .claude/skills/lean-code
python /path/to/lean-code/lean-code/scripts/lean.py install --link claude --user   # ~/.claude/skills/lean-code
```

`install` writes a 3-line rules block (generated from `SKILL.md`) into `AGENTS.md` / `CLAUDE.md`, and with
`--link claude|codex|antigravity` places the skill folder as a symlink (Windows: junction). `--copy` copies it
instead; run the same command again to refresh the copy.
The index lives in `<project>/.lean-code/` and ignores itself in git.

Known limitation: on Windows, the Codex sandbox could not start a Python installed under the user profile, so
`find` and `check` did not run there and the agent fell back to a manual search. Antigravity ran both.

## Commands

```text
lean.py find "parse date time timestamp" "format money currency"   # one group per need, <= 8 hits each, 25 total
lean.py check [files]                                              # default: files changed in git
lean.py index                                                      # incremental; find/check call it anyway
```

Output examples:

```text
# parse date time timestamp
src/utils/date.py:42 parse_date(text: str, fmt: str = ISO) -> date
~ scripts/legacy/conv.js:9 toDate(s)            <- "~" = regex fallback, lower confidence

SIMILAR  formatDate (src/ui/table.ts:12) ≈ format_date (src/utils/date.py:30)
DUP      src/api/orders.ts:88-101 ≈ src/api/invoices.ts:40-53 (56 tokens, exact)
PATTERN  src/api/x.ts:10-30 ≈ 7 files (95 tokens, exact)
CCN      src/core/pricing.py:12 compute_total ccn=14 (limit 10)
```

No output from `check` means no problems.

## How it works (short)

- **Index**: SQLite (WAL). Git-aware change detection: `git diff <last HEAD> HEAD` + `git status`, so an
  update costs O(changed files); falls back to a stat/hash scan. Symbols from one batched ctags call,
  per-file regex fallback. Name, path and doc-comment tokens go into an inverted index.
- **find**: token + prefix (4+ chars) lookup, name matches weigh double, ties prefer short names and non-test code.
- **check / DUP**: robust winnowing (k=20, w=20) on two token streams: exact (identifiers kept, >= 50 tokens)
  and structural (identifiers renamed, >= 78 tokens). Each fingerprint hit is extended token by token, so
  lengths are exact. Imports, type-only blocks, generated files and tests are ignored. Fingerprints shared by
  5+ files are a pattern: short ones are ignored, long ones are reported once as `PATTERN`.
- **check / SIMILAR**: new symbols (defined on changed lines, absent from `HEAD`) whose name exists in another file.

## Tests

```sh
python -m unittest discover -s tests
```

## Status

v0.2: `install`, `index`, `find`, `check` (SIMILAR, DUP, PATTERN, CCN). Next: measurements (design doc, section 8),
then tree-sitter + `impact` (v0.3).

## License

MIT
