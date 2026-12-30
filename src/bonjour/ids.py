"""Ids made without a network.

A thing's id is the fingerprint of its birth record. The record is Bonjour's
own, so the id needs no board or provider and never changes. Anything that
reproduces canonical() gets the same id: see tests/vectors/ids.json.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import unicodedata

from . import names

FORM = "bonjour-birth/1"
NAME_MAX = 200
# Crockford base 32: no I, L, O or U, so a written code is hard to misread.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LETTERS = ALPHABET[10:]
CODE_LENGTH = 10


class IdError(ValueError):
    pass


def clean_name(name: str) -> str:
    """One spelling for one name; a name may be empty."""
    name = unicodedata.normalize("NFC", name).strip()
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in name):
        raise IdError("a name cannot contain control characters")
    if len(name) > NAME_MAX:
        raise IdError(f"a name is at most {NAME_MAX} characters")
    return name


def clean_kind(kind: str) -> str:
    try:
        return names.fold_name(kind, "kind")
    except names.NameError_ as exc:
        raise IdError(str(exc)) from exc


def birth(kind, name, device, count, at) -> dict:
    return {"form": FORM, "kind": clean_kind(kind), "name": clean_name(name),
            "device": device, "count": int(count), "at": int(at)}


def canonical(record: dict) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode()


def id_of(record: dict) -> str:
    return "sha256:" + hashlib.sha256(canonical(record)).hexdigest()


def _grouped(code: str) -> str:
    return f"{code[:5]}-{code[5:]}"


def code_of(thing_id: str) -> str:
    """The written form of an id: its first 50 bits."""
    bits = int(thing_id.removeprefix("sha256:")[:13], 16) >> 2
    return _grouped("".join(ALPHABET[(bits >> shift) & 31]
                            for shift in range(45, -1, -5)))


def parse_code(text: str) -> str | None:
    """A code as typed back, or None if it cannot be one."""
    plain = text.upper().replace("-", "").replace(" ", "")
    plain = plain.translate(str.maketrans("OIL", "011"))
    if len(plain) != CODE_LENGTH or any(c not in ALPHABET for c in plain):
        return None
    return _grouped(plain)


def new_device() -> dict:
    """Id, tag and count travel together, so none is reset alone."""
    return {"device": "d-" + secrets.token_hex(8),
            "tag": secrets.choice(LETTERS) + secrets.choice(ALPHABET),
            "count": 0}


def number(tag: str, count: int) -> str:
    return f"{tag}-{count:04d}"
