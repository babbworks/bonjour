"""Viewer-envelope signing: owner-authenticated private reveal.

Builds and signs the envelope Stream's viewer_auth verifies. The
signature binds one route and target (bridge/viewer-reveal/1 with
reveal {route, ...target}) to the board owner as both operator and
principal, so a claim signed for one digest/route/board/receipt
cannot be replayed against another. Signing grants nothing: the
Writer judges ownership against the board log.

Shape matches viewer_auth.make_viewer_envelope; this is an
independent standalone copy (no Stream import).
"""
from __future__ import annotations

import os
import time

from . import identity as bi
from . import names

REVEAL_BRIDGE_ID = "bridge/viewer-reveal/1"
ROUTES = {"cas-read", "receipt-read"}


def make_viewer_envelope(board, principal, route, target,
                         request_key="viewer-reveal", recorder=None,
                         operator_stance="operator") -> dict:
    """Unsigned, folded viewer envelope. Refuses outside-grammar names."""
    if route not in ROUTES:
        raise names.NameError_(f"unknown reveal route {route!r}")
    if not isinstance(target, dict) or not target:
        raise names.NameError_("reveal target must be a non-empty object")
    if "route" in target:
        raise names.NameError_("reveal target may not override route")
    board = names.fold_name(board, "board")
    principal = names.fold_name(principal, "principal")
    return {
        "request_key": names.fold_request_key(request_key),
        "board": board, "principal": principal,
        "recorder": names.fold_name(recorder or principal, "recorder"),
        "operator_stance": names.fold_name(operator_stance,
                                           "operator_stance"),
        "scope_pin": {"board": board, "service": "writer"},
        "bridge": {"id": REVEAL_BRIDGE_ID},
        "facets": {"service": "writer", "sensitivity": "private"},
        "act": {"kind": "act", "c": 74, "phase": "instant",
                "stratum": "reported", "s": principal, "o": board,
                "src": "viewer-reveal",
                "data": {"kernel": {},
                         "bridge": {"reveal": {"route": route, **target}},
                         "provenance": {"source": "viewer-auth"}}},
    }


def sign_viewer_envelope(config, seed, route, target, *, board=None,
                         agent=None, request_key="viewer-reveal",
                         now=None) -> dict:
    """Signed viewer_envelope for the request body. Operator and
    principal are the board owner (the configured operator); a named
    agent may present it inside that scope but is not the principal."""
    owner = names.fold_name(config["operator"], "operator")
    board = board or (config.get("scope_pin") or {}).get("board")
    env = make_viewer_envelope(
        board, owner, route, target, request_key=request_key,
        recorder=owner, operator_stance=config["operator_stance"])
    now = int(time.time()) if now is None else now
    env["identity"] = bi.make_claim(
        env, operator=owner,
        agent=names.fold_name(agent, "agent") if agent else None,
        operator_stance=env["operator_stance"],
        scope_pin=env["scope_pin"], session_id=config["session_id"],
        issued_at=now, expires_at=now + 300, os_uid=os.getuid(),
        secret_seed=seed)
    return env
