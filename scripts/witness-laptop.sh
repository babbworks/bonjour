#!/bin/sh
# Future witness only. No provider is qualified in this branch.
set -eu
if [ "$#" -ne 3 ]; then
  printf '%s\n' 'Usage: witness-laptop.sh STATE SYNTHETIC_QUESTION_FILE REQUEST_ID' >&2
  exit 2
fi
state=$1
question=$2
request_id=$3
health=$(bonjour --state "$state" health)
printf '%s\n' "$health"
printf '%s' "$health" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get("live_operations") == "enabled" else 1)' || {
  printf '%s\n' 'STOP: provider, board and grant are not qualified. No capture attempted.' >&2
  exit 1
}
# This section is intentionally gated by the runtime health response. Operator
# must inspect the receipt and use the accepted record ID for the read command.
bonjour --state "$state" capture "$question" --request-id "$request_id"
bonjour --state "$state" receipt "$request_id"
bonjour --state "$state" list
printf '%s\n' 'Witness: inspect the Writer receipt, then run bonjour read <accepted-record-id> and compare exact bytes.'
