# lean-code

[![tests](https://github.com/Ibrahim-Taskiran/lean-code/actions/workflows/test.yml/badge.svg)](https://github.com/Ibrahim-Taskiran/lean-code/actions/workflows/test.yml)

**Your coding agent says "done", but a test in another file is broken.** With lean-code the agent hears about it before you do,
and corrects it.

AI writes short code that fits your project. When it is done, a guard runs your tests and reports copies and unused code.

![Example. You: an empty table says "No Entries Found", make that "Nothing here yet". The agent changes it and says that it has not run the tests. lean-code answers that a test in another file fails. The agent corrects it. lean-code: 3 files, tests passed, no copies, no unused functions.](docs/demo.svg)

<sub>A real session with Claude Haiku 5.5 in [bulletproof-react](https://github.com/alan2207/bulletproof-react), shortened.</sub>

A free plugin for **Claude Code**, **Codex** and **Antigravity**. It works with any programming language and sends
nothing over the network. It is made for projects whose tests finish within two minutes; if yours take longer, it can run only
the tests of the changed files with vitest and jest. Without tests you still get the rules and the check for copies and unused
code.

```sh
claude plugin install lean-code --marketplace Ibrahim-Taskiran/lean-code
```

It needs Python 3.9. Codex, Antigravity, the desktop app and how to remove it: [Install](#install).

## What it does

**Before the agent writes**, five short rules ask it to search the project first, write the smallest change, name things in
the project's words, keep the messages that a user needs, and add one small test. Its subagents get the same rules.

**When the agent wants to finish**, the guard checks what has changed:

- **Tests**: it runs your test command. If a test fails, only the lines of the failure go to the agent.
- **Copies**: a new function does exactly what an existing one does, or a block is copied from another file.
- **Unused**: the change removed the last use of a function, but the function is still there.

The agent hears about each problem once and corrects it while it still knows what it did. If the change is clean, it hears
nothing, so that costs 0 tokens. You get one line in any case.

## Does it help?

Measured in more than 450 real Claude Code sessions in public projects, with Claude Haiku 5.5, Sonnet 5.6 and Opus 5.6:

| | no skill | one line in `CLAUDE.md`* | [ponytail](https://github.com/DietrichGebert/ponytail) | lean-code |
|---|---|---|---|---|
| **A change breaks a test in another file**: all tests pass at the end | 12 of 24 | **24 of 24** | 12 of 24 | **24 of 24** |
| the same with a stronger model, Sonnet 5.6 | 26 of 32 | **32 of 32** | 6 of 8 | **32 of 32** |
| the same with the strongest one, Opus 5.6 | 21 of 24 | **24 of 24** | | **24 of 24** |
| **A change removes the last use of a function**: the function is gone at the end | 0 of 8 | 0 of 8 | 0 of 8 | **8 of 8** |
| **New feature**: added lines of code | 58 | 54 | 42 | **33** |
| the same with Sonnet 5.6, larger features | 77 | | **57** | **58** |
| the same with Opus 5.6, larger features | 91 | | **77** | **60** |
| **New project**: lines of code | 189 | | **161** | 170 |
| New project: says that a list is empty / survives a damaged file | **6** / **6** of 6 | | 1 / 4 of 6 | **6** / **6** of 6 |
| Cost per small change / new feature | $0.008 / $0.012 | $0.010 / $0.013 | $0.008 / $0.011 | $0.010 / $0.012 |

<sub>* "Before you finish, run all tests of this project and fix what your change broke", with the test command. ponytail is
version 5.3.3; its rules are the same in 5.4.0, the newest one in December 2026. All sessions solved their task, except one without a skill.</sub>

What you should know about these numbers:

- **The guard is rarely wrong.** In the 144 sessions with lean-code it reported something 37 times. 32 times the agent corrected
  it, three times a test had failed at random, and twice the agent kept a copy and said why.
- **The stronger the model, the less the guard has to do.** Without help Opus left a broken test in only one of the eight tasks,
  but there in three of three sessions. Each time it said that it had not run the tests.
- The changes in the first four rows were **chosen** because the guard can find something there. That is rarer in daily work:
  with the new features a test broke in 1 of 22 sessions.
- The rules were adjusted on the tasks with new features. So in your project, expect less than the 39% shorter code that Haiku
  wrote; with Sonnet it was 21%, with Opus 27%. Between lean-code and ponytail there is no proven difference with Sonnet or
  Opus: the 17 lines between them with Opus come from one task of nine.
- **Subagents** got the rules only in 1.1.0. In nine larger tasks that a subagent did with Haiku, the code was 37% shorter than
  with 1.0.0, one session per task and version.
- **It costs more when there is something to correct**, $0.002 to $0.005 per change with Haiku, about $0.01 with Sonnet and
  Opus, and you wait for your tests, 20 to 60 seconds here. No saving of tokens is proven.
- The author wrote the tasks, and looked at empty lists and damaged files only after the runs. Where nothing else is said, the
  model is Haiku and the version is 1.0.0. Opus, and 24 of the 32 small changes with Sonnet, ran with the version after 1.1.0,
  which has the same rules and the same checks.
- In Antigravity, Gemini 4 neon ran the tests by itself in all 20 sessions, so the guard found less to do: one broken test. With
  Codex it was only tested that everything works.

All numbers, misses and raw data: [with an agent](bench/results/ab.md), [without](bench/results/offline.md).

## Why not something simpler?

**One line in `CLAUDE.md`: "run all tests before you finish".** If broken tests are your only problem, take that line. It worked
as well as the guard and cost the same. This is what it does not do:

- **A result in any case.** With vitest or Create React App `npm test` can wait for changes and never end. In our React project
  Haiku waited ten minutes for it in 6 of 9 sessions, Sonnet and Opus five to ten minutes in 4 of 18. The guard starts the
  tests in a way that they end, and stops them after two minutes.
- **Shorter code.** With that line the agent writes as much as without it.
- **Copies and unused functions.** The tests pass with both.

**A Stop hook of your own that runs the tests.** That is the core of this plugin, and a good solution. lean-code adds what you
would miss after a few days: it starts only when code has changed, sends only the lines of the failure, reports the same failure
once, gives up after three rounds, and does not collide with a test run of the agent.

**[ponytail](https://github.com/DietrichGebert/ponytail).** It gives the agent advice before it writes, and its review runs when
somebody asks for it. The check of lean-code starts by itself, while the agent is still there to correct its work. If only the
length of the code counts for you, there is no clear winner: ponytail is shorter in new projects, lean-code in existing ones
with Haiku, and with Sonnet and Opus there is no clear difference. The rules of lean-code add about 230 tokens to a session,
those of ponytail about 2,100. ponytail also has things that lean-code does not have, such as commands for reviews, for an audit
of the whole project and for pull requests. Take one of the two: in an earlier trial with both the code was longer than with
lean-code alone. If something here is wrong or out of date, please open an
[issue](https://github.com/Ibrahim-Taskiran/lean-code/issues).

## Install

You need Python 3.9 or newer (`python --version` in a terminal shows it, `python3 --version` on macOS and Linux) and a
project with git. If your project has no git yet, run `git init` in its folder.

**Claude Code**

1. Run this line in a terminal:

   ```sh
   claude plugin install lean-code --marketplace Ibrahim-Taskiran/lean-code
   ```

   In the desktop app, or if your version does not know `--marketplace`, type these two lines where you usually write your
   request: `/plugin marketplace add Ibrahim-Taskiran/lean-code`, then `/plugin install lean-code@lean-code`.
2. Open Claude Code in your project, or close it and open it again.
3. Ask for a small change to the code. When the agent is done, you see a line that starts with `lean-code: 1 file`.

To remove it: `claude plugin uninstall lean-code@lean-code`.

**Codex**

1. Run these two lines in a terminal:

   ```sh
   codex plugin marketplace add Ibrahim-Taskiran/lean-code
   codex plugin add lean-code@lean-code
   ```

2. Open Codex, type `/hooks` and trust the three hooks, also after an update. Without that Codex does not run them.

To remove it: `codex plugin remove lean-code@lean-code`.

**Antigravity** (command line)

1. Run this line in a terminal, then start `agy` in your project:

   ```sh
   agy plugin install https://github.com/Ibrahim-Taskiran/lean-code
   ```

2. Set your test command yourself, see below. Antigravity does not let the agent do it and has no place for the line that you
   see in the other two.

To remove it: `agy plugin uninstall lean-code`.

**Any other agent** that reads `AGENTS.md`: [rules and commands without the plugin](docs/details.md#without-the-plugin).

## Three things to try

Ask your agent for one of these in your own project, with names that exist there:

- `Change the text "No entries found" to "Nothing here yet".` When the tests are on (see below) and one in another
  file expects the old text, the guard sends its failure to the agent.
- `Add a function that formats a date as day.month.year.` The rules ask the agent to use the one you have. If it writes an exact
  copy anyway, the guard names both.
- `Use format_date instead of show_date everywhere.` If `show_date` stays behind without any use, the guard reports it.

## Turn on the tests

When your project has tests and the guard does not know the command, the agent asks you once per project. You approve or
decline. You can also set the command yourself, in a terminal in your project. The second line turns it off again:

```sh
git config lean-code.test "npm test"
git config --unset lean-code.test
```

**What you approve is the command, not the code that it starts.** The guard runs it after each change without asking again,
also when the agent or a pulled branch has changed the test script. So turn it off before you work on code that you do not
trust. A cloned repository cannot bring a command of its own: only your `.git/config` counts. If you let the agent run every
git command without asking, you will not see the question.

## What runs on your computer

Two Python files in [`lean-code/scripts`](lean-code/scripts) without other packages. They start at the beginning of a session,
when a subagent starts and when the agent stops, and call git, ctags if you have it, and the test command that you have
approved. They keep an index in `.lean-code/` in your project and notes in `.git/lean-code/`; you can delete both at any time.
Nothing is sent anywhere, and there is no telemetry.

## Limits

- You wait for your tests after every change to the code. Tests that take more than 120 seconds are stopped. If that
  happens twice in a row, they stay off until you set another command. With vitest and jest the agent then proposes one that runs
  [only the tests of the changed files](docs/details.md#only-the-tests-of-the-changed-files). Tests that need a running editor
  or device, such as Unity tests, are not suited.
- Tests that fail at random can send the agent after an error that it did not make.
- The guard starts when code has changed. A change to JSON, YAML or CSS files alone does not start the tests.
- If more than 60 files changed, the guard only runs the tests, also in repositories with more than 5000 files. There,
  `lean.py index` once turns on the rest.
- `UNUSED` compares names. A function that only a framework calls can be reported although it is needed.
- Two agents that work in the same folder at the same time hear about each other's changes.

## Questions and problems

Open an [issue](https://github.com/Ibrahim-Taskiran/lean-code/issues). Write which agent you
use, and copy the line that starts with `lean-code:`.

## More

- [Details](docs/details.md): the commands, how it works, what it stores, differences between the agents.
- [Design](docs/design.md): why the parts look the way they do, and which ideas were dropped.
- [Changelog](CHANGELOG.md). Tests: `python -m unittest discover -s tests`.

MIT License.
