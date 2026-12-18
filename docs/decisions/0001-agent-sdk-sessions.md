# 0001: Chat memory through Agent SDK sessions, stored in Postgres on Neon

- **Status:** accepted
- **Date:** 2026-12-18

## Context

The chatbot needs many users, many chats per user, and follow-up questions that use the whole conversation. The backend runs on Cloud Run, which starts and stops server copies at will and keeps nothing on disk, so a chat's history must live outside the server.

The first design saved every step to Firestore with our own code and rebuilt the history for each request. That means writing and testing our own history format, summarizing of long chats and resume logic.

The Claude Agent SDK already has sessions: a follow-up passes `resume` with the session ID, and the SDK loads the transcript before it starts. Given a `SessionStore` adapter, it also saves every transcript entry to outside storage while the answer runs, and it summarizes older turns (compaction) when a chat grows long.

## Decision

1. Each chat is one Agent SDK session. Firestore's chat record keeps the session ID; follow-ups pass `resume`.
2. Transcripts are saved through Anthropic's Postgres sample adapter, copied into the repo, with two additions: skip an entry that is already saved (a failed save is retried), and delete transcripts of chats unused for 30 days (the SDK never deletes).
3. The database is Postgres on Neon's free plan, in AWS US East 2 (Ohio), the nearest Neon region to Cloud Run's us-central1.
4. Firestore keeps the small app records: users, the chat list, saved query results and daily usage.
5. The adapter must pass Anthropic's conformance test suite on every change, against a throwaway Postgres in GitHub Actions.

## Why Postgres on Neon

Anthropic publishes sample adapters for Postgres, Redis and S3, and none for Firestore. Using a sample keeps us on Anthropic's own reference design instead of an adapter we would write and maintain.

| Option | Why not chosen |
|---|---|
| Firestore with our own adapter | No Anthropic sample; we would own the adapter |
| Redis on Upstash's free plan | 250 MB and 500,000 commands a month; built first as a fast cache rather than a lasting record |
| S3-style files on Google Cloud Storage | 5,000 free writes a month and every save is one write; loading a long chat fetches one file per save |
| MongoDB Atlas with MongoDB's adapter | Free clusters pause after 30 days with no connections |
| **Postgres on Neon (chosen)** | Anthropic's sample; free plan with 1 GB per project, no card, never paused for inactivity, and limits never delete data |

## Consequences

- We write the tools and settings, not the agent loop, history format or summarizing.
- A second vendor and account (Neon). Each save makes a short hop from Google's Iowa region to AWS Ohio.
- Saving is best-effort: if a save fails 3 times, the SDK drops that batch and reports `mirror_error`. Because a run resumed from the store deletes its local copy, that part of the chat has no other copy. We watch for the signal, mark the chat and log it.
- Neon's free plan sleeps after 5 idle minutes and wakes within a few hundred milliseconds. If a project uses up its 100 compute-hours or 5 GB of outbound data in a month, it pauses until the next month.
- The SDK changes often, so its version is pinned, and each upgrade must pass the conformance suite.
- The SDK's default compaction point for Claude Haiku 5.5 is far above 100,000 tokens, where Haiku's price rises 5 times. We set the auto-compact window to 100,000 tokens, the SDK's minimum.

## Sources

- Session storage: https://code.claude.com/docs/en/agent-sdk/session-storage
- Sessions and resume: https://code.claude.com/docs/en/agent-sdk/sessions
- Sample adapters: https://github.com/anthropics/claude-agent-sdk-python/tree/main/examples/session_stores
- Hosting (hybrid sessions): https://code.claude.com/docs/en/agent-sdk/hosting
- Neon plans: https://neon.com/pricing
