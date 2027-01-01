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

## Connect to a Babb setup

```text
bonjour init
bonjour connect babb --provider-url http://127.0.0.1:8765 --board babb-work
export BONJOUR_PROVIDER_TOKEN=<provider token>   # env, not stored
bonjour doctor
bonjour provision
bonjour questions capture "..." --topic stream
```

Provider side must run with `STREAM_READER_TOKEN` matching the env
token and `STREAM_BONJOUR_TRUSTED_KEYS=<operator>=<public key from
bonjour init/doctor>`. Doctor reports identity, connection, token
presence, registry verification and board status, or the exact
provider error.

## Dispatch / Returns / Review

Against an Assemble provider (subprocess or HTTP):

```sh
bonjour dispatch assign claude --capture sha256:<digest> --request-key d1 [--declare-kinds]
bonjour dispatch list [--status assigned]
bonjour --agent claude returns submit "<text>" --dispatch sha256:<digest> --request-key r1
bonjour returns list
bonjour review accept|refuse "<reason>" --return sha256:<digest> --request-key v1
bonjour review join "<reason>" --return sha256:<digest> --review sha256:<digest> --request-key j1
```

Explicit `--request-key` required (idempotency, never generated);
ingress is the connection name; principal is `--agent` or operator.
Writes run plan -> sign exact envelope -> call with identity, so the
main act authenticates verified; facet acts stay label-only.
Census: dispatch available, returns partial (long-text CAS),
review partial (join single-return, list unmapped).

## Ids

`new`, `who`, `name` and `same` work offline, with no `init` or provider.

```sh
bonjour new person "Ann R"     # number, personal code and id
bonjour new customer           # a name is optional
bonjour who T0RXS-3R3VA        # or a number, or a name
bonjour name K7-0002 "Unit 9"
bonjour same K7-0001 K7-0003   # the first is the one used from now on
bonjour send                   # sign and send what this board has not had
```

The register is `register.jsonl` and `device.json` in the state folder; back
them up together. A code identifies a thing and does not prove who holds it.
`tests/vectors/ids.json` holds the examples any other implementation must pass.
The send tests need a Stream checkout: `STREAM_REPO=<path> python3 -m unittest
discover -s tests`. A "same as" cannot yet be withdrawn.
