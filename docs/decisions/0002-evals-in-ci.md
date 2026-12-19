# 0002: Evals in CI: hard checks on the agent's actions, then an LLM judge

- **Status:** accepted; the judge model is still open
- **Date:** 2026-12-19

## Context

Unit tests check code. They cannot tell whether a new prompt, tool or setting makes the agent pick the wrong table, skip a step or write a weaker answer, and the agent's answers vary from run to run. The owner asked for evals (tests of the agent's behavior) to run in CI/CD after every change, measured two ways: hard checks on what the agent did, and a soft check of its final answer by an LLM judge (a second AI model that scores answers against a rubric, a written list of scoring rules).

## Decision

1. An eval set of about 25 cases lives in the repo. Each case has a question, the tools the agent must and must not call, the tables it must use, rules for its SQL, a priority (critical or normal), and reference facts: key numbers worked out by reference SQL that we write and run on the same data.
2. Hard checks, written as code, read each run's tool calls and results: tools and their order, tables (by parsing the SQL), the SQL rules, the answer's key numbers against the reference facts, and the turn, query, cost and time limits.
3. A soft check: the judge scores each final answer from 1 to 5 for correct, grounded, complete and clear, with a reason per score. It thinks before scoring and returns structured scores. Recommended judge: Claude Sonnet 5.5, a different model from the Claude Haiku 5.5 agent.
4. Evals run in GitHub Actions on every pull request that changes the agent (prompt, tools, settings, data dictionary, demo data or SDK version), once a week on a schedule, and on demand. A failing eval fails the pull request's checks.
5. Pass rule to start: all hard checks pass in at least 23 of 25 cases (a failing case is re-run once), no critical case fails, and the average judge score is at least 4.
6. Eval runs use their own Claude API key, in their own Claude Console workspace with its own spend limit, stored as a GitHub secret.

## Why

- Hard checks are free, exact and the same on every run, so they carry the facts: tools, tables, SQL and numbers.
- A judge sees what code cannot: a wrong conclusion drawn from the right numbers, a missing part of the answer, an unclear write-up.
- Anthropic's eval guide notes that it is generally best practice to grade with a different model from the one that produced the output, and advises a grader with thinking on, so it reasons before it scores.
- Running on every agent change catches a regression before it merges; the weekly run catches drift when nothing in the repo changed.

## Options not chosen

| Option | Why not |
|---|---|
| Unit tests only | They cannot see the agent's behavior or the quality of its answers |
| Hard checks only | They miss answer quality |
| Judge only | It costs more per check, varies from run to run and can be swayed by a confident answer; exact facts are better checked by code |
| Nightly or weekly runs only | A regression could merge before anyone saw it |
| Claude Haiku 5.5 as the judge | 20 times cheaper per token, but the agent's own model would grade answers like its own. Kept as the fallback if cost matters more |

## Consequences

- Each eval run costs about $0.40-0.70 of Claude credit with the recommended judge (estimate: about 30 agent answers plus 25 judge calls), about $4-7 a month during the build.
- The judge must be checked before it can block anything: the owner grades about 10 answers by hand, and the rubric is adjusted until the judge agrees.
- The eval job needs read-only access to the demo data in BigQuery (keyless, through Workload Identity Federation) and throwaway test copies of Postgres and Firestore inside the run.
- GitHub does not pass secrets to workflows started by pull requests from forked repositories, so a stranger's pull request cannot spend the eval key.
- GitHub pauses scheduled runs in a public repo after 60 days without activity; they can be turned back on.

## Sources

- Anthropic, building evals and model graders: https://platform.claude.com/docs/en/test-and-evaluate/develop-tests
- Claude Console workspaces and their spend limits: https://platform.claude.com/docs/en/manage-claude/workspaces, https://platform.claude.com/docs/en/api/rate-limits
- GitHub Actions secrets and forks: https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions
- GitHub Actions schedules: https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows
