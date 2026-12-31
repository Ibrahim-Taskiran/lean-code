# lean-code

[![tests](https://github.com/Ibrahim-Taskiran/lean-code/actions/workflows/test.yml/badge.svg)](https://github.com/Ibrahim-Taskiran/lean-code/actions/workflows/test.yml)

AI writes short code that fits your project. When it is done, a guard runs your tests and reports copies and unused code.

![Example. You: an empty table says "No Entries Found", make that "Nothing here yet". The agent changes it and says that it has not run the tests. lean-code answers that a test in another file fails. The agent corrects it. lean-code: 3 files, tests passed, no copies, no unused functions.](docs/demo.svg)

<sub>A real session with Claude Haiku 5.5 in [bulletproof-react](https://github.com/alan2207/bulletproof-react), shortened.</sub>

A free plugin for **Claude Code**, **Codex** and **Antigravity**. It works with any programming language, and nothing leaves
your computer.

## What it does

**Before the agent writes**, five short rules ask it to search the project first, write the smallest change, name things in
the project's words, keep the messages that a user needs, and add one small test.

**When the agent wants to finish**, the guard checks what has changed:

- **Tests**: it runs your test command. If a test fails, only the lines of the failure go to the agent.
- **Copies**: a new function does exactly what an existing one does, or a block is copied from another file.
- **Unused**: the change removed the last use of a function, but the function is still there.

The agent hears about each problem once and corrects it while it still knows what it did. If the change is clean, it hears
nothing, so that costs 0 tokens. You get one line in any case.

## Does it help?

| | no skill | lean-code | ponytail 5.3.3 |
|---|---|---|---|
| Existing projects: added code lines per task | 58.7 | **36.6** (-39%) | 43.2 (-32%) |
| Existing projects: tasks solved | 17 of 18 | 17 of 18 | 18 of 18 |
| Existing projects: cost per task | $0.0136 | $0.0123 | $0.0109 |
| New projects: code lines, four runs | 762 | **558** | 607 |
| New projects: checks passed | 52 of 52 | 52 of 52 | 52 of 52 |

So it gives **shorter code at about the same cost**. What the numbers do not show:

- **Short had a price in the new projects.** There was no message for an empty list and no test, one program crashed on a
  damaged data file, and one could lose data if it stopped while saving. The code without a skill only lacked the tests.
  Two of the five rules were changed because of that, so **the rules are newer than the numbers**.
- **No token saving is proven**, and the differences to ponytail are not certain. It was one run per task, 18 tasks with
  Claude Haiku 5.5 and two small new projects with Haiku 5.5 and Sonnet 5.6.
- **`find`** ran in only 7 of the 18 tasks, and reuse was not better in those.
- **The guard** in its present form has not been measured with an agent. What is known: 28 of 105 sessions ended without a
  test run after the last edit. Of 66 results 3 failed the project's own tests, two with an older lean-code and one with
  ponytail. Of 30 functions that it called unused in the history of eight public repositories, 28 were never used again; it
  was tuned on these repositories.

All numbers, misses and raw data: [with an agent](bench/results/ab.md), [without](bench/results/offline.md).

## Install

You need Python 3.9 or newer (`python --version` in a terminal shows it, `python3 --version` on macOS and Linux) and a
project with git. If your project has no git yet, run `git init` in its folder.

**Claude Code**

1. Open Claude Code and type these two lines where you usually write your request, one after the other:

   ```text
   /plugin marketplace add Ibrahim-Taskiran/lean-code
   /plugin install lean-code@lean-code
   ```

2. Close Claude Code and open it again in your project.
3. Ask for a small change to the code. When the agent is done, you see a line that starts with `lean-code: 1 file`.

To remove it: `/plugin uninstall lean-code@lean-code`.

**Codex**

1. Run these two lines in a terminal:

   ```sh
   codex plugin marketplace add Ibrahim-Taskiran/lean-code
   codex plugin add lean-code@lean-code
   ```

2. Open Codex, type `/hooks` and trust the two hooks, also after an update. Without that Codex does not run them.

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

## Compared with ponytail

[ponytail](https://github.com/DietrichGebert/ponytail) gives the agent advice before it writes, and its review runs when
somebody asks for it. lean-code gives advice as well, but its check starts by itself, while the agent is still there to
correct its work.

## Limits

- You wait for your tests after every change to the code. Tests that take more than 120 seconds are stopped and stay off until
  you set another command, for example one that runs only the fast tests. Tests that need a running editor or device, such as
  Unity tests, are not suited.
- The guard starts when code has changed. A change to JSON, YAML or CSS files alone does not start the tests.
- If more than 60 files changed, the guard only runs the tests, also in repositories with more than 5000 files. There,
  `lean.py index` once turns on the rest.
- `UNUSED` compares names. A function that only a framework calls can be reported although it is needed.
- Two agents that work in the same folder at the same time hear about each other's changes.

## More

- [Details](docs/details.md): the commands, how it works, what it stores, differences between the agents.
- [Design](docs/design.md): why the parts look the way they do, and which ideas were dropped.
- [Changelog](CHANGELOG.md). Tests: `python -m unittest discover -s tests`.

MIT License.
