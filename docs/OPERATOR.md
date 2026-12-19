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

## Laptop witness (two-phase)

`scripts/witness.sh` is two-phase because the provider only trusts an
operator key it already knows, and that key is created by `bonjour
init` — init plus signed captures in one run cannot pass on a fresh
laptop.

1. Laptop: `scripts/witness.sh phase1` — pipx install if needed,
   `bonjour init`, prints the `STREAM_BONJOUR_TRUSTED_KEYS=...` line.
2. Provider: export that line and `STREAM_READER_TOKEN=<token>`, then
   (re)start the provider. No trusted key configured means signed
   claims refuse; that is fail-closed behaviour, not a bug.
3. Laptop: `BONJOUR_PROVIDER_TOKEN=<same token> scripts/witness.sh
   phase3` — connect, doctor, board init, signed question and logger
   captures, registry verify, status. Expected: doctor reachable,
   registry ok, token present; captures `authentication: verified`;
   status chain ok; `witness ok`.

Refusals: signed capture refused → provider trusted-key env missing/
wrong or provider not restarted (`bonjour doctor` reprints the exact
line). Provider unreachable → check URL/port and that it is running.
Capture `unknown` → do not re-run; reconcile with
`bonjour receipt <request-key>`. Board init refusing another owner's
board → real conflict in the provider store; stop, do not force.
