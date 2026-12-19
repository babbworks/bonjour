# Bonjour threat model

Assets: operator key seed, provider token, signed envelopes,
receipts/intents, registry declarations.
Boundaries: Bonjour grants nothing; scope pin is not authority;
board grants in the Stream log govern; provider verifies identity
before judging; discovery (registry/services) grants nothing.

Threats and controls:
- Forged/tampered claim: signature covers claim + exact envelope
  digest; provider trusted-key check; expiry <= 1h.
- Scope-pin authority injection: pin checked against board, never
  treated as grant; negative tests pin this.
- Key theft at rest: 0600 seed, optional passphrase-encrypted copy
  (scrypt + encrypt-then-MAC), rotation + local revocation; remove
  old key from provider trusted keys to complete revocation.
- Token leakage: provider token from env, not stored in config,
  never in envelopes/logs.
- Named-agent impersonation: agents operate inside operator scope;
  delegation tokens are signed, scoped, expiring, authority none.
  Same-OS-user key access can still forge; OS keychain/hardware
  key is the next step, not claimed here.
- Registry tampering: declaration hashes + signed manifest digest.
- Unknown outcomes: intent before submit, unknown never
  auto-retried, receipt reconciliation.
