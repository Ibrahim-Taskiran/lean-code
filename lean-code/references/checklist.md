# Manual checklist (when lean.py cannot run)

Before writing:
1. Search the project for existing helpers: grep 3-5 synonyms of the need in function/class names (`def|function|func|fn|class` + word).
2. Open only the matching files at the matching lines.

After writing, for each new or changed function:
1. Same job already exists elsewhere? Use it, delete yours.
2. A 6+ line block copied from another place? Extract only if it means the same thing and repeats 3+ times.
3. Validation, null checks or try/catch on internal calls? Remove; keep them at boundaries only.
4. Comments that restate the code? Remove.
5. Unused imports, params, variables, options? Remove.
6. Branches > 10, length > 60 lines, params > 5? Split only if it reads better.
7. Nested loop or search inside a loop on unbounded data? See `complexity-patterns.md`.

Fix only what this list finds. Do not rewrite whole files.
