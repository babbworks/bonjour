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

## Signing seam: names, request keys, viewer envelope

Census of signing/name surfaces (no new commands; library seam only):

| Surface | Where | Rule |
|---|---|---|
| Envelope name positions (board, principal, recorder, operator_stance, scope_pin board/service, bridge id, facet names/values) | `cli._envelope` → `names.fold_envelope` | ASCII A-Z folded **before** signing; non-ASCII / outside grammar / `open` refused with `refused before signing`. Signed bytes are canonical, so case-twins sign identically. |
| Claim operator, agent | `cli._sign`, `_service_write` | folded + grammar-checked locally |
| Request key | `cli._fold_key` (capture, `_service_write`) | folded, ≤64, core segments joined by `:`; refused at proposal, before any intent is persisted, so the intent key equals the Writer namespace |
| Viewer envelope | `viewer.sign_viewer_envelope` | owner as operator and principal; bridge `bridge/viewer-reveal/1` binds `{route, digest/receipt…}`; routes `cas-read`, `receipt-read`; 300 s lifetime |

`names.py` mirrors the Writer's grammar as a local check with no Stream
import; the Writer still re-checks and judges ownership. Signing grants
no authority. Limits: the provider must have `STREAM_BONJOUR_TRUSTED_KEYS`
configured with the operator key; the laptop witness of a live reveal
is still owed. Tests: `python3 -m unittest tests.test_signing_seam`.

### Plan contract (pre-sign)

Provider-planned envelopes are signed only if they match
`cli.PLAN_CONTRACT` (source: Assemble 18293f0 declarations and bridge
docs): per-path bridge id, scope_pin service, act kind and src, plus
act content equal to the request (cited digests, assignee, exact return
text or its sha256 above 1,024 bytes, review reason). Anything else
refuses `SigningRefused` and records `refused-unsigned`. The planned act and envelope must carry exactly the declared key set
(no extra `src`/`for`/fields), `data.kernel == {}`, the declared
coordinate/stratum, and facets exactly `{topic, service, sensitivity}`: topic defaults to
the operation's default (dispatch for assign/returns, review for review)
and sensitivity to `private` when the request omits them (Assemble
`resolve_facets`). Bridge and scope_pin must equal the declared objects exactly; `material`
is allowed only as exactly `[{digest, bytes, media_type}]` computed from an
over-limit return text. Not covered:
facet envelopes (provider-side, label-only).
