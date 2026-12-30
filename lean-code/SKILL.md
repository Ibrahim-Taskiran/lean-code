---
name: lean-code
description: Use when adding a new function, class, helper, or feature to a codebase in any language. Finds existing code to reuse first, checks complexity of loops/sorting/recursion, and flags duplicated or verbose code. Not for small bug fixes, renames, config, or text edits.
---

# Lean Code

`LEAN` = `python "<skill_dir>/scripts/lean.py"` (quote the path; on Windows use `py` if `python` is missing).
If it cannot run (no Python, sandbox), apply `references/checklist.md` instead of `find` and `check`.

## When to run what
| Change | `find` (before) | `check` (after) |
|---|---|---|
| < ~15 lines, no new function/class/helper | skip | skip |
| < ~15 lines, adds a new function/class/helper | skip | run |
| ≥ ~15 lines, no new function/class/helper | skip | run |
| ≥ ~15 lines, adds new functions/classes/helpers | run | run |

Rules in section 3 always apply.

## 1. Find before write
When the table says so, run ONE call before writing:
`LEAN find "<3-5 synonyms/stems>" ["<next need>" ...]`
- Use synonyms and stems, not one phrase: "parse date time timestamp convert".
- Put every need of the task into the same call; do not call find repeatedly.
- Reuse or extend a match instead of writing a new one.
- Open only the matched files at the matched lines; do not read whole directories.
- Lines starting with `~` come from the regex fallback: a hint, verify before relying on it.

## 2. Complexity gate
Applies ONLY if the code has: nested loops, search inside a loop (in/contains/indexOf/find/filter), sort/group/dedup/join, recursion, or I/O inside a loop.
Then, in your plan (not in code comments, not in the reply), state: `DS: ... | Time: O(...) | Space: O(...)`.
If worse than O(n log n) on unbounded input, read `references/complexity-patterns.md` and choose the better option.
A single map/filter, fixed-size data, or UI code does not trigger the gate.

## 3. Write minimal
- Validate only at boundaries (user input, I/O, external APIs); trust internal callers and types.
- Comments explain *why*, never restate *what*.
- Extract a function when a block of 3+ lines repeats; do not create single-use abstractions.
- No unused imports, params, variables, or speculative options.
- Prefer existing project utilities and the standard library over new code or new dependencies.
- Readability beats brevity: no clever one-liners that hide logic.

## 4. Check (no rewrite pass)
When the table says so, run once at the end, before committing:
`LEAN check [changed files]` (no files = git changes). It prints only violations; empty output means clean.
- SIMILAR: if the existing symbol does the same job, use it and delete yours.
- DUP / PATTERN are hints: extract only if both blocks mean the same thing and the 3+ rule holds; otherwise ignore.
- CCN: split the function only if it is new or you changed most of it.
- Fix only what it reports. Never rewrite whole files to "clean up".

## Output
Summarize the change in 1-3 sentences: what changed and why. Do not restate the diff line by line.

<!-- lean:rules-start  (lean.py install copies the lines below into AGENTS.md / CLAUDE.md) -->
- Adding a function/class/helper: follow the lean-code skill (`lean.py find` before, `lean.py check` after).
- Nested loops, search-in-loop, sort/group/dedup, recursion, I/O in loops: plan data structure and Big-O first.
- Validate only at boundaries; no comments restating code; no unused code; fix only what check reports.
<!-- lean:rules-end -->
