# Bonjour provider contract

Two transports, one envelope/receipt contract:

- HTTP: `bonjour connect babb --provider-url http://127.0.0.1:8765`
- Subprocess (Assemble): `bonjour connect assemble --provider-kind
  subprocess --provider-command "<assemble provider command>"`.
  Bonjour writes one JSON object to stdin: `{"path": ..., "body":
  ...}` and reads one JSON receipt object from stdout. Non-zero
  exit or non-JSON is a provider error, recorded unknown for
  captures, never auto-retried.

Paths: /api/writer/submit|receipt|provision|status,
/api/questions/capture|list|read (via submit envelopes),
/api/logger/list|read, /api/registry/list|describe|verify.

Service census: `bonjour services list|describe <id>` — bundled
declarations, hash-pinned, authority none, operations honestly
available/unmapped. Discovery grants nothing.

Frame: `bonjour frame plan <file>` validates a JSON batch frame;
members expand to separate acts before judgement/digest/replay;
partial outcomes honest by default, atomic only when declared.
