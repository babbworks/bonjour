"""Name folding and grammar for signed positions (standalone).

Bonjour signs exact bytes, so every name position is folded and
grammar-checked *before* the envelope is built and signed. The signed
form is then already the canonical form the Writer folds to, so
case-twins ("Babb-Work" / "babb-work") sign identically and the
Writer's fold never changes bytes a signature covers.

This mirrors the Writer's closed grammar as a local check; it imports
nothing from Stream. The Writer remains the authority and re-checks.

  core     [a-z][a-z0-9]*([-_][a-z0-9]+)*   1-32 chars, `open` reserved
  path id  segment(/segment|/version)+      <=64, version [0-9]+|v[0-9]+
  request  core segments joined by `:`      <=64 whole
Fold is ASCII A-Z only; non-ASCII refuses, it never casefolds.
"""
from __future__ import annotations

import re

_CORE = r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*"
_CORE_RE = re.compile(rf"^{_CORE}$")
_VERSION_RE = re.compile(r"^(?:[0-9]+|v[0-9]+)$")
_REQUEST_RE = re.compile(rf"^{_CORE}(?::{_CORE})*$")
_TABLE = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                       "abcdefghijklmnopqrstuvwxyz")


class NameError_(ValueError):
    """Outside-grammar name refused locally, before signing."""


def _ascii_fold(value, what):
    if not isinstance(value, str):
        raise NameError_(f"{what} must be a string name: {value!r}")
    if any(ord(c) > 127 for c in value):
        raise NameError_(f"{what} {value!r} is non-ASCII; names are "
                         "closed lowercase ASCII")
    return value.translate(_TABLE)


def fold_name(value, what="name") -> str:
    folded = _ascii_fold(value, what)
    if folded == "open":
        raise NameError_(f"{what} {value!r}: 'open' is reserved")
    if len(folded) > 32 or not _CORE_RE.match(folded):
        raise NameError_(f"{what} {value!r} outside name grammar "
                         "[a-z][a-z0-9]*([-_][a-z0-9]+)* (1-32 chars)")
    return folded


def fold_path_id(value, what="bridge id") -> str:
    folded = _ascii_fold(value, what)
    parts = folded.split("/")
    if len(folded) > 64 or len(parts) < 2:
        raise NameError_(f"{what} {value!r} outside path-id grammar")
    for i, part in enumerate(parts):
        if i and _VERSION_RE.match(part):
            continue
        if len(part) > 32 or not _CORE_RE.match(part):
            raise NameError_(f"{what} {value!r}: segment {part!r} "
                             "outside name grammar")
    return folded


def fold_request_key(value, what="request_key") -> str:
    """Proposal-time check: the persisted intent must carry the same
    folded key the Writer will use as its namespace."""
    folded = _ascii_fold(value, what)
    if len(folded) > 64 or not _REQUEST_RE.match(folded):
        raise NameError_(f"{what} {value!r} outside request-key "
                         "grammar (core segments joined by ':', <=64)")
    return folded


def fold_scope_pin(pin: dict) -> dict:
    out = dict(pin)
    for field in ("board", "service"):
        if out.get(field) is not None:
            out[field] = fold_name(out[field], f"scope_pin {field}")
    return out


def fold_envelope(env: dict) -> dict:
    """Fold every name position of an unsigned envelope (strict).
    Act internals, text, digests and material stay exact."""
    out = dict(env)
    if out.get("request_key") is not None:
        out["request_key"] = fold_request_key(out["request_key"])
    for field in ("board", "principal", "recorder", "operator_stance"):
        if out.get(field) is not None:
            out[field] = fold_name(out[field], field)
    if isinstance(out.get("scope_pin"), dict):
        out["scope_pin"] = fold_scope_pin(out["scope_pin"])
    bridge = out.get("bridge")
    if isinstance(bridge, dict) and bridge.get("id") is not None:
        out["bridge"] = {**bridge, "id": fold_path_id(bridge["id"])}
    if isinstance(out.get("facets"), dict):
        out["facets"] = {fold_name(k, "facet name"):
                         fold_name(v, "facet value")
                         for k, v in out["facets"].items()}
    return out
