# Design

What lean-code tries to do, why its parts look the way they do, and which ideas were dropped. The numbers are explained in
[the measurement with an agent](../bench/results/ab.md) and [the one without](../bench/results/offline.md).

## The problem

Coding agents write more than a task needs, and they write things a second time that the project already has. Tests do not
show it: in [RepoReuse](https://arxiv.org/abs/2609.35357) agents left duplicated logic in 50.8% of the task chains by the
fifth turn, "all while pass rates barely move". A second study found
[more redundancy in the pull requests of agents](https://arxiv.org/abs/2601.21276) than in those of people, and reviewers who
did not mind.

The second gap is the end of a session. In our own runs 28 of 105 sessions stopped without a test run after the last edit.

## The parts

| Part | When | Cost |
|---|---|---|
| **Rules**, five short items | at the start of a session | about 230 tokens |
| **Guard**, a hook | when the agent wants to finish | 0 tokens if the change is clean |

The rules prevent, the guard proves. A rule can be forgotten, so everything a program can check belongs in the guard. Only
what a program cannot judge, such as a good name, stays a rule.

## Principles

1. **Every part has to earn its place.** A part without a measured use is removed, also if it was a lot of work.
2. **Silence is the normal case.** The guard speaks only if there is something to do, says it once, and sends the agent back
   three times per turn at most.
3. **A false alarm costs more than a missed one.** It costs a turn and trust. The guard uses no report that had more than 20%
   false alarms on projects it was not tuned on.
4. **The output has a limit** that does not depend on the size of the project, and only changed files are read again.
5. **Less code, not less work.** Tests, error messages and safe handling of data are not what the rules want to save.
6. **Any language, nothing to install.** Python's standard library, regular expressions for about 20 languages, and ctags if
   it is there.

## Decisions about the guard

- **The guard runs the tests itself** instead of telling the agent to. One line in `CLAUDE.md` that says "run all tests" was as
  reliable and cost the same, but `npm test` can wait for changes forever, and then the agent waits too, in our runs for ten
  minutes. The guard sets `CI=1` and has a limit. An agent can also forget the run, or start only a part of the tests.
- **Tests first**, then copies and unused functions, so that a problem with the index cannot hide a test result.
- **What changed since its last check** in this session is checked, also if the agent has committed it. Pulled work is not.
  Each session has a small file of its own in `.git/lean-code/`, so nothing shows up in the project.
- **A hook runs without asking.** So the test command comes only from `.git/config`, which a cloned repository cannot bring
  along. The agent proposes the command once per project, and the permission prompt of the tool is the approval. What is
  approved is the command, not the code that it starts.
- **Python runs isolated** (`-I`), so a file such as `json.py` in the project is not loaded in place of Python's own module.
- **You wait for the guard.** Claude Code could run it in the background and wake the agent up. But then your line is not
  shown, your next request changes the files while the tests run, and a session without a user ends before the result is there.
- **Tests that take more than 120 seconds** are stopped, and after the second time in a row they stay off until the command
  changes. The first run may have to build everything: a `cargo test` that was stopped goes on from there the next time.
- **"Passed" needs a test that ran.** Some test runners succeed without one, for example after a typing error in a filter.
  If the output says so, your line says `no tests ran`.
- **Related tests only on request.** They are faster, but they can miss a test, so the whole suite stays the first choice.
  The agent proposes them once, when the whole suite had to be stopped.
- **The user sees one line** about every checked change. It does not go to the model.

## What was dropped

| Idea | Why |
|---|---|
| Report functions with a similar name | 74% false alarms on projects it had not seen |
| Limit for complex functions | no useful report in 15 tasks |
| Find slow work inside loops | 73% false alarms: the text does not say how large the data is |
| A rule about loops | both tasks that need it were solved well without it |
| Reference files that the agent can open | read once in 15 tasks |
| `find`, a search in the names of the project | agents called it in about a third of the sessions, and reused as much and wrote as little without it |
| `check` as a fixed step | extra calls without a use in most tasks |
| Rules that name the test command, so that the agent runs all tests before the guard does | as reliable as the guard alone, but new features cost 18% more |
| No test run of the guard if the agent has just run all tests | possible in 7 of 69 sessions; the agent mostly sends the output through `tail`, so the result is lost |
| Hint by name while the agent writes | named the right helper in 2 of 22 missed cases |
| Search with the words of the request, before the agent starts | the right helper for 2 to 7 of 60 needs |
| Forgotten twin of a changed function | 24 reports, 4 of them right |
| New functions that nobody uses | reports functions that the user had asked for |
| Type check next to the tests | 0 type errors in 37 finished TypeScript sessions |
| A mode that shortens finished projects | in six public projects copies were 2 to 8% and unused functions at most 5% of the lines; more than that means rewriting code that works |

Architecture and larger design questions are left out on purpose. They need other rules and another way to measure them.
