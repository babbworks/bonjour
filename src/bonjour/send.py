"""Send what a board has not yet had, as STREAM records.

A new thing is CREATE, a later name is SUPERSEDE citing it, and "same as" is
ATTEST citing both. Bonjour's own
record rides in data.kernel, which the board's fingerprint covers, so two
same-named entries stay two records. Request keys come from the record's id,
so sending again after a lost reply gets the first receipt back.
"""
from __future__ import annotations

import re

CREATE, SUPERSEDE, ATTEST = 2, 3, 10
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def is_digest(value) -> bool:
    return isinstance(value, str) and bool(DIGEST.fullmatch(value))


def _act(event, register, board, principal, where):
    """(request key, bridge id, act), or None if a birth is not there yet."""
    short = event["key"].removeprefix("sha256:")[:40]
    if event["t"] == "birth":
        verb, key, bridge = CREATE, f"new:x{short}", "bridge/bonjour-new/1"
        record, text = event["birth"], event["birth"]["name"] or event["number"]
        slot, cites = "birth", None
    else:
        record = event["record"]
        if event["t"] == "name":
            verb, slot, text = SUPERSEDE, "naming", record["name"]
            about = [record["of"]]
        else:
            verb, slot, text = ATTEST, "same", "same"
            about = [record["into"], record["of"]]
        born = [register.act_of(thing, where) for thing in about]
        if not all(born):
            return None
        key, bridge = f"{slot}:x{short}", f"bridge/bonjour-{slot}/1"
        cites = [b.removeprefix("sha256:") for b in born]
    act = {"kind": "act", "c": verb, "phase": "instant", "stratum": "enacted",
           "s": principal, "o": board, "m": {"type": "text", "value": text},
           "src": "bonjour",
           "data": {"kernel": {slot: record}, "bridge": {},
                    "provenance": {"source": "bonjour"}}}
    if cites:
        act["cites"] = cites
    return key, bridge, act


def send(register, board, principal, submit, unreachable, provider) -> dict:
    """What is sent is remembered for this board at this provider.

    submit(request_key, bridge, act) returns the provider's receipt and
    raises `unreachable` when there is none."""
    where = f"{board} at {provider}"
    sent, problems = [], []
    for event in register.unsent(where):
        made = _act(event, register, board, principal, where)
        if made is None:
            problems.append(f"{event['key']}: what it cites is not on {board} yet")
            continue
        try:
            receipt = submit(*made)
        except unreachable as exc:
            problems.append(str(exc))
            break
        if receipt.get("status") != "accepted":
            problems.append(f"{event['key']}: "
                            + str(receipt.get("reason")
                                  or receipt.get("error") or receipt))
            continue
        # The provider's word, which a later record will cite under our
        # signature: it must be a digest, and not one already used.
        digest = receipt.get("act_digest")
        if not is_digest(digest) or register.holds_act(digest, where):
            problems.append(f"{event['key']}: the provider returned no "
                            "usable digest")
            continue
        register.mark_sent(event["key"], where, digest)
        sent.append(event["key"])
    return {"board": board, "sent": sent,
            "waiting": len(register.unsent(where)), "problems": problems}
