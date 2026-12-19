# 0002: Evals in CI: hard checks decide, an LLM judge observes

- **Status:** accepted
- **Date:** 2026-12-19

## Context

Unit tests check code. They cannot tell whether a new prompt, tool or setting makes the agent pick the wrong table, skip a step or call a tool it should not, and the agent's answers vary from run to run. The owner asked for evals (tests of the agent's behavior) to run in CI/CD after every change to the agent, in two parts: hard checks on what the agent did, and a soft check of its final answer by an LLM judge (a second AI model that scores answers against a rubric, a written list of scoring rules). The owner's rule: if the hard checks fail, the pull request fails; the judge is for logging and observability only.

## Decision

1. An eval set of about 25 cases lives in the repo. Each case has a question, the tools the agent must and must not call, the tables it must use, rules for its SQL, whether it is critical, and reference facts: key numbers worked out by reference SQL that we write and run on the same data.
2. Hard checks, written as code, read each run's tool calls and decide pass or fail:
   - **tools used:** the right tools in a sensible order, and no forbidden tool;
   - **actions taken:** it asks when a case is unclear, refuses unsafe requests without running SQL, writes read-only SQL that follows the case's rules, draws a chart when asked, and stays within the model-step and query limits;
   - **tables used:** found by parsing each query's SQL.
3. Soft checks are logged and never pass or fail: the judge's scores from 1 to 5 for correct, grounded, complete and clear, each with a one-line reason; a code check of the answer's key numbers against the reference facts; and cost and time per case.
4. The judge is Claude Haiku 5.5, with thinking on, returning its scores as structured data.
5. Evals run in GitHub Actions on every pull request that changes the agent (prompt, tools, settings, data dictionary, demo data or SDK version), once a week on a schedule, and on demand.
6. Pass rule to start: the hard checks pass in at least 23 of 25 cases (a failing case is re-run once, because model answers vary), and no critical case fails. Otherwise the pull request's checks fail.
7. Eval runs use their own Claude API key, in their own Claude Console workspace with a $3 spend limit, stored as a GitHub repository secret.

## Why

- Hard checks are free, exact and the same on every run, so it is fair to fail a change on them. For a data agent, the actions are what matter most: the right tools, the right tables and safe SQL.
- A judge sees what code cannot: a wrong conclusion drawn from the right numbers, a missing part of the answer, an unclear write-up. But it is a model too, so its scores vary and can be swayed by a confident answer. It informs, and a person decides.
- Claude Haiku 5.5 as the judge: a run costs about a third of what it would with Claude Sonnet 5.5 (about $0.15-0.25 against about $0.40-0.70), and the owner's rule was to use Haiku unless the price gap is small.
- Anthropic's eval guide says it is generally best practice to grade with a different model from the one that produced the output. We accept the same model because the judge never blocks a change, and one steady judge keeps its scores comparable from run to run.
- Running on every agent change catches a regression before it merges; the weekly run catches drift when nothing in the repo changed.

## Options not chosen

| Option | Why not |
|---|---|
| Unit tests only | They cannot see the agent's behavior |
| No judge | Nothing would watch the quality of the written answers |
| Judge scores that can fail a pull request | Its scores vary from run to run, so a good change could fail on noise |
| Claude Sonnet 5.5 as the judge | About 3 times the cost of a run, for scores that only inform. A one-line switch if Haiku's scores look unreliable |
| Claude Haiku 4.5 as the judge | An older model at 10 times Haiku 5.5's price per token |
| A model from another company as the judge | A second account, key and bill for a check that only logs |
| Nightly or weekly runs only | A regression could merge before anyone saw it |

## Consequences

- Each eval run costs about $0.15-0.25 of Claude credit (estimate: about 30 agent answers plus 25 judge calls), about $1.50-2.50 a month during the build at about 10 runs a month.
- A drop in the judge's scores does not stop a change: the scores sit next to the hard checks on the run's summary page, and the owner decides what to do.
- The eval job needs read-only access to the demo data in BigQuery (keyless, through Workload Identity Federation) and throwaway test copies of Postgres and Firestore inside the run.
- GitHub does not pass secrets to workflows started by pull requests from forked repositories, so a stranger's pull request cannot spend the eval key.
- GitHub pauses scheduled runs in a public repo after 60 days without activity; they can be turned back on.

## Sources

- Anthropic, building evals and model graders: https://platform.claude.com/docs/en/test-and-evaluate/develop-tests
- Claude pricing: https://platform.claude.com/docs/en/about-claude/pricing
- Claude Console workspaces and their spend limits: https://platform.claude.com/docs/en/manage-claude/workspaces, https://platform.claude.com/docs/en/api/rate-limits
- GitHub Actions secrets and forks: https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions
- GitHub Actions schedules: https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows
