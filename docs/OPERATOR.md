# Bonjour operator manual

Install: `pipx install .` (or `pipx install git+https://github.com/babbworks/bonjour`).
Update: `pipx upgrade bonjour`. Rollback: `pipx install --force bonjour==<previous>`.

Connect: `bonjour init`, `bonjour connect babb --provider-url ...`,
`export BONJOUR_PROVIDER_TOKEN=...`, `bonjour doctor`.

Board/log creation: `bonjour board init <name>` (alias
`bonjour log create <name>`) asks the provider to provision a new
board log: genesis, members, grants, kind declarations. Idempotent
for the same owner; refuses another owner's board. Bonjour itself
creates no log file and runs no kernel; Stream init law stays with
the provider/Writer.

Receipts: intent is recorded in `~/.bonjour/intents.jsonl` before
submit; provider failure records `unknown`, never auto-retried.
Reconcile with `bonjour receipt <request-key>`.
