# Release 1 plan

The plan for Release 1 (the MVP) of the agentic chatbot, as approved in December 2026. The diagrams are in [architecture.html](architecture.html), and every account, setting and cost is in [requirements.html](requirements.html). Each big decision has a record in [decisions/](decisions/).

## What we are building

A public demo of an AI data analyst for a fictional music-streaming company. A visitor types a business question, for example "Which genres grew fastest in India last quarter, and did an ad campaign run alongside?". The agent makes a plan, finds the right tables, writes and runs SQL on a rich sample database, and answers with numbers, a table and a chart. Other AI apps can use the same agent through MCP.

What the visitor sees, in order:

1. A chat page like ChatGPT or Claude: past chats on the left, example questions, a message box.
2. After sending: a "Thinking" line (a short summary of the model's reasoning).
3. A plan checklist, then each step live: tables looked up, each query (SQL viewable), rows returned, time taken.
4. The answer, streamed as formatted text with a table and a chart, plus suggested follow-up questions.
5. Follow-ups use the whole conversation. A Stop button cancels a running answer.

## Main decisions

| Area | Choice | Why |
|---|---|---|
| Language model | Claude Haiku 5.5 (Anthropic API) | The cheapest current Claude model with tool use and thinking: $0.10 per million input tokens and $0.50 per million output tokens for prompts up to 100,000 tokens (5 times more above that) |
| Agent engine | Claude Agent SDK for Python, run inside our server | Sessions and resume, transcript saving to a store we choose, automatic summarizing of long chats, prompt caching, turn and budget caps, and Stop come built in. We write the tools and settings, not the loop |
| Chat memory | SDK sessions, saved to Postgres on Neon's free plan through Anthropic's Postgres sample adapter | Anthropic publishes sample adapters for Postgres, Redis and S3, none for Firestore. Neon's free plan has no card and never pauses for inactivity. See [ADR 0001](decisions/0001-agent-sdk-sessions.md) |
| App records | Firestore | Users, the chat list, query results and daily usage. Free per day: 50,000 reads, 20,000 writes; 1 GiB stored |
| Backend | Python and FastAPI on Google Cloud Run | Scales to zero when idle; the free tier covers a demo |
| Demo data | BigQuery | A free size estimate (dry run) before every query makes the cost limits real. Free: 10 GiB stored, 1 TiB of queries a month |
| Screen updates | AG-UI events over SSE (server-sent events, a one-way live stream from server to browser) | An open standard list of agent-to-screen events. We map SDK messages to these events in a small module of our own, because AG-UI's own Claude SDK adapter keeps sessions on the server's disk |
| Chat UI | React, TypeScript and assistant-ui | Standard chat layout, Markdown, Stop button and a ready AG-UI connector |
| UI hosting | A Render static site at a subdomain of anandkrishna.in | Free; static files have no server to sleep |
| Second surface | An MCP server (Model Context Protocol, the standard way AI apps call outside tools) in the same backend | Claude, ChatGPT, VS Code and similar apps can call our agent or its data tools |
| Secrets | Google Secret Manager | The Claude API key and the database password never sit in code |
| CI/CD | GitHub Actions | Checks on every pull request; deploys to Cloud Run when a change merges |
| Location | us-central1 (Iowa) for every Google service; Neon's AWS Ohio region for transcripts | The lowest Google price tier. Neon offers no Google regions; Ohio is the nearest to Iowa |

Google Cloud rather than AWS or Azure: Google's always-free tier covers every Google service above with no end date, while new AWS and Azure accounts get credits that expire.

## The agent engine and chat memory

### How a chat is remembered

- One chat is one SDK session. The chat record keeps the SDK's session ID.
- First question: the SDK starts a new session. Follow-up: we pass `resume` with that ID, and the SDK loads the transcript from the store before it starts, so the model sees the whole chat.
- While answering, the SDK writes every transcript entry (the question, each model message with its thinking and tool calls, each tool result, any summary of older turns) to a local file and then to the store, batch by batch.
- When a chat grows long, the SDK replaces older turns with a summary (compaction). The store keeps the full history; the model sees the summarized chain.
- Reopening a chat: the server reads its transcript from the store and rebuilds the messages and steps on screen.
- A run resumed from the store deletes its local copy at the end, so the store holds the only lasting copy.

### Where transcripts are stored

- Anthropic's Postgres sample adapter, copied into this repo. It keeps one row per transcript entry, stored as JSON, in insert order.
- Two additions to the sample: skip an entry that is already saved (a failed save is retried), and a daily clean-up that deletes the transcripts of chats unused for 30 days (the SDK never deletes).
- Proven with Anthropic's conformance test suite, run on every change against a throwaway Postgres in GitHub Actions.
- Trade-offs: a second database company, and each save makes a short hop from Google's Iowa region to AWS Ohio.

### Engine settings

| Setting | Value | Why |
|---|---|---|
| Model and effort | `claude-haiku-5-5`, effort `medium` to start | Cheapest current model; effort is tuned with the test set |
| Thinking | adaptive, display `summarized` | Returns the short summary for the "Thinking" line |
| Built-in tools | none (`tools=[]`) | The SDK ships file, shell and web tools; a public app must not offer them |
| Permissions | `dontAsk`, with only our 5 tools allowed | Any other tool call is refused |
| Settings and memory files | not loaded (`setting_sources=[]`, auto memory off) | Nothing on the server's disk changes the agent's behavior |
| System prompt | our own analyst prompt | Written for this job |
| Tool search | off | With 5 tools, loading all of them up front saves a model round trip |
| Auto-compact window | 100,000 tokens, the SDK's minimum | Keeps every request below the point where Haiku's price rises 5 times |
| Per-answer caps | 12 model turns, $0.05 | Stops runaway loops |
| Working folder | one fixed folder for every chat | The store files transcripts under the working folder, so resume needs the same one |
| Local transcript copy | a temporary folder per answer, deleted after | Cloud Run's disk is memory, so nothing should pile up there |

## Architecture in brief

**L1, the whole system.** Two kinds of users: a person in a browser, and another AI app over MCP. Both reach one backend on Cloud Run, which uses the Claude API, Firestore, Postgres on Neon and BigQuery. GitHub Actions tests and deploys it.

**L2, the building blocks.** One backend service with five parts: the web API, the agent runner, the tools, the session-store adapter and the MCP endpoint. One set of tool functions has two wrappers: an in-process tool server for our agent, and the public `/mcp` endpoint for outside apps.

**L3, one question, step by step.**

1. Check the visitor's and the site's daily limits; lock the chat so only one answer runs at a time.
2. Start the SDK for this answer. For a follow-up, pass `resume`; the SDK loads the transcript from Postgres.
3. The SDK builds each model request: our fixed prompt and tool list (cached automatically), the chat so far, then the question.
4. Loop, at most 12 turns and 6 queries: the model thinks and calls tools; our server runs them; independent read-only calls run in parallel. Every step streams to the screen, and the SDK saves each batch of transcript entries as it goes.
5. Stream the answer. Every number in it must come from a query result.
6. At the end: save cost and status on the chat record, add to daily usage, unlock. If the SDK reported a failed save (`mirror_error`), mark the chat and log it.

**Stop:** the Stop button sets a flag on the chat record. The server running that answer checks the flag about once a second and calls the SDK's interrupt; the partial answer stays, marked "stopped".

## The agent's tools

1. `update_plan`: shows or updates the checklist the visitor sees.
2. `describe_tables`: full details of chosen tables (what one row means, columns, joins, metric rules).
3. `run_sql`: checks the SQL (read-only, known tables only), estimates its size for free, refuses it above a cap, runs it on BigQuery, and gives the model a short summary. A repeated query comes from the saved result.
4. `make_chart`: turns a result into a bar, line or pie chart that the screen draws.
5. `ask_user`: asks a clarifying question with clickable choices.

The model gets only a short summary of each result; the full rows and the chart go straight to the screen and into a `query_results` record, so a reopened chat can redraw them.

## Records

**App records in Firestore:**

| Record | Fields |
|---|---|
| `users/{userId}` (a random ID kept in the browser; no login in Release 1) | created_at, last_seen_at, questions_today, quota_date |
| `chats/{chatId}` | user_id, title, sdk_session_id, created_at, updated_at, turn_count, total_cost_usd, last_status, lock_expires_at, stop_requested, expires_at |
| `query_results/{resultId}` | sql_hash, sql, columns, first 200 rows, row_count, bytes_scanned, created_at, expires_at |
| `daily_usage/{date}` | questions, cost_usd |

**Transcripts in Postgres** (one table, one row per entry): project_key, session_id, subpath, seq, entry (JSON), mtime.

Every request carries a user ID and a chat ID, and the server checks that the chat belongs to that user before it resumes the session. Nothing is kept in server memory between requests, so any server copy can serve any request.

## Follow-ups, speed and no repeated work

- Follow-ups: `resume` gives the model the whole chat, including earlier query summaries.
- Long chats: the SDK summarizes older turns before a request reaches 100,000 tokens.
- Prompt caching: the fixed part is cached automatically; cache reads cost $0.01 per million tokens.
- Fewer round trips: tool search is off, and read-only tools run in parallel.
- No repeated queries: earlier results stay in the transcript; the same SQL within 24 hours reuses its saved result; the same SQL twice in one answer is skipped.
- Wake-up: the chat page pings the backend when it opens, so the server and the database are awake by the time the visitor types.

## Surfaces

1. **Web chat**, over AG-UI.
2. **MCP server** at `/mcp`, following the current MCP spec (2026-07-28) through the official Python SDK v2. Tools: `ask_analyst` (the whole agent; a chat ID resumes the same session), `list_tables`, `describe_tables` and `run_sql`, with the same safety checks.

## Demo dataset (23 tables)

- **Catalog (6):** artists, albums, tracks, genres (each with a parent genre), track_genres, track_features. The genre tree and realistic audio-feature ranges come from the Free Music Archive dataset (CC BY 4.0, credited in the app and the README). Artist, album and track names are invented.
- **Users and money (6):** users, countries, plans, subscriptions, payments, devices.
- **Listening (6):** streams, likes, follows, playlists, playlist_tracks, searches.
- **Ads (4):** advertisers, campaigns, ad_impressions, ad_clicks.
- **Calendar (1):** dates (weeks, quarters, holidays).
- Generated by our own script with a fixed seed, so anyone can rebuild identical data, with built-in patterns that give questions real answers (weekly cycles, holiday peaks, churn after a price change, regional taste, a campaign that lifts plays). Target: 1-2 million rows, under 1 GB, with a short data dictionary per table that the agent reads.

## Safety and cost limits

- **Claude:** prepaid credit with auto-reload off, plus a $5 monthly spend limit in the Claude Console. At zero balance the API stops, and the app says "demo budget used up".
- **Agent lockdown:** no built-in tools, `dontAsk` permissions with only our 5 tools, no settings or memory files.
- **Per visitor:** 15 questions a day. **Whole site:** 200 questions a day. Both are starting values.
- **Per answer:** at most 12 turns, 6 queries and $0.05.
- **BigQuery:** every query is size-estimated first; a byte cap per query; a daily cap under the free tier.
- **SQL check:** read-only, known tables only, row limit added.
- **Cloud Run:** at most 2 server copies, 2 answers at a time each, 2 GiB of memory per copy.
- **Google Cloud:** a ₹500 monthly budget alert, and a ₹500 monthly spend cap on Cloud Run that pauses it if reached.
- **Browser access:** only the chat app's own address may call the API (a CORS rule).
- **Repository:** a banned-word check fails any commit, pull request or CI run that contains a word from a private list (kept outside the repo), an em dash or an en dash.

## Costs

$5 once for the Claude credit, then ₹0 a month expected. If the site hit its 200-question daily cap every day, Google would cost about $3 a month (estimate) and the Claude credit would run out in about 4 days. Details and sources: [requirements.html](requirements.html).

## Releases

- **Release 1 (MVP):** everything above, plus a 20-question test set with known answers and a README with diagrams.
- **Release 2:** ask-before-running for large queries, Google sign-in, thumbs up or down on answers, tracing, nightly test runs, answers that survive a page refresh, editing an earlier question to branch the chat, Claude Sonnet 5.5 for hard questions.
- **Release 3:** A2A (agent to agent), more surfaces such as Slack, MCP Apps (charts inside other AI apps), a second specialist agent.

Each release adds to the same structure; none needs a rebuild.

## How the build works

Claude writes the code in small pull requests. Each one says in plain words what changed and why, and the owner reviews and merges it. Each big choice gets a one-page decision record in `docs/decisions/`. Agent code follows Anthropic's Agent SDK documentation and its sample adapter.

## Risks and open items

1. Haiku 5.5's quality on multi-step SQL is untested. Check: the 20-question test set. Fallback: Sonnet 5.5 for hard questions.
2. Each answer starts the SDK's engine as a separate program. Its start time and memory use are not measured yet. Check: a week-one test. Fallback: more memory, or one always-warm server copy (about $20 a month).
3. Live streaming through Cloud Run is untested here. Week-one test: one tiny SDK answer streamed through Cloud Run with transcripts saved to Neon, measuring start time, memory, streaming, the database wake-up, and that compaction starts before 100,000 tokens.
4. Transcript saving is best-effort: if a save fails 3 times, the SDK drops that batch and reports `mirror_error`. We watch for it, mark the chat and log it.
5. Neon's free plan includes 100 compute-hours and 5 GB of outbound data a month per project; past either, the database pauses until the next month. We watch usage on Neon's dashboard.
6. The SDK changes often. We pin its version; each upgrade arrives as a pull request that must pass the conformance suite and the test set.
7. assistant-ui's list of past chats is marked experimental for AG-UI. Fallback: our own sidebar.
8. The Free Music Archive licence requires credit, in the README and the app's About panel.

## Sources

- Claude pricing: https://platform.claude.com/docs/en/about-claude/pricing
- Agent SDK overview: https://code.claude.com/docs/en/agent-sdk/overview
- Agent SDK sessions: https://code.claude.com/docs/en/agent-sdk/sessions
- Agent SDK session storage: https://code.claude.com/docs/en/agent-sdk/session-storage
- Anthropic's sample session stores: https://github.com/anthropics/claude-agent-sdk-python/tree/main/examples/session_stores
- Agent SDK hosting: https://code.claude.com/docs/en/agent-sdk/hosting
- Agent SDK custom tools, permissions, tool search and Python reference: https://code.claude.com/docs/en/agent-sdk/custom-tools, https://code.claude.com/docs/en/agent-sdk/permissions, https://code.claude.com/docs/en/agent-sdk/tool-search, https://code.claude.com/docs/en/agent-sdk/python
- Model window, auto-compact window and prompt caching: https://code.claude.com/docs/en/model-config and https://code.claude.com/docs/en/env-vars
- Neon: https://neon.com/pricing, https://neon.com/docs/introduction/regions, https://neon.com/docs/introduction/scale-to-zero
- AG-UI's Claude SDK adapter: https://pypi.org/project/ag-ui-claude-sdk/
- Google Cloud free tier: https://docs.cloud.google.com/free/docs/free-cloud-features
- Cloud Run pricing: https://cloud.google.com/run/pricing
- Firestore pricing: https://cloud.google.com/firestore/pricing
- BigQuery pricing: https://cloud.google.com/bigquery/pricing
- MCP spec: https://modelcontextprotocol.io/specification/latest
- MCP Python SDK v2: https://py.sdk.modelcontextprotocol.io/whats-new/
- AG-UI: https://docs.ag-ui.com/introduction
- assistant-ui AG-UI connector: https://www.assistant-ui.com/docs/runtimes/ag-ui/overview
- Free Music Archive dataset: https://github.com/mdeff/fma
