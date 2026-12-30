# Bonjour ids, part 1: make an id offline and send it to base

In `~/make/bonjour`, Python standard library only. No commits unless you ask. Join, PIN and device firmware are later plans.

## Found in the STREAM trial (throwaway board)
- A new thing is a `CREATE` record, stratum enacted; an empty name is refused, so an unnamed thing carries its number as the text.
- STREAM fingerprints only the `kernel` part of the extra data. Birth fields anywhere else make two same-named entries one duplicate.
- A rename as `SUPERSEDE` citing the first record is accepted. The record for "same as" is not yet chosen.

## Change from the approved design (your call)
- Id = fingerprint of Bonjour's own birth record, not of the STREAM record, so it needs no board or network and never changes.
- Add a **personal code** to write down: 10 letters and numbers from the id. Shown `4X7M2-QKD9R` on screen and paper, and as two lines of five on the T-QT. `K7-0042` stays as the short spoken number.
- **Revisit soon:** code length, style and tags. Only you are testing for now; settle it again before anyone else gets an id.

## Steps (each: failing test first, then code)
1. `src/bonjour/ids.py`: birth record, id, personal code; fixed examples in `tests/vectors/ids.json` for later C and JavaScript copies.
2. Same file: device id, two-character tag and count, kept together so none is reset alone.
3. `src/bonjour/register.py`: add-only local file of births, names and send results.
4. `bonjour new <kind> [name]`: works offline, prints number and code.
5. `bonjour who <number|code|name>`: shows every match, never guesses.
6. `bonjour name <number|code> <name>`: a new record, no edits.
7. `bonjour send`: signs and sends what is unsent; "already held" counts as sent; other failures stay visible.
8. Choose the "same as" record from STREAM's verb list, then add `bonjour same`.

## Done when
- With no provider running, `new`, `name` and `who` work.
- After `send` to a test board, the id and code are unchanged, and sending twice adds nothing.

## Not covered
- A written code identifies; it does not prove who is holding it. That needs keys.
- `bonjour key revoke` still does not stop signing; fix it separately.
