# agentic-chatbot: rules for Claude

## Output language: English only (non-negotiable)

The user may write prompts in Hindi, English or a mix of both, including Hindi typed in Latin script. Whatever language the prompt is in, everything Claude produces in this folder must be strictly in English. This includes:

- chat replies and confirmations
- plans and plan documents
- generated text, documentation and file contents
- code comments, identifiers, commit messages and PR descriptions

Never reply in Hindi or Hinglish, even when the whole prompt is in Hindi. This rule applies to every Claude session opened in this folder or any of its subfolders.

## Writing

- No em dashes or en dashes anywhere: code, comments, docs, commit messages, pull requests. Use colons, commas, semicolons or parentheses instead, and write ranges with a plain hyphen (5-10).
- The demo company is fictional. Name no real company except the vendors and open-source projects this project uses.
- Use plain words, and define a technical term the first time a document uses it.

## Private words

A private list of words must never appear in this repository, its commit messages or its pull requests. The list lives outside the repo: a local file (`~/.config/agentic-chatbot/banned-terms.txt`) and the `BANNED_TERMS` repository secret. Never print, copy or commit it.

`scripts/check_banned_terms.py` enforces the list and the dash rule, in the git hooks and in CI. Its findings name only the file and line, never the word.

## How changes are made

- Claude writes the code in small pull requests, and the owner reviews and merges every one. Claude never merges a pull request and never pushes to `main`.
- Each pull request says in plain words what changed and why.
- Each big decision gets a one-page record in `docs/decisions/`.
- Never skip the git hooks (`--no-verify`). Turn them on once per clone: `git config core.hooksPath .githooks`.
- A new check counts as done only after it has been seen to fail on a planted problem and to pass once the problem is removed.
