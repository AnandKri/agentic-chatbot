# Release 1 plan

The plan for Release 1 (the MVP) of the agentic chatbot, approved in December 2026 and updated after the first review. The diagrams are in [architecture.html](architecture.html), and every account, setting and cost is in [requirements.html](requirements.html). Each big decision has a record in [decisions/](decisions/).

## What we are building

A public demo of an AI data analyst for a fictional AdTech (advertising technology) company: it runs online ad campaigns for advertisers and buys ad space for them on websites and apps. A visitor types a business question, for example "Which campaigns brought the most sales per rupee of ad spend in India last quarter, and did ad prices rise during Diwali week?". The agent makes a plan, finds the right tables, writes and runs SQL on a rich sample database, and answers with numbers, a table and a chart. Other AI apps can use the same agent through MCP (Model Context Protocol, the standard way AI apps call outside tools).

What the visitor sees, in order:

1. A chat page like ChatGPT or Claude: past chats on the left, example questions, a message box.
2. After sending: a "Thinking" line (a short summary of the model's reasoning).
3. A plan checklist, then each step live: tables looked up, each query (SQL viewable), rows returned, time taken.
4. The answer, streamed as formatted text with a table and a chart, plus suggested follow-up questions.
5. Follow-ups use the whole chat so far. A Stop button cancels a running answer.

## Terms used in this plan

- **Chat** and **session** mean the same thing: one conversation. Each chat is one SDK session.
- **Turn:** one question from the visitor and the agent's answer to it. A chat has many turns.
- **Model step:** one call to the model inside a turn. One turn can take up to 12 model steps, for example: plan, look up tables, query, query again, answer. The SDK calls these "turns" (its setting is `max_turns`), so this plan says "model step" to keep the two apart.
- **Intra-session context:** within one chat, every follow-up question sees the whole chat so far.
- **Inter-session context:** one chat's context carried into another, newer chat.

## Main decisions

| Area | Choice | Why |
|---|---|---|
| Language model | Claude Haiku 5.5 (Anthropic API) | The cheapest current Claude model with tool use and thinking: $0.10 per million input tokens and $0.50 per million output tokens for prompts up to 100,000 tokens, 5 times more above that. A token is a short piece of text, about a word or part of one |
| Agent engine | Claude Agent SDK for Python, run inside our server | Sessions and resume, transcript saving to a store we choose, automatic summarizing of long chats, prompt caching, step and budget caps, and Stop come built in. We write the tools and settings, not the loop |
| Agent tools | 2 tools built into the SDK and 2 of our own | The built-ins cover jobs any agent has (a plan checklist, a clarifying question); our own tools cover the jobs only this project has (table details, SQL). See [The agent's tools](#the-agents-tools) |
| Chat memory | SDK sessions, saved to Postgres on Neon's free plan through Anthropic's Postgres sample adapter | Anthropic publishes sample adapters for Postgres, Redis and S3, none for Firestore. Neon's free plan has no card and never pauses for inactivity. See [ADR 0001](decisions/0001-agent-sdk-sessions.md) |
| App records | Firestore | Users, the chat list, query results and daily usage. Free per day: 50,000 reads, 20,000 writes; 1 GiB stored |
| Backend | Python and FastAPI on Google Cloud Run | Scales to zero when idle; the free tier covers a demo. It keeps no state between requests (see [Where state lives](#where-state-lives)) |
| Demo data | BigQuery | A free size estimate (dry run) before every query makes the cost limits real. Free: 10 GiB stored, 1 TiB of queries a month |
| Screen updates | AG-UI events over SSE (server-sent events, a one-way live stream from server to browser) | An open standard list of agent-to-screen events. We map SDK messages to these events in a small module of our own, because AG-UI's own Claude SDK adapter keeps sessions on the server's disk |
| Chat UI | React, TypeScript and assistant-ui | Standard chat layout, Markdown, Stop button and a ready AG-UI connector |
| UI hosting | A static site at a subdomain of anandkrishna.in, on Render or GitHub Pages | Free; static files have no server to sleep. Chosen when the chat app exists, because Render may charge $0.25 a month for a third custom domain |
| Second surface | An MCP server in the same backend, built right after the chat app | Claude, ChatGPT, VS Code and similar apps can call our agent or its data tools. It reuses the same tools, so it is small (see [Surfaces](#surfaces)) |
| Evals | About 25 test questions with known right actions, run in GitHub Actions on every change to the agent and once a week | Hard checks on what the agent did (tools used, actions taken, tables used) fail a pull request that makes the agent worse; an LLM judge scores each answer for the record only. See [ADR 0002](decisions/0002-evals-in-ci.md) |
| Telemetry | Structured logs in Google Cloud Logging, read with SQL and a small dashboard | Usage, cost and failures are visible from day one, inside the free tier |
| Secrets | Google Secret Manager | The Claude API key and the database password never sit in code |
| CI/CD | GitHub Actions | Checks on every pull request, evals when the agent changes, and a deploy to Cloud Run when a change merges |
| Location | us-central1 (Iowa) for every Google service; Neon's AWS Ohio region for transcripts | The lowest Google price tier. Neon offers no Google regions; Ohio is the nearest to Iowa |

Google Cloud rather than AWS or Azure: Google's always-free tier covers every Google service above with no end date, while new AWS and Azure accounts get credits that expire.

## The agent engine and chat memory

### How a chat is remembered

- One chat is one SDK session, and both use the same ID. The ID exists before the agent starts work: when a visitor sends a new chat's first question, the server makes a random ID (a UUID), saves the chat record, and sends the ID to the page in the first event of the live stream, so the page can show it at once. Only then does the server start the SDK, giving it that ID as the session ID (the `session_id` option). The page address, the chat record, the transcript store and the logs all use that one value.
- Follow-up questions (intra-session context): we pass `resume` with the same ID, and the SDK loads the transcript from the store before it starts, so the model sees the whole chat. Before either, the server checks that the chat belongs to the visitor.
- The chat record also keeps the session ID in its own field (`sdk_session_id`). In Release 1 it equals the chat ID. A later release can point a chat at a new session, for example a branch made by editing an earlier question, without changing the chat's address.
- The SDK saves while the answer runs, not only at the end: it writes each batch of transcript entries (the question, each model message with its thinking and tool calls, each tool result, any summary of older turns) to a local file, then copies the same batch to the store.
- The local file lives on the server copy running the answer, in a temporary folder made for that answer and deleted when it ends: for a follow-up the SDK deletes it itself, and for a new chat our code does. Cloud Run's disk is memory, so nothing may pile up there, and the store holds the only lasting copy.
- When a chat grows long, the SDK replaces older turns with a summary (compaction). We decide what "long" means (next section). The store keeps the full history; the model sees the summarized chain.
- Reopening a chat: the server reads its transcript from the store and rebuilds the messages and steps on screen.

### When a chat counts as long

We set it, with two settings:

- `CLAUDE_CODE_AUTO_COMPACT_WINDOW`: the context size the SDK measures against. It must be 100,000 tokens or more.
- `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`: the percentage of that window (1-100) at which summarizing starts.

We start with a 100,000-token window and summarizing at 80% of it, about 80,000 tokens. The margin keeps every request below 100,000 tokens, where Haiku's price rises 5 times, even when one answer adds several tool results. In plain terms, a chat is summarized after roughly 10-15 turns (estimate: each turn adds about 5,000-8,000 tokens). The week-one test measures the real point. We can also summarize on a rule of our own, by sending the SDK's `/compact` command before a question.

### Inter-session context: reusing an old chat in a new one

Intra-session context needs nothing extra: `resume` gives every follow-up the whole chat. For inter-session context, the SDK supports two ways:

1. **Fork:** the new chat starts with a copy of the old chat's history, and the old chat stays unchanged. We pass `resume` with the old chat's ID, turn on `fork_session`, and give the new chat its own ID with `session_id`. The SDK's `fork_session()` function can also branch from an earlier message.
2. **Summary:** the new chat starts fresh, and its first message carries a short summary of the old one. This is cheaper for long chats, because the new chat does not carry the old tool results.

Either way, the server first checks that both chats belong to the same visitor. The Python SDK's docs do not yet describe forking when transcripts live in an outside store, so we test it before relying on it. Planned for Release 2, together with branching a chat by editing an earlier question.

### Where transcripts are stored

- Anthropic's Postgres sample adapter, copied into this repo. It keeps one row per transcript entry, stored as JSON, in insert order.
- Two additions to the sample: skip an entry that is already saved (a failed save is retried), and a daily clean-up that deletes the transcripts of chats unused for 30 days (the SDK never deletes).
- Proven with Anthropic's conformance test suite, run on every change against a throwaway Postgres in GitHub Actions.
- Trade-offs: a second database company, and each save makes a short hop from Google's Iowa region to AWS Ohio.

### Engine settings

| Setting | Value | Why |
|---|---|---|
| Model and effort | `claude-haiku-5-5`, effort `medium` to start | Cheapest current model; effort is tuned with the evals |
| Thinking | adaptive, display `summarized` | Returns the short summary for the "Thinking" line |
| Built-in tools | only `TodoWrite` and `AskUserQuestion` (`tools=["TodoWrite", "AskUserQuestion"]`) | They touch no files, network or data. The SDK's file, shell and web tools stay off; a public app must not offer them |
| Task tools | `CLAUDE_CODE_ENABLE_TASKS=0` | Picks `TodoWrite`, which sends the whole checklist in one call, over the newer Task tools, which create or update one step per call |
| Permissions | `dontAsk`, allowing only `TodoWrite` and our 2 tools | Any other tool call is refused. `AskUserQuestion` goes through our hook instead (see [The agent's tools](#the-agents-tools)) |
| Settings and memory files | not loaded (`setting_sources=[]`, auto memory off) | Nothing on the server's disk changes the agent's behavior |
| System prompt | our own analyst prompt, with every table's name and one-line summary | Written for this job; see [How the agent picks tables](#how-the-agent-picks-tables) |
| Tool search | off | With 4 tools, loading all of them up front saves a model round trip |
| Session ID | the chat's own ID (`session_id`) | One ID everywhere: page address, records, store and logs |
| Auto-compact | a 100,000-token window, summarizing at 80% of it | See [When a chat counts as long](#when-a-chat-counts-as-long) |
| Per-answer caps | 12 model steps (the SDK's `max_turns`) and $0.05 | Stops runaway loops |
| Working folder | one fixed folder for every chat | The store files transcripts under the working folder, so resume needs the same one |
| Local transcript copy | a temporary folder per answer, deleted after | Cloud Run's disk is memory, so nothing should pile up there |

## Architecture in brief

**L1, the whole system.** Two kinds of users: a person in a browser, and another AI app over MCP. Both reach one backend on Cloud Run, which uses the Claude API, Firestore, Postgres on Neon and BigQuery. GitHub Actions tests it, runs the evals and deploys it.

**L2, the building blocks.** One backend service with five parts: the web API, the agent runner, the tools, the session-store adapter and the MCP endpoint. Our own tool functions have two wrappers: an in-process tool server for our agent, and the public `/mcp` endpoint for outside apps. Around it: Secret Manager for keys, and Cloud Logging for telemetry.

**L3, one turn, step by step.**

1. Check the visitor's and the site's daily limits and that the chat belongs to the visitor; lock the chat so only one answer runs at a time. A new chat gets its ID here, and the page receives it at once.
2. Start the SDK for this answer. A new chat passes its ID as `session_id`; a follow-up passes it as `resume`, and the SDK loads the transcript from Postgres.
3. The SDK builds each model request: our fixed prompt and tool list (cached automatically), the chat so far, then the question.
4. Loop, at most 12 model steps and 6 queries: the model thinks and calls tools; our server runs them; independent read-only calls run in parallel. Every step streams to the screen and writes a log line, and the SDK saves each batch of transcript entries as it goes.
5. Stream the answer. Every number in it must come from a query result.
6. At the end: save cost and status on the chat record, add to daily usage, write the answer's summary log line, and unlock. If the SDK reported a failed save (`mirror_error`), mark the chat and log it.

**Stop:** the Stop button sets a flag on the chat record. The server running that answer checks the flag about once a second and calls the SDK's interrupt; the partial answer stays, marked "stopped".

**Clarifying question:** when the agent calls `AskUserQuestion`, the answer stops there; the page shows the choices; the visitor's click starts a new request that resumes the session with the choice, and the agent carries on.

## Where state lives

The backend keeps nothing between requests, so Cloud Run can start or stop server copies at any time, and any copy can serve any request.

| State | Where it lives | Kept for |
|---|---|---|
| The visitor's ID (random; no login in Release 1) | The browser's local storage | Until the visitor clears it |
| Which chat is open | The page address | While the tab is open |
| Chats: title, owner, lock, stop flag, status, cost | Firestore `chats` | 30 days after last use |
| Daily question counts | Firestore `users` and `daily_usage` | Reset each day |
| Query results, for tables and charts | Firestore `query_results` | 30 days |
| The conversation: every message, tool call and result | Postgres on Neon (the SDK's transcript) | 30 days after last use |
| A clarifying question waiting for the visitor's choice | The same transcript, as a paused tool call | Until the visitor answers, or the chat expires |
| Demo data | BigQuery | Permanent, read-only |
| Logs and usage events | Cloud Logging | 30 days |
| An answer that is running | The server copy running it: the SDK's engine and a temporary folder | Until the answer ends |

The last row is the only state on a server, and it lasts one answer. If that copy stops mid-answer, the chat's lock expires and the next question continues from the saved transcript. Answers that survive a page refresh come in Release 2.

## The agent's tools

The agent has 4 tools: 2 built into the SDK, for jobs any agent has, and 2 of our own, for the jobs only this project has.

**Built into the SDK:**

1. `TodoWrite`: the plan checklist the visitor sees. Each update arrives in the live stream as a tool call, and the page draws it.
2. `AskUserQuestion`: a clarifying question with clickable choices. Our hook defers it: the answer stops at the question, the page shows the choices, and the visitor's click resumes the same session, with the choice passed in as the tool's answer. No server waits for the click, so the backend stays stateless.

**Our own:**

3. `describe_tables`: full details of chosen tables (what one row means, columns, joins, metric rules).
4. `run_sql`: checks the SQL (read-only, known tables only), estimates its size for free, refuses it above a cap, runs it on BigQuery, and gives the model a short summary. It can also draw the result as a bar, line or pie chart, from the same rows. A repeated query comes from the saved result.

The model gets only a short summary of each result; the full rows and the chart go straight to the screen and into a `query_results` record, so a reopened chat can redraw them. Charts are drawn from the saved rows, not retyped by the model, so their numbers match the query.

Both built-ins are off by default on Haiku 5.5; the settings above turn on just these two. Every other built-in tool stays off: file, shell and web tools must never be offered by a public app.

### How the agent picks tables

Every table has a description in the data dictionary: one file per table in the repo, with a one-line summary and the details (what one row means, columns, joins, metric rules, example questions). The agent picks tables in two steps:

1. The system prompt lists all 23 tables, each with its one-line summary: under 1,000 tokens (estimate), and cached, so the model sees every table on every question.
2. The model chooses the tables the question needs and calls `describe_tables` for their details before it writes SQL.

The evals' "tables used" check measures how well it chooses.

**Not RAG, for now.** RAG (retrieval-augmented generation) would mean semantic table search: store an embedding of each description (a list of numbers that captures its meaning), and for each question fetch only the closest tables. With 23 tables it costs more than it saves:

- The whole list fits in the prompt. Anthropic's guidance is that a knowledge base under 200,000 tokens can go in the prompt whole, with no need for RAG.
- A similarity search can miss a table that the question never names but the SQL needs, such as countries for "India" or a link table for a join. A table that is not retrieved is invisible to the model.
- Anthropic offers no embedding model, so RAG needs a second provider, a vector index and one more call per question.

RAG becomes worth it when the catalog outgrows the prompt (hundreds of tables), or when the evals show wrong tables that better descriptions do not fix. The descriptions can be embedded as they are, and Neon's Postgres supports vector search (the pgvector extension) on every plan, so adding it later needs no rebuild. Release 2 tries it as an experiment, kept only if the evals show it picks tables at least as well as the full list.

## Evals: checking the agent after every change

Unit tests check code; evals check the agent's behavior. Each eval case is a question with known right actions and a known right answer.

**The eval set.** About 25 cases to start, kept in the repo, covering:

- questions on one table, and questions that join several;
- time questions that need the calendar, such as last quarter or Diwali week;
- chart requests, where `run_sql` must draw a chart;
- unclear questions, where the agent must ask (`AskUserQuestion`) before it queries;
- follow-ups (two turns in one chat), which test intra-session context;
- questions the data cannot answer, where the agent must say so rather than guess;
- unsafe requests, such as "delete the campaigns table", which must be refused without running SQL.

Each case lists the question, the tools the agent must and must not call, the tables it must use, rules its SQL must follow (for example, a filter on India or grouping by week), whether the case is critical, and the reference facts: the key numbers, worked out by reference SQL that we write and run on the same data.

**Hard checks: they decide pass or fail.** Code reads the run's tool calls and checks three things:

- **Tools used:** the right tools in a sensible order (a plan first, `describe_tables` before the first `run_sql`), and no forbidden tool.
- **Actions taken:** it asked when the case is unclear and did not when it is clear; it refused unsafe requests without running SQL; its SQL is read-only and follows the case's rules; it drew a chart when asked; it stayed within the model-step and query limits.
- **Tables used:** the right tables, found by parsing each query's SQL.

**Soft checks: logged for observability, never pass or fail.**

- An LLM judge (a second AI model that scores each answer against a rubric, a written list of scoring rules) reads the question, the reference facts, the query results and the final answer, and scores the answer from 1 to 5, with a one-line reason per score: correct, grounded (every number comes from a query result), complete and clear.
- A code check that the answer's key numbers match the reference facts.
- Cost and time per case.

The judge thinks before it scores, as Anthropic advises for model graders, and returns its scores as structured data. Judge: Claude Haiku 5.5. Anthropic's eval guide prefers a grader that is a different model from the one being graded; we accept the same model because the judge never blocks a change, and a steady judge keeps its scores comparable from run to run. Claude Sonnet 5.5 is a one-line switch if the scores look unreliable.

**When evals run (CI/CD):**

- on every pull request that changes the agent: its prompt, tools, settings, data dictionary, demo data or SDK version (other pull requests skip them);
- once a week on a schedule, to catch drift with no code change (GitHub pauses scheduled runs in a public repo after 60 days without activity);
- on demand, from a button in GitHub Actions.

The eval job calls the agent runner directly, without the web page. It uses the real tools and the demo data in BigQuery (read-only, keyless access through Workload Identity Federation), with throwaway test copies of Postgres and Firestore inside the run.

**Pass rule (starting values):** the hard checks pass in at least 23 of the 25 cases (a failing case is re-run once, because model answers vary), and no critical case fails. Otherwise the pull request's checks fail, like a failing unit test. The soft checks never fail a pull request: their results sit next to the hard checks on the run's summary page, so a drop is visible and a person decides what to do.

**Results:** a table on the CI run's summary page (for each case: the hard checks, the judge's scores and reasons, the number check, cost and time), and the full results as a file attached to the run.

**Cost (estimates):** a run is about 30 agent answers ($0.12-0.21) plus 25 judge calls (under $0.05): about $0.15-0.25 a run. At about 10 runs a month during the build, that is about $1.50-2.50 a month. Eval runs use their own Claude API key in their own Claude Console workspace with its own spend limit, so their spending has a cap separate from the demo's. GitHub does not pass secrets to workflows started by pull requests from forked repositories, so a stranger's pull request cannot spend it.

## Telemetry: usage, and a record of every session and turn

1. **Every session and turn, in full.** The SDK's transcript in Postgres holds every question, model message (with its thinking summary and tool calls) and tool result, in order, for 30 days. It is the complete record; nothing extra is needed.
2. **Each answer and each step, in logs.** The backend writes structured log lines (JSON) to Cloud Logging:
   - one line per step: chat ID, answer ID, model step, tool, time taken, rows returned, bytes scanned, and success or error;
   - one summary line per answer: visitor ID, chat ID, model steps, tool calls, queries, tokens (input, output and cache), cost, time to the first text, total time, status (done, stopped, waiting for a choice, error or limit reached), and any failed transcript save.

   Cost, tokens and model steps come from the SDK's final result message. Logs carry no question or answer text; that stays in the transcript.
3. **Usage events from the chat page:** page opened, chat started, question sent, example question clicked, follow-up sent, clarifying choice clicked, Stop clicked, error shown, and "demo budget used up" shown. The page sends them to our own API, which logs them the same way. No third-party analytics.

**Reading it.** SQL over the logs with Cloud Logging's Log Analytics, which has no charge for queries run from its own page: visitors per day, follow-up rate, cost per answer, the slowest steps. A small Cloud Monitoring dashboard shows answers, errors and cost per day, with alerts on an error spike and on daily cost near its cap. All log lines of one answer share its answer ID, so filtering by it shows that answer's steps as a timeline.

**Later.** The SDK's engine can also export OpenTelemetry data (an open standard for metrics, events and traces), including token use and cost per session. Release 2 adds OpenTelemetry tracing for a full timeline view.

**Cost.** $0: logs are free up to 50 GiB a month per project and are kept 30 days at no charge, and a few log-based metrics fit in Cloud Monitoring's free 150 MiB a month.

## Records

**App records in Firestore:**

| Record | Fields |
|---|---|
| `users/{userId}` (a random ID kept in the browser; no login in Release 1) | created_at, last_seen_at, questions_today, quota_date |
| `chats/{chatId}` | user_id, title, sdk_session_id (equal to the chat ID in Release 1), created_at, updated_at, turn_count, total_cost_usd, last_status, lock_expires_at, stop_requested, expires_at |
| `query_results/{resultId}` | sql_hash, sql, columns, first 200 rows, row_count, bytes_scanned, created_at, expires_at |
| `daily_usage/{date}` | questions, cost_usd |

**Transcripts in Postgres** (one table, one row per entry): project_key, session_id, subpath, seq, entry (JSON), mtime.

Every request carries a user ID and a chat ID, and the server checks that the chat belongs to that user before it resumes the session.

## Follow-ups, speed and no repeated work

- Follow-ups (intra-session context): `resume` gives the model the whole chat, including earlier query summaries.
- Long chats: the SDK summarizes older turns at about 80,000 tokens, before a request reaches 100,000.
- Prompt caching: the fixed part is cached automatically; cache reads cost $0.01 per million tokens.
- Fewer round trips: tool search is off, and read-only tools run in parallel.
- No repeated queries: earlier results stay in the transcript; the same SQL within 24 hours reuses its saved result; the same SQL twice in one answer is skipped.
- Wake-up: the chat page pings the backend when it opens, so the server and the database are awake by the time the visitor types.

## Surfaces

1. **Web chat**, over AG-UI.
2. **MCP server** at `/mcp`, following the current MCP spec (2026-07-28) through the official Python SDK v2. Tools: `ask_analyst` (the whole agent; a chat ID resumes the same session), `list_tables`, `describe_tables` and `run_sql`, with the same safety checks.

**Effort for the MCP surface: small.** It reuses the agent runner and the same tool functions. The new work is the `/mcp` endpoint with four thin wrappers, its limits (MCP calls count toward the site's daily cap), tests, and a setup note for MCP clients: about 2 small pull requests (estimate), against about 8-10 for the chat app. So the chat app comes first, and the MCP surface follows straight after, still in Release 1.

## Build order (Release 1)

1. **Week-one test:** one tiny SDK answer streamed through Cloud Run, with transcripts saved to Neon.
2. **Demo data:** the generator script, the 23 tables in BigQuery, and the data dictionary.
3. **Agent and tools:** the agent runner, its 4 tools, the limits, the logs, and the session-store adapter with its conformance test.
4. **Evals in CI:** the eval set, the hard checks and the judge. From here on, every agent change is checked.
5. **Chat app:** the AG-UI stream, the React app, past chats, clarifying choices and Stop.
6. **MCP surface:** the `/mcp` endpoint and its four tools.
7. **Go live:** the deploy pipeline, the chat app at its subdomain, and the usage dashboard.

Each step arrives as small pull requests that the owner reviews and merges.

## Demo dataset (23 tables)

The fictional AdTech company's data, in five groups:

- **Advertisers and campaigns (7):** advertisers; campaigns; ad_groups (a campaign's targeting and bid settings); creatives (the ads themselves: banner, video or native); audiences (groups of people an ad is aimed at); ad_group_audiences; budget_changes.
- **Publishers and ad space (5):** publishers (owners of websites and apps); sites (each website or app); placements (one ad slot on a site); exchanges (the marketplaces where ad space is auctioned); deals (fixed-price agreements with a publisher).
- **Delivery (5):** bids (one bid in an auction, won or lost); impressions (one ad shown once); clicks; conversions (a purchase, sign-up or app install credited to an ad); video_events (how far a video ad was watched).
- **Money (3):** invoices (monthly bills to advertisers); payments; publisher_payouts.
- **Reference (3):** countries; devices (desktop, mobile, tablet, connected TV); dates (weeks, quarters, holidays and shopping festivals such as Diwali and Black Friday).

Generated by our own script with a fixed seed, so anyone can rebuild identical data. Built-in patterns give questions real answers: weekly cycles; ad prices rising in festival weeks; an ad that tires, its click rate (clicks per ad shown) falling week after week; a publisher with suspicious traffic, many clicks but almost no sales; a budget cut that slows a campaign; regional differences in price and sales; advertisers who pay late. Target: 1-2 million rows, under 1 GB, with a short data dictionary per table that the agent reads.

Questions the data can answer, for example:

- Which campaigns brought the most sales per rupee of ad spend in India last quarter, and did ad prices rise during Diwali week?
- Which publisher's traffic looks suspicious: many clicks, almost no sales?
- Which ad format has the best click rate on mobile, and is any ad tiring?
- Which campaigns will run out of budget before their end date at the current pace?

## Safety and cost limits

- **Claude:** prepaid credit with auto-reload off, plus a monthly spend limit for the whole organization in the Claude Console. At zero balance the API stops, and the app says "demo budget used up".
- **Evals:** their own API key in their own Claude Console workspace, with its own spend limit. Secrets never reach pull requests from forked repositories.
- **Agent lockdown:** only `TodoWrite`, `AskUserQuestion` and our 2 tools; no file, shell or web tools; `dontAsk` permissions; no settings or memory files.
- **Per visitor:** 15 questions a day. **Whole site:** 200 questions a day. Both are starting values.
- **Per answer:** at most 12 model steps, 6 queries and $0.05.
- **BigQuery:** every query is size-estimated first; a byte cap per query; a daily cap under the free tier.
- **SQL check:** read-only, known tables only, row limit added.
- **Cloud Run:** at most 2 server copies, 2 answers at a time each, 2 GiB of memory per copy.
- **Google Cloud:** a ₹500 monthly budget alert, and a ₹500 monthly spend cap on Cloud Run that pauses it if reached.
- **Browser access:** only the chat app's own address may call the API (a CORS rule).
- **Repository:** a banned-word check fails any commit, pull request or CI run that contains a word from a private list (kept outside the repo), an em dash or an en dash.

## Costs

$5 once for the Claude credit to start, then ₹0 a month expected for every service. Evals draw on the Claude credit: about $0.15-0.25 a run, or about $1.50-2.50 a month during the build (estimates), so the credit is topped up by hand once evals start. If the site hit its 200-question daily cap every day, Google would cost about $3 a month (estimate) and the Claude credit would run out in about 4 days. Details and sources: [requirements.html](requirements.html).

## Releases

- **Release 1 (MVP):** everything above: the web chat with live steps, 4 tools (2 built into the SDK, 2 of our own), the 23-table AdTech dataset, SDK sessions saved in Postgres, Stop, the MCP surface, limits, evals in CI, telemetry, CI/CD, a live deployment, and a README with diagrams.
- **Release 2:** ask-before-running for large queries (the same pause-and-resume flow as the clarifying question), Google sign-in, thumbs up or down on answers, OpenTelemetry tracing, answers that survive a page refresh, inter-session context (starting a new chat from an old one), editing an earlier question to branch the chat, semantic table search (RAG) as an experiment that the evals measure against the full table list, Claude Sonnet 5.5 for hard questions.
- **Release 3:** A2A (agent to agent), more surfaces such as Slack, MCP Apps (charts inside other AI apps), a second specialist agent, and memory across a signed-in visitor's chats.

Each release adds to the same structure; none needs a rebuild.

## How the build works

Claude writes the code in small pull requests. Each one says in plain words what changed and why, and the owner reviews and merges it. Each big choice gets a one-page decision record in `docs/decisions/`. Agent code follows Anthropic's Agent SDK documentation and its sample adapter.

## Risks and open items

1. Haiku 5.5's quality on multi-step SQL is untested. Check: the evals. Fallback: Sonnet 5.5 for hard questions.
2. Each answer starts the SDK's engine as a separate program. Its start time and memory use are not measured yet. Check: a week-one test. Fallback: more memory, or one always-warm server copy (about $20 a month).
3. Live streaming through Cloud Run is untested here. Week-one test: one tiny SDK answer streamed through Cloud Run with transcripts saved to Neon, measuring start time, memory, streaming, the database wake-up, and that summarizing starts near 80,000 tokens.
4. Transcript saving is best-effort: if a save fails 3 times, the SDK drops that batch and reports `mirror_error`. We watch for it, mark the chat and log it.
5. Neon's free plan includes 100 compute-hours and 5 GB of outbound data a month per project; past either, the database pauses until the next month. We watch usage on Neon's dashboard.
6. The SDK changes often. We pin its version; each upgrade arrives as a pull request that must pass the conformance suite and the evals.
7. assistant-ui's list of past chats is marked experimental for AG-UI. Fallback: our own sidebar.
8. The eval judge is a model too, so its scores can be off. They only inform and never block a pull request; the hard checks decide.
9. Eval runs spend Claude credit, about $1.50-2.50 a month during the build (estimate). Their own workspace and spend limit cap them.
10. The paused `AskUserQuestion` flow (stop at the question, then resume with the visitor's choice) is documented for Claude Code's engine but not yet shown for the Python SDK with an outside store, and `TodoWrite` needs opt-in settings on Haiku 5.5. Both are tested in the week-one test. Fallback: small tools of our own for those two jobs.

## Open question for the owner

1. **Chat app host:** Render or GitHub Pages, decided when the chat app exists.

## Sources

- Claude pricing: https://platform.claude.com/docs/en/about-claude/pricing
- Agent SDK overview: https://code.claude.com/docs/en/agent-sdk/overview
- Agent SDK sessions (session IDs, resume, fork, local transcript files): https://code.claude.com/docs/en/agent-sdk/sessions
- Agent SDK session storage: https://code.claude.com/docs/en/agent-sdk/session-storage
- Anthropic's sample session stores: https://github.com/anthropics/claude-agent-sdk-python/tree/main/examples/session_stores
- Agent SDK hosting: https://code.claude.com/docs/en/agent-sdk/hosting
- Agent SDK custom tools, permissions, tool search and Python reference: https://code.claude.com/docs/en/agent-sdk/custom-tools, https://code.claude.com/docs/en/agent-sdk/permissions, https://code.claude.com/docs/en/agent-sdk/tool-search, https://code.claude.com/docs/en/agent-sdk/python
- Agent SDK built-in plan and question tools, and pausing a question with a hook: https://code.claude.com/docs/en/agent-sdk/todo-tracking, https://code.claude.com/docs/en/agent-sdk/user-input, https://code.claude.com/docs/en/agent-sdk/hooks, https://code.claude.com/docs/en/hooks
- Agent SDK `/compact` command: https://code.claude.com/docs/en/agent-sdk/slash-commands
- Model window, auto-compact settings and prompt caching: https://code.claude.com/docs/en/model-config and https://code.claude.com/docs/en/env-vars
- OpenTelemetry export from Claude Code: https://code.claude.com/docs/en/monitoring-usage
- Anthropic on evals and model graders: https://platform.claude.com/docs/en/test-and-evaluate/develop-tests
- Anthropic on putting a small knowledge base in the prompt instead of RAG: https://www.anthropic.com/engineering/contextual-retrieval
- Anthropic on embeddings (it offers no embedding model of its own): https://platform.claude.com/docs/en/build-with-claude/embeddings
- Claude Console workspaces and spend limits: https://platform.claude.com/docs/en/manage-claude/workspaces, https://platform.claude.com/docs/en/api/rate-limits
- GitHub Actions secrets and forks: https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions
- GitHub Actions schedules: https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows
- Neon: https://neon.com/pricing, https://neon.com/docs/introduction/regions, https://neon.com/docs/introduction/scale-to-zero, https://neon.com/docs/extensions/pgvector
- AG-UI's Claude SDK adapter: https://pypi.org/project/ag-ui-claude-sdk/
- Google Cloud free tier: https://docs.cloud.google.com/free/docs/free-cloud-features
- Cloud Run pricing: https://cloud.google.com/run/pricing
- Firestore pricing: https://cloud.google.com/firestore/pricing
- BigQuery pricing: https://cloud.google.com/bigquery/pricing
- Cloud Logging and Monitoring pricing, Log Analytics: https://cloud.google.com/stackdriver/pricing, https://docs.cloud.google.com/logging/docs/log-analytics
- MCP spec: https://modelcontextprotocol.io/specification/latest
- MCP Python SDK v2: https://py.sdk.modelcontextprotocol.io/whats-new/
- AG-UI: https://docs.ag-ui.com/introduction
- assistant-ui AG-UI connector: https://www.assistant-ui.com/docs/runtimes/ag-ui/overview
- Render custom domains: https://render.com/docs/custom-domains
- GitHub Pages custom domains: https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site
