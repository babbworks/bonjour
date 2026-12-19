# Bonjour registry and identity lab

**Workable v1 status: incomplete; live operations disabled.** See the [re-pin handoff](docs/completion-handoff.md) and [v1 handoff](docs/workable-v1-handoff.md) and [operator manual](docs/operator-manual.md) for implemented pieces, security limitations and provider blockers. The `bonjour` package entry point is experimental; do not install or use it for real data.

An offline, synthetic-only CLI skeleton and language-independent contract sketches. It does not authenticate, authorize, contact Assemble, write Stream, or execute an operation. Local JSON labels and the session file are editable and untrusted. Do not use this lab to protect real data or decisions.

Requires Python 3.9+; no dependencies. From the repository root:

```sh
python3 -m unittest discover -s tests -v
python3 -m bonjour.lab stance list
python3 -m bonjour.lab stance switch personal
python3 -m bonjour.lab whoami --agent agent:demo
python3 -m bonjour.lab scope pin board:example
python3 -m bonjour.lab scope show
python3 -m bonjour.lab registry list
python3 -m bonjour.lab registry describe assemble.describe
python3 -m bonjour.lab registry verify
python3 -m bonjour.lab invoke assemble.describe --dry-run --agent agent:demo
python3 -m bonjour.lab scope clear
```

`--config`, `--state`, and `--registry` are global options placed before the command. Default state is ignored `.bonjour-lab/session.json`; use only synthetic identifiers. `configs/babb/config.example.json` is separate from generic defaults and contains a placeholder board, not a board address or grant. `sector_profile` and `operator_stance` have distinct meanings; bare `profile` is rejected. See [architecture](docs/architecture.md) and [laptop plan](docs/laptop-plan.md).
