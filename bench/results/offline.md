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
batched. Without knowing how large the data is, the text of the code is not enough. The rule for the agent stays.

### Data tables

Lists of literals (countries, translations, test data) look like copied code. A block now needs at least 20% names, not
literals or punctuation. All 86 true `DUP` labels are still reported.

## Speed (v0.2, median of 5, new process)

| Repository | Symbols | First index | `find`, no change | `check`, 1 file |
|---|---|---|---|---|
| click | 2 119 | 1.4 s | 0.21 s | 0.55 s |
| django | 44 654 | 28.0 s | 0.23 s | 0.64 s |

## Limits

One rater per label, no second opinion. The writer of the needs knew the helper names. All repositories are public and
may be known to the models. Missed duplicates were not measured.
