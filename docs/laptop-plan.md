# Laptop install, update and rollback plan

This is a proposed, manual lab procedure; no laptop deployment was performed. Use synthetic data and a separate disposable state path. Identify the laptop and verify Python and Git versions and disk space first. Obtain the exact reviewed commit from the private Bonjour repository through the operator's existing authenticated Git setup; the lab never reads or stores credentials. Confirm the commit, branch and clean status. Check the generic examples and choose a separate Babb example only if appropriate. Never place actual board IDs or credentials in these sample files.

## Install and witness

1. In a dedicated checkout, inspect `git status --short --branch`, `git rev-parse HEAD`, and `python3 -V`. Record commit, machine, date and witness.
2. Run `python3 -m unittest discover -s tests -v`. Record output and failures; stop if tests fail.
3. Use the README commands with `--state` pointing to a disposable local file. Witness that `whoami` reports unverified, principal null; the pin grants no authority; a stance switch clears the pin; verify reports the declared digest; invoke reports `prepared` and provider `not_attempted`.
4. Confirm no real data, connection, Stream record, provider execution or credentials were used. Note all unavailable checks. No service, scheduler or global installation is needed.

## Update and rollback

Before update, record the current commit and inspect changes and worktree status. Preserve any operator-created local files; do not overwrite or delete them. Review the new commit, run the same tests and witness checks in a separate checkout and compare schemas/config compatibility. Switch only after review; retain the old checkout or exact commit and state backup for rollback. For rollback, stop using the new copy, return to the previous verified checkout and rerun the witness checks with a fresh disposable session. Do not assume state is backward-compatible or silently migrate it. If registry files or trust decisions changed, independently review the old manifest's standing and expiration: rollback does not make stale declarations current. Record actual outcomes and unresolved gaps; this plan provides no automatic installer or rollback mechanism.
