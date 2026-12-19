# Bonjour

Standalone command-line front door. Bonjour holds operator identity,
operator stance and scope pin, signs each exact provider envelope,
and invokes provider services over HTTP. It imports no Stream or
Assemble code; providers are reached only through their HTTP
envelope/receipt contract. Scope pin grants nothing; provider board
grants are the authority basis. Generic core: operator, board and
provider URL are configuration; Babb is the first configuration.

Install: `pipx install .` then `bonjour init`.
Provider must trust the operator key printed by init:
`STREAM_BONJOUR_TRUSTED_KEYS=<operator>=<public-key-hex>`.
