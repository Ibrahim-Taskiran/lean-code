# Offline measurement (no agent sessions)

Script: `bench/offline.py`. Data: `find_cases.json` (120 needs with blind queries), `check_labels.json` (220 labelled
reports). Windows 11, Python 3.13, Universal Ctags 6.1.0. `dev` repositories were used for tuning, `test` repositories
were not seen before the measurement.

| Set | Repositories (commit) |
|---|---|
| dev | pallets/click (fb0a8e1), alan2207/bulletproof-react (9506629), dotnet-architecture/eShopOnWeb (4da8212) |
| test | encode/httpx (e347fb5), umami-software/umami (71b7be5), dotnet/eShop (f75cb1d) |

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
| `SIMILAR` | 21/40 (52%) | **35/42 (83%)** | identical names only, no methods |
| `DUP` | 5/36 (14%) | 5/60 (8%) | kept, exact copies from 50 tokens |
| `PATTERN` | 0/28 | 4/14 (29%) | kept, rare |

- In the test set, 25 of 25 `SIMILAR` reports for related but different names were false; for identical names 10 of 17.
  Of those 10, 8 (methods, call sites, one-word names) are no longer reported. The rule after this change has not been
  measured on new repositories.
- 16 of the 18 true `DUP` reports in httpx are deliberate sync/async mirrors. Counting them as false gives 21/60 (35%).

## Speed (v0.2, median of 5, new process)

| Repository | Symbols | First index | `find`, no change | `check`, 1 file |
|---|---|---|---|---|
| click | 2 119 | 1.4 s | 0.21 s | 0.55 s |
| django | 44 654 | 28.0 s | 0.23 s | 0.64 s |

## Limits

One rater per label, no second opinion. The writer of the needs knew the helper names. All repositories are public and
may be known to the models. Missed duplicates were not measured.
