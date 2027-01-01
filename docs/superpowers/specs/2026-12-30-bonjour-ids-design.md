# Bonjour ids: design

2026-12-30. **Approved by the owner on 2026-12-30**, with the id and code changes below.
"Owner" marks what the owner said; everything else is Claude's proposal.

## Intent

Owner: Bonjour is the front door to Babb's commands for company participation
and management, and at its root a service that identifies and assigns ids.
It is present in several products, babb-app among them. It must be extremely
no fuss: one button, type a name, accept. The name is not required.

## The root

Owner: assigning and reviewing sit on top; keep the root small.

The five commands below are Claude's proposal, the same in the command line and
in any product that holds Bonjour:

| Command | Does |
|---|---|
| `new` | make a thing, named or not, and give its number |
| `join` | let a device in |
| `name` | name or rename |
| `who` | look up a number or name |
| `same` | say two entries are one thing |

Dispatch, returns and review are services on top that use these ids. The ones
already in the CLI stay as they are.

## Changes made with the part 1 plan (approved)

- The id is the fingerprint of Bonjour's own birth record (`bonjour-birth/1`),
  not of a STREAM record, so it needs no board or network and never changes.
- A **personal code** is written down: the id's first 50 bits as 10 letters and
  numbers, `T0RXS-3R3VA`; two lines of five on the T-QT. The number stays.
- **Revisit soon:** code length, style and tags. Only the owner is testing; settle
  them before anyone else is given an id.
- STREAM forms (tried on a throwaway board): new is `CREATE`, rename is
  `SUPERSEDE`, same-as is `ATTEST` citing both (Claude's choice; no verb means
  "same"). Bonjour's record rides in `data.kernel`, the only extra data the
  board's fingerprint covers.

## Id, number, name (owner: "looks right")

| | Example | Use |
|---|---|---|
| Id | fingerprint of the birth record | machines |
| Number | `K7-0042` | said and written by people |
| Name | `Ann R`, optional | free to change and repeat |

Birth record: kind, name (may be empty), device id, device count, device clock
time. Later changes (rename, same-as, retire) are new records; none are edits.
An id grants no authority.

## Making one

NEW, optionally type, accept. Kind comes from where you are. Same name already
held: offer USE or NEW. An unnamed thing is shown by its number.

A number fits the name grammar (`[a-z][a-z0-9]*([-_][a-z0-9]+)*`, folded) and
the device's seven-character owner field, so it can serve as the principal when
no name is given. Checked against `names.py` and `logbook.h`; not tried against
a Writer.

## Device tag

Two characters give under 1,000 tags, so devices choosing alone can collide.
The device picks one at first start; the station checks it when the device
joins and assigns another if taken. Numbers already issued stay, and the id
still tells them apart. The tag, id key and count are wiped together.

## PIN

Owner: the operator, loading the device from babb-app, might require a PIN for
certain punches or all. **No PIN on power-up for now** (owner). One device is
one person for now; some will later serve several.

The rest is proposal.

- Policy is a device setting loaded by babb-app: OFF (the default) or CHOSEN
  PUNCHES (any or all). The operator sets the policy; the person sets the PIN.
- The punch keeps the time of the first press, not of the last digit (D-54).
- A required PIN that is not given: keep the punch as unconfirmed (reported),
  never drop it. With the PIN it is enacted, as D-39 has it.
- Wrong PINs add a growing wait. Nothing is ever erased for them: the device may
  hold the only copy. The operator can reset a PIN when loading the device.
- A record may say a PIN was required and given. Neither the PIN nor a hash of it
  goes in a log or an id.
- Four digits is 10,000 choices: it stops a passer-by, not someone who reads the
  flash (flash encryption not examined). A station that checks one keeps a salted
  slow hash outside the log.
- Reopens D-45 (no PIN created or set); D-37 says "PIN later".

## Joining a station

Owner: cable first is fine; devices should also join without a cable later.

Proposal: the join is the same exchange on any link. The device offers its id,
tag and (when it has one) public key; the station lists it as waiting; the
operator accepts and sets its person and PIN policy. The join record says how it
joined.

- **Cable, first:** being plugged in shows it is the device in hand. No codes.
  Works with a random device id, before the signing trial.
- **Wireless, later:** device and station each show the same short code, derived
  from both keys, and a press on each confirms it. The exchange must commit to
  keys before revealing them, or a short code can be forced to match. Needs keys
  on the device. Radio not chosen.

## Several people on one device (later)

So nothing has to be redone: a person's id is never the device's id; a record
says both who and on which device; a PIN belongs to a person on a device.
Numbers still come from the device.

## Open

- Whether an unconfirmed punch is right when the PIN is skipped.
- Withdrawing a "same as".
- Recognition of one person across companies.

## Overlap

Ids, signed identity and pairing are items 5, 6 and 12 of the Assemble roadmap
held by another session. Design here; build once.
