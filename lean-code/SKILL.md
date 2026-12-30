---
name: lean-code
description: Use when adding a function, class, component or feature to a codebase in any language. Keeps new code short and reuses what the project already has, without skipping tests. Not for renames, config, or text edits.
---

# Lean Code

<!-- lean:rules-start  (lean.py install copies the lines below into AGENTS.md / CLAUDE.md) -->
- Before writing a helper, component or class, search the project for one that already does the job, and reuse it.
- Write the smallest change that fully works: no unused options or params, no single-use abstractions, no checks on internal callers, comments only for a non-obvious why.
- Name a function verb + object in the project's own words (`parse_date`, not `process`), and give the same job the same name.
- On data without a size limit, do not search or do I/O inside a loop: build a set or map first, or batch the call.
- Short means less code, not less work: add the tests this project expects, and build or run them before you finish.
<!-- lean:rules-end -->

## Duplicate check (optional)
`python "<skill_dir>/scripts/lean.py" check` (Windows: `py` if `python` is missing) looks at the uncommitted changes and prints only problems:
- `SAME`: a new function does exactly what an existing one does. Use the existing one and delete yours.
- `SIMILAR`: a new symbol has the same name as an existing one. If both do the same job, use the existing one and delete yours.
- `DUP` / `PATTERN`: a copied block. Extract it only if both copies mean the same thing and it repeats 3+ times.
