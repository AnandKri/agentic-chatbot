# Agentic chatbot

An AI data analyst you can chat with. Ask a business question about a fictional AdTech (advertising technology) company that runs online ad campaigns, and the agent makes a plan, writes and runs SQL on a sample data warehouse, and answers with numbers, a table and a chart, showing each step live as it works. Other AI apps can use the same agent through MCP (Model Context Protocol, the standard way AI apps call outside tools).

**Status:** planning. Nothing is built or deployed yet.

## Docs

- [Release 1 plan](docs/PLAN.md): what we are building and every main decision.
- [Architecture diagrams](docs/architecture.html): the system, its building blocks and one question step by step. Download the file and open it in a browser.
- [Requirements and costs](docs/requirements.html): every account, setting and payment needed to go live, and who does each step. Also an HTML file to open in a browser.
- [Decision records](docs/decisions/): one page per big decision.

## Planned stack (Release 1)

| Part | Technology |
|---|---|
| Chat app | React, TypeScript and assistant-ui, served as a static site |
| Backend | Python and FastAPI on Google Cloud Run |
| Agent | Claude Haiku 5.5 through the Claude Agent SDK, with 2 of the SDK's built-in tools and 2 tools of our own |
| Chat memory | Agent SDK sessions, saved in Postgres on Neon |
| App records | Firestore |
| Demo data | BigQuery: 23 connected tables of synthetic AdTech data |
| Live steps | AG-UI events over server-sent events |
| Other AI apps | An MCP server on the same backend |
| Quality checks | Unit tests on every change, and evals on every change to the agent: about 25 test questions. Code checks the tools, actions and tables the agent used and decides pass or fail; an LLM judge scores the answers for the record |
| Telemetry | Structured logs in Google Cloud Logging |

## Working on this repo

Turn on the git hooks once after cloning:

    git config core.hooksPath .githooks

The hooks and CI run `scripts/check_banned_terms.py`. It fails on em dashes, en dashes and any word from a private list kept outside the repository; CI reads the list from a repository secret. Every change arrives as a pull request that must pass CI before it merges.

## License

MIT: see [LICENSE](LICENSE).
