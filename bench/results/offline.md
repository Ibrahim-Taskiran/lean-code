# Offline measurement (no agent sessions)

Script: `bench/offline.py`. Data: `find_cases.json` (120 needs with blind queries), `check_labels.json` (261 labelled
reports). Windows 11, Python 3.13, Universal Ctags 6.1.0. `dev` repositories were used for tuning, `test` repositories
were not seen before the measurement. `fresh` repositories were cloned after the rules for `SAME` were final, `fresh 2`
after the last change to `SIMILAR`.

| Set | Repositories (commit) |
|---|---|
| dev | pallets/click (fb0a8e1), alan2207/bulletproof-react (9506629), dotnet-architecture/eShopOnWeb (4da8212) |
| test | encode/httpx (e347fb5), umami-software/umami (71b7be5), dotnet/eShop (f75cb1d) |
| fresh | mealie-recipes/mealie (efc9de6), karakeep-app/karakeep (641b3e5), Kareadita/Kavita (7acdd6b) |
| fresh 2 | documenso/documenso (1af8027), searxng/searxng (66aa12c), paperless-ngx/paperless-ngx (ec954f8) |

## `find`: is the needed helper in the first 8 hits? Target: 80%

One model described the need, a second one that never saw the code wrote the query.

| Set | Right symbol | Right file |
|---|---|---|
| dev | 47/60 (78%) | 50/60 (83%) |
| test | **36/60 (60%)** | 47/60 (78%) |

**Target missed.** v0.2 found 38/60 on the test set, so the later fixes did not help here. The search matches words, not
meaning. Tried without a real gain: stemming, rarity weights, name coverage, a limit per file. Indexing function bodies
found 7 more of 120 and would enlarge the index; not added. Regex and ctags extraction score the same (36/60).

## `check`: share of false alarms. Target: at most 20%

History replay: 40 (dev) or 60 (test) recent commits per repository, each report judged by opening both places.

| Report | v0.2, dev | 58290c8, test | Decision |
|---|---|---|---|
| `SIMILAR` | 21/40 (52%) | **35/42 (83%)** | removed, see below |
| `DUP` | 5/36 (14%) | 5/60 (8%) | kept, exact copies from 50 tokens |
| `PATTERN` | 0/28 | 4/14 (29%) | kept, rare |

- In the test set, 25 of 25 `SIMILAR` reports for related but different names were false; for identical names 10 of 17.
  A last version looked only at identical names of top-level functions in the same language. On the `fresh 2` set
  **14 of 19 reports (74%) were false**: the same step for another type, seed scripts, framework entry points. `SIMILAR`
  is removed. Real copies are still found by `SAME` and `DUP`.
- 16 of the 18 true `DUP` reports in httpx are deliberate sync/async mirrors. Counting them as false gives 21/60 (35%).

### `SAME`: a function that repeats an existing one under any name

Every function of the repository was treated as new.

| Set | Reports | False alarms |
|---|---|---|
| fresh: mealie | 17 | 5 |
| fresh: karakeep | 24 | 2 |
| fresh: Kavita | 0 | 0 |
| **fresh, total** | **41** | **7 (17%)** |

- Target met. The false alarms are small handlers over local state and migration files (now skipped).
- Two methods with the same name are not reported. Kavita, almost only classes, has 9 such pairs, so copies between
  classes are found by `DUP` only, from 50 tokens.

### Tried and left out: slow work inside loops

A prototype looked for list searches, sorting, database and network calls inside loops. In umami, eShop and
bulletproof-react 22 of 30 reports were false (73%): short or fixed lists, retry loops, batches that were already
batched. Without knowing how large the data is, the text of the code is not enough. The rule for the agent showed no
effect in the A/B runs and was removed later.

### Data tables

Lists of literals (countries, translations, test data) look like copied code. A block now needs at least 20% names, not
literals or punctuation. All 86 true `DUP` labels are still reported.

## The guard

### `UNUSED`: a function that lost its last use

Every commit of a public repository was replayed; the later history is the judge. Right = the function was deleted later or
is still unused at the end. The rules were written with these repositories in view, so this is a `dev` result.

| Repositories | Commits with code | written with AI |
|---|---|---|
| peteromallet/desloppify (3a7735d), karakeep-app/karakeep (641b3e5), gastownhall/beads (5cd5671), kenn-io/msgvault (05a119e), kenn-io/roborev (8774094), DietrichGebert/ponytail (c018488), anthropics/claude-code-action (b470360), anthropics/claude-agent-sdk-python (6194733) | 1954 | 724 |

| Report | Number | Right |
|---|---|---|
| nobody uses it | 14 | 13 |
| only tests use it | 16 | 15 |
| **total** | **30** | **28 (93%)** |

- 18 of the 724 AI commits (2.5%) would have got a report. Commits with more than 60 files were left out (47).
- The shipped code was then run on real checkouts of 168 of these commits: it reported all 30 and nothing else.

### How often it speaks about copies

In 38 of 620 AI commits of the same repositories (6.1%), in 5 of them with `SAME`.

### Tests at the end of a session

From the logs and results of the [A/B rounds](ab.md):

- 28 of 105 sessions ended without a test run after the last edit. In 13 of the 28 the permission settings had refused a
  test command.
- 66 finished results were checked again with the project's own tests: 3 were broken. One did not compile, one failed the
  test it had added (both with an older lean-code), one made an existing test too slow (ponytail).

### Speed

karakeep, 2761 files, 1332 of them code, one run each. The time of the project's tests comes on top.

| Changed files | none | 1 | 10 | 30 | first time (index) |
|---|---|---|---|---|---|
| Seconds | 0.2 | 0.5 | 2.0 | 4.9 | 9.8 |

### End to end

Claude Code 2.1.358 and Codex 0.174.0 on Windows with the plugin and a fake model on the same computer. The agent got the
rules, a failing test and a copy; after the correction the guard was quiet. The line for the user was in no request to the
model. Codex runs hooks in PowerShell there, so the command for Windows has to work in PowerShell and in cmd.

### Tried and left out

| Idea | Result |
|---|---|
| A hint by name while the agent writes | named the right helper in 2 of 22 missed cases |
| A twin of the changed function that did not get the change | 24 reports, 4 of the twins got it later |
| Files that usually change together | 5.2% of the commits, mostly in one repository |
| New functions that nobody uses | reports functions the user had asked for |
| Saving tokens because the agent need not run tests | 3-5% at best |

## Speed (v0.2, median of 5, new process)

| Repository | Symbols | First index | `find`, no change | `check`, 1 file |
|---|---|---|---|---|
| click | 2 119 | 1.4 s | 0.21 s | 0.55 s |
| django | 44 654 | 28.0 s | 0.23 s | 0.64 s |

## Limits

One rater per label, no second opinion. The writer of the needs knew the helper names. All repositories are public and
may be known to the models. Missed duplicates were not measured.
