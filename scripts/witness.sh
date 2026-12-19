#!/bin/sh
# Bonjour laptop witness: real loop against a running provider.
#
# Two-phase by necessity: the provider only accepts signed envelopes
# from an operator key it already trusts, and that key is created by
# `bonjour init`. Running init and signed captures in one go therefore
# fails on a fresh laptop. Order:
#
#   Phase 1 (laptop):   scripts/witness.sh phase1
#                       pipx install (if needed) + bonjour init;
#                       prints the STREAM_BONJOUR_TRUSTED_KEYS line.
#   Phase 2 (provider): set STREAM_BONJOUR_TRUSTED_KEYS=<printed line>
#                       and STREAM_READER_TOKEN=<choose a token>,
#                       then (re)start the provider.
#   Phase 3 (laptop):   BONJOUR_PROVIDER_TOKEN=<same token> \
#                         scripts/witness.sh phase3
#                       connect, doctor, board init, signed question
#                       and logger captures, registry verify, status.
#
# No subcommand: refuses and prints this order. Fail-closed: a missing
# token, missing identity, or refused capture stops the witness; an
# `unknown` capture outcome is never auto-retried (reconcile with
# `bonjour receipt <request-key>`).
set -eu

usage() {
    cat >&2 <<'EOF'
usage: witness.sh phase1|phase3

phase1  install (pipx, if bonjour missing) and mint identity;
        prints STREAM_BONJOUR_TRUSTED_KEYS line for the provider.
        Then, on the provider: export that line plus
        STREAM_READER_TOKEN=<token> and (re)start the provider.
phase3  BONJOUR_PROVIDER_TOKEN=<same token> witness.sh phase3
        connect/doctor/board init/question/logger/registry/status.
EOF
}

phase1() {
    if ! command -v bonjour >/dev/null 2>&1; then
        if ! command -v pipx >/dev/null 2>&1; then
            echo "witness: pipx not found; install pipx first, then re-run phase1" >&2
            exit 1
        fi
        pipx install git+https://github.com/babbworks/bonjour
    fi
    bonjour init
    cat <<'EOF'

phase1 done. Next, on the provider machine/process:
  export STREAM_BONJOUR_TRUSTED_KEYS=<trusted_key_env line printed above>
  export STREAM_READER_TOKEN=<choose a token>
  (re)start the provider
Then back here:
  BONJOUR_PROVIDER_TOKEN=<same token> scripts/witness.sh phase3
EOF
}

phase3() {
    : "${BONJOUR_PROVIDER_TOKEN:?witness: set BONJOUR_PROVIDER_TOKEN to the provider STREAM_READER_TOKEN value}"
    if ! command -v bonjour >/dev/null 2>&1; then
        echo "witness: bonjour not installed; run phase1 first" >&2
        exit 1
    fi
    # Identity must already exist (phase1); doctor reprints the exact
    # trusted_key_env line if the provider refuses signed captures.
    bonjour connect babb --provider-url "${BONJOUR_PROVIDER_URL:-http://127.0.0.1:8765}" --board babb-work
    bonjour doctor
    bonjour board init babb-work
    bonjour questions capture "Witness question from Bonjour" --topic bonjour
    bonjour logger capture "Witness logger note from Bonjour" --topic bonjour
    bonjour registry verify
    bonjour status
    echo "witness ok"
}

case "${1:-}" in
    phase1) phase1 ;;
    phase3) phase3 ;;
    *)
        echo "witness: two-phase witness; a single run cannot pass on a fresh laptop" >&2
        usage
        exit 2
        ;;
esac
