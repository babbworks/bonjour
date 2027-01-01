"""Bonjour: standalone front door. No Stream/Assemble imports.

Bonjour holds operator identity, stance and scope pin, signs each
exact provider envelope, and invokes provider services over HTTP.
Scope pin grants nothing; provider board grants are the authority
basis. Generic core: operator, board and provider URL are config,
not hard-coded Babb assumptions (defaults are first configuration).
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import pathlib
import secrets
import shlex
import subprocess
import sys
import time
import urllib.request
import uuid

from . import identity as bi
from . import ids
from . import services as services_mod
from . import keystore
from . import names
from . import register as register_mod
from . import send as send_mod
from . import viewer

TOPICS = {
    "stream", "bonjour", "assemble", "genero", "reader", "writer",
    "questions", "logger", "registry", "identity", "authority",
    "accounting", "factory-math", "manufacturing", "machine-shop",
    "heavymap", "make", "dispatch", "returns", "digests", "review",
    "join", "publishing", "filing", "tracking", "site", "babb-home",
    "telecomms", "telux", "outstack", "security", "privacy", "legal",
    "finance", "operations", "research", "design", "product",
    "infrastructure", "agents", "claude", "codex", "muse", "niagara",
    "ontario", "new-york", "industrial-art", "training",
    "peer-education",
}
SENSITIVITIES = {"private", "internal", "public"}


class BonjourError(ValueError):
    pass


class SigningRefused(BonjourError):
    """Refused before signing: nothing was signed or sent."""


def _paths(state):
    root = pathlib.Path(state).expanduser()
    return root, root / "config.json", root / "operator.key"


def init(state, operator="morgen", stance="operator", board="babb-work",
         provider_url="http://127.0.0.1:8765", provider_token=None):
    root, config_path, key_path = _paths(state)
    root.mkdir(parents=True, exist_ok=True)
    if not key_path.exists():
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(secrets.token_bytes(32))
    config = {"operator": operator, "operator_stance": stance,
              "scope_pin": {"board": board, "service": "questions"},
              "provider_url": provider_url,
              "provider_token": provider_token,
              "session_id": uuid.uuid4().hex}
    if config_path.exists():
        config = {**config, **json.loads(config_path.read_text())}
    config_path.write_text(json.dumps(config, indent=2) + "\n")
    return {**config, "public_key": bi.public_key_hex(key_path.read_bytes()),
            "state": str(root),
            "trusted_key_env": "STREAM_BONJOUR_TRUSTED_KEYS="
            f"{operator}={bi.public_key_hex(key_path.read_bytes())}"}


def _load(state):
    _, config_path, key_path = _paths(state)
    if not config_path.exists() or not key_path.exists():
        raise BonjourError("not initialised; run: bonjour init")
    return json.loads(config_path.read_text()), key_path.read_bytes()


def _save(state, config):
    _paths(state)[1].write_text(json.dumps(config, indent=2) + "\n")


def post(config, path, body, transport=None):
    if transport is not None:
        return transport(path, body)
    if config.get("provider_kind") == "subprocess":
        command = config.get("provider_command")
        if not command:
            raise BonjourError("subprocess provider needs "
                               "--provider-command")
        try:
            proc = subprocess.run(
                shlex.split(command),
                input=json.dumps({"path": path, "body": body}),
                capture_output=True, text=True, timeout=60)
        except Exception as exc:
            raise BonjourError(f"provider subprocess failed: {exc}")
        if proc.returncode != 0:
            raise BonjourError(
                f"provider subprocess exit {proc.returncode}: "
                f"{proc.stderr.strip()[:300]}")
        try:
            return json.loads(proc.stdout)
        except ValueError:
            raise BonjourError("provider subprocess returned non-JSON")
    token = os.environ.get("BONJOUR_PROVIDER_TOKEN") or config.get(
        "provider_token")
    req = urllib.request.Request(
        config["provider_url"].rstrip("/") + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"X-Stream-Token": token} if token else {})},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except Exception as exc:  # provider unreachable is an outcome
        raise BonjourError(f"provider unreachable at "
                           f"{config['provider_url']}: {exc}")


def _envelope(config, agent, board, service, bridge, facets, act,
              request_key):
    env = {"request_key": request_key, "board": board,
           "principal": agent or config["operator"],
           "recorder": config["operator"],
           "operator_stance": config["operator_stance"],
           "scope_pin": {"board": board, "service": service},
           "bridge": {"id": bridge}, "facets": facets, "act": act}
    try:
        return names.fold_envelope(env)
    except names.NameError_ as exc:
        raise BonjourError(f"refused before signing: {exc}")


def _sign(config, seed, agent, env):
    now = int(time.time())
    try:
        operator = names.fold_name(config["operator"], "operator")
        agent = names.fold_name(agent, "agent") if agent else None
    except names.NameError_ as exc:
        raise BonjourError(f"refused before signing: {exc}")
    env["identity"] = bi.make_claim(
        env, operator=operator, agent=agent,
        operator_stance=env["operator_stance"],
        scope_pin=env["scope_pin"], session_id=config["session_id"],
        issued_at=now, expires_at=now + 1800, os_uid=os.getuid(),
        secret_seed=seed)
    return env


def _fold_key(key):
    """Fold + grammar-check a request key at proposal, so the
    persisted intent carries the exact key the Writer namespaces."""
    try:
        return names.fold_request_key(key)
    except names.NameError_ as exc:
        raise BonjourError(f"refused at proposal: {exc}")


# Per-path plan contract. Source: babbworks/assemble @ 18293f0,
# provider/registry/declarations.json (bridge ids), provider/service.py
# build_act (act shape: s,o,k,m,cites bare,src,for) and
# docs/bridges/{dispatch.assign,returns.submit,review.accept,
# review.refuse,review.join}.md (role sources). A plan whose bridge id,
# scope service, act kind or src is not listed for the path is refused.
PLAN_CONTRACT = {
    "/api/dispatch/assign": {"topic_default": "dispatch", "op": "dispatch.assign", "c": 124, "stratum": "reported",
        "bridge": "bridge/dispatch-assign/1",
                             "service": "dispatch", "k": "dispatch",
                             "src": "assemble-dispatch"},
    "/api/returns/submit": {"topic_default": "dispatch", "op": "returns.submit", "c": 74, "stratum": "reported",
        "bridge": "bridge/returns-submit/1",
                            "service": "returns", "k": "return",
                            "src": "assemble-return"},
    "/api/review/accept": {"topic_default": "review", "op": "review.accept", "c": 42, "stratum": "enacted",
        "bridge": "bridge/review-accept/1",
                           "service": "review", "k": "review",
                           "src": None},
    "/api/review/refuse": {"topic_default": "review", "op": "review.refuse", "c": 11, "stratum": "enacted",
        "bridge": "bridge/review-refuse/1",
                           "service": "review", "k": "review",
                           "src": None},
    "/api/review/join": {"topic_default": "review", "op": "review.join", "c": 10, "stratum": "enacted",
        "bridge": "bridge/review-join/1",
                         "service": "review", "k": "join", "src": None},
}
ENVELOPE_KEYS = {"request_key", "board", "principal", "recorder",
                 "operator_stance", "scope_pin", "bridge", "facets", "act"}
ENVELOPE_OPTIONAL = {"identity", "material"}  # material: see _check_material
ACT_KEYS = {"kind", "c", "phase", "stratum", "s", "o", "k", "m",
            "cites", "data"}
FACET_NAMES = {"topic", "service", "sensitivity"}
RETURN_INLINE_MAX = 1024  # UTF-8 bytes; larger text is a CAS digest


def _bare(digest):
    return str(digest).removeprefix("sha256:")


def _expected_cites(path, body):
    if path == "/api/dispatch/assign":
        return [_bare(body["capture_digest"])]
    if path == "/api/returns/submit":
        return [_bare(body["dispatch_digest"])]
    if path == "/api/review/join":
        return [_bare(body["return_digest"]), _bare(body["review_digest"])]
    return [_bare(body["return_digest"])]


def _check_act_content(path, body, env):
    """The act must say what was requested: owner/agent roles, kind,
    cited digests, assignee and the exact text (or its digest)."""
    act = env.get("act")
    if not isinstance(act, dict):
        raise SigningRefused("refused before signing: plan has no act")
    contract = PLAN_CONTRACT[path]
    expected_keys = ACT_KEYS | ({"src"} if contract["src"] else set()) \
        | ({"for"} if path == "/api/dispatch/assign" else set())
    if set(act) != expected_keys:
        raise SigningRefused("refused before signing: planned act keys "
                             "are not exactly the path's declared set")
    data = act.get("data") or {}
    if (data.get("kernel") != {}
            or data.get("bridge") != {"assemble": {
                "operation": contract["op"],
                "bridge": contract["bridge"]}}
            or set(data) != {"kernel", "bridge", "provenance"}
            or data.get("provenance") != {
                "source": contract["src"] or "assemble-review"}):
        raise SigningRefused("refused before signing: planned act data "
                             "is not the path's declared form")
    if (act.get("kind") != "act" or act.get("k") != contract["k"]
            or act.get("c") != contract["c"]
            or act.get("phase") != "instant"
            or act.get("stratum") != contract["stratum"]):
        raise SigningRefused("refused before signing: planned act "
                             "kind/coordinate/stratum do not match the path")
    if act.get("s") != env.get("principal") or act.get("o") != env.get("board"):
        raise SigningRefused("refused before signing: planned act s/o "
                             "do not match principal/board")
    if act.get("src") != contract["src"]:  # None: src must be absent
        raise SigningRefused("refused before signing: planned act src "
                             "is not the path's declared source")
    if act.get("cites") != _expected_cites(path, body):
        raise SigningRefused("refused before signing: planned act cites "
                             "do not match the requested digests")
    m = act.get("m") or {}
    if path == "/api/dispatch/assign":
        if act.get("for") != body["agent"] or m != {"type": "void"}:
            raise SigningRefused("refused before signing: planned "
                                 "assignee/limit do not match the request")
    elif path == "/api/returns/submit":
        raw = body["text"].encode()
        if len(raw) <= RETURN_INLINE_MAX:
            ok = m == {"type": "text", "value": body["text"]}
        else:
            ok = m == {"type": "digest", "value":
                       "sha256:" + hashlib.sha256(raw).hexdigest()}
        if not ok:
            raise SigningRefused("refused before signing: planned return "
                                 "text/digest does not match the request")
    elif m != {"type": "text", "value": body["reason"]}:
        raise SigningRefused("refused before signing: planned review "
                             "reason does not match the request")


def _check_facets(facets, body, contract):
    """Assemble 18293f0 resolve_facets always emits exactly
    {topic, service, sensitivity}: topic defaults to the operation's
    default topic (OPS[op][1]) and sensitivity to "private" when the
    request omits them. Require that exact dict."""
    expected = {"topic": body.get("topic", contract["topic_default"]),
                "service": contract["service"],
                "sensitivity": body.get("sensitivity", "private")}
    if facets != expected:
        raise SigningRefused("refused before signing: planned facets "
                             "are not exactly the request's "
                             "topic/service/sensitivity")


def _check_material(path, body, env):
    """Material is allowed only for a returns/submit over the inline
    limit, and must be exactly the CAS reference (digest, bytes, media_type)
    computed locally from the requested text."""
    material = env.get("material")
    if material is None:
        return
    raw = body.get("text", "").encode() if path == "/api/returns/submit" \
        else None
    if raw is None or len(raw) <= RETURN_INLINE_MAX:
        raise SigningRefused("refused before signing: planned envelope "
                             "carries unexpected material")
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    # Shape per assemble @ 18293f0 provider/service.py plan_return.
    expected = [{"digest": digest, "bytes": len(raw),
                 "media_type": "text/plain;charset=utf-8"}]
    if material != expected:
        raise SigningRefused("refused before signing: planned material "
                             "is not exactly the requested text's CAS "
                             "reference")


def _check_planned(config, agent, env, key, board, path=None, body=None):
    """Refuse to sign a provider-planned envelope that is not the one
    we asked for: non-canonical names, a different request key /
    board / principal / recorder / stance, or a viewer-reveal bridge
    (a plan must never become a reveal credential)."""
    if not isinstance(env, dict):
        raise SigningRefused("refused before signing: plan is not an envelope")
    try:
        canonical = names.fold_envelope(env) == env
    except names.NameError_:
        canonical = False
    if not canonical:
        raise SigningRefused("refused before signing: planned envelope "
                           "is not in canonical folded form")
    operator = names.fold_name(config["operator"], "operator")
    # The provider derives its own namespaced request key
    # (e.g. op:default:<key>:act); ours must be a whole segment of it.
    if key not in str(env.get("request_key")).split(":"):
        raise SigningRefused("refused before signing: planned "
                             "request_key does not carry the request key")
    for field, want in (("board", board),
                        ("operator_stance", config["operator_stance"])):
        if env.get(field) != want:
            raise SigningRefused(f"refused before signing: planned "
                                 f"{field} does not match the request")
    expected = agent or operator
    if env.get("principal") != expected:
        raise SigningRefused("refused before signing: planned principal "
                             "is not the requesting identity")
    if env.get("recorder") not in (operator, expected):
        raise SigningRefused("refused before signing: planned recorder "
                             "is neither operator nor the principal")
    if (env.get("scope_pin") or {}).get("board") != board:
        raise SigningRefused("refused before signing: planned scope_pin "
                           "board does not match the request")
    if not (ENVELOPE_KEYS <= set(env)
            <= ENVELOPE_KEYS | ENVELOPE_OPTIONAL):
        raise SigningRefused("refused before signing: planned envelope "
                             "keys are not the declared set")
    contract = PLAN_CONTRACT.get(path)
    if contract is None:
        raise SigningRefused(f"refused before signing: no plan contract "
                             f"for {path!r}")
    if env.get("bridge") != {"id": contract["bridge"]}:
        raise SigningRefused("refused before signing: planned bridge is "
                             "not exactly the path's declared bridge")
    if env.get("scope_pin") != {"board": board,
                                "service": contract["service"]}:
        raise SigningRefused("refused before signing: planned scope_pin "
                             "is not exactly {board, path service}")
    _check_facets(env.get("facets"), body, contract)
    _check_material(path, body, env)
    if (env.get("bridge") or {}).get("id") == viewer.REVEAL_BRIDGE_ID \
            or "reveal" in (((env.get("act") or {}).get("data") or {})
                            .get("bridge") or {}):
        raise SigningRefused("refused before signing: plans may not carry "
                           "a viewer-reveal binding")
    _check_act_content(path, body, env)


def _intent(state, record):
    root = pathlib.Path(state).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    path = root / "intents.jsonl"
    with path.open("a") as f:
        f.write(json.dumps(record) + "\n")
    return path


def _capture(config, seed, agent, service, text, topic, sensitivity,
             transport, state="~/.bonjour"):
    if topic not in TOPICS:
        raise BonjourError(f"undeclared topic {topic!r}")
    if sensitivity not in SENSITIVITIES:
        raise BonjourError(f"undeclared sensitivity {sensitivity!r}")
    if not text.strip():
        raise BonjourError("text must be non-empty")
    board = (config.get("scope_pin") or {}).get("board", "babb-work")
    principal = agent or config["operator"]
    owner = config["operator"]
    key = _fold_key(f"{service}-{uuid.uuid4().hex}")
    facets = {"topic": topic, "service": service,
              "sensitivity": sensitivity}
    bridge_key = "question" if service == "questions" else "note"
    act = {"kind": "act", "c": 66 if principal == owner else 74,
           "phase": "instant", "stratum": "reported",
           "s": principal, "o": board,
           "m": {"type": "text", "value": text},
           "src": f"{service}-capture",
           "data": {"kernel": {},
                    "bridge": {bridge_key: {
                        "text": text, "material": None, "topic": topic,
                        "service": service,
                        "sensitivity": sensitivity}},
                    "provenance": {"source": service}}}
    env = _sign(config, seed, agent, _envelope(
        config, agent, board, service, f"bridge/{service}-capture/1",
        facets, act, key))
    _intent(state, {"request_key": key, "board": board,
                    "service": service, "status": "prepared",
                    "at": int(time.time())})
    try:
        receipt = post(config, "/api/writer/submit",
                       {"envelope": env}, transport)
    except BonjourError:
        _intent(state, {"request_key": key, "board": board,
                        "status": "unknown",
                        "at": int(time.time())})
        raise
    _intent(state, {"request_key": key, "board": board,
                    "status": receipt.get("status"),
                    "act_digest": receipt.get("act_digest"),
                    "at": int(time.time())})
    result = {"status": receipt.get("status"), "board": board,
              "request_key": key, "capture": receipt, "facets": []}
    if receipt.get("status") != "accepted":
        return result
    digest = receipt.get("act_digest")
    if not send_mod.is_digest(digest):  # never sign the provider's junk
        result["status"] = "partial"
        return result
    for facet, value in facets.items():
        fact = {"kind": "act", "c": 74, "phase": "instant",
                "stratum": "reported", "s": principal, "o": board,
                "k": "facet-assertion",
                "m": {"type": "text", "value": f"{facet}={value}"},
                "src": "facet-assertion",
                "cites": [digest.removeprefix("sha256:")],
                "data": {"kernel": {"facet_assertion": {
                             "facet": facet, "value": value,
                             "target_digest": digest}},
                         "bridge": {},
                         "provenance": {"source": service}}}
        fenv = _sign(config, seed, agent, _envelope(
            config, agent, board, service, f"bridge/{service}-facet/1",
            facets, fact, f"{key}:facet:{facet}"))
        result["facets"].append({
            "facet": facet, "value": value,
            "receipt": post(config, "/api/writer/submit",
                            {"envelope": fenv}, transport)})
    if any(f["receipt"].get("status") != "accepted"
           for f in result["facets"]):
        result["status"] = "partial"
    return result


def _service_write(config, seed, agent, path, body, state):
    """Plan -> sign exact envelope -> call with identity.

    Assemble builds the main-act envelope, so a Bonjour claim can
    only bind it after plan:true returns it. Facet acts stay
    label-only (provider-side). Explicit request_key required by
    caller; ingress is the connection name. Unknown outcomes are
    recorded in intents and never auto-retried.
    """
    key = _fold_key(body["request_key"])
    try:
        board = names.fold_name(body["board"], "board")
    except names.NameError_ as exc:
        raise BonjourError(f"refused at proposal: {exc}")
    body = {**body, "request_key": key, "board": board}
    _intent(state, {"request_key": key, "board": body["board"],
                    "service": path, "status": "prepared",
                    "at": int(time.time())})
    try:
        planned = post(config, path, {**body, "plan": True}, _transport[0])
        if planned.get("status") != "planned":
            _intent(state, {"request_key": key, "board": body["board"],
                            "status": planned.get("status"),
                            "at": int(time.time())})
            return planned
        env = planned["envelope"]
        _check_planned(config, agent, env, key, board, path, body)
        now = int(time.time())
        claim = bi.make_claim(
            env, operator=names.fold_name(config["operator"], "operator"),
            agent=agent if env.get("principal") == agent else None,
            operator_stance=env["operator_stance"],
            scope_pin=env["scope_pin"],
            session_id=config["session_id"], issued_at=now,
            expires_at=now + 1800, os_uid=os.getuid(),
            secret_seed=seed)
        result = post(config, path, {**body, "identity": claim},
                      _transport[0])
    except SigningRefused:
        _intent(state, {"request_key": key, "board": body["board"],
                        "status": "refused-unsigned",
                        "at": int(time.time())})
        raise
    except BonjourError:
        _intent(state, {"request_key": key, "board": body["board"],
                        "status": "unknown", "at": int(time.time())})
        raise
    _intent(state, {"request_key": key, "board": body["board"],
                    "status": result.get("status"),
                    "at": int(time.time())})
    return result


def _offline(args):
    """new, who, name and same need no init, key or provider."""
    reg = register_mod.Register(args.state)
    now = int(time.time())
    if args.command == "new":
        return reg.new(args.kind, " ".join(args.words), now=now)
    if args.command == "name":
        return reg.name(args.ref, " ".join(args.words), now=now)
    if args.command == "same":
        return reg.same(args.keep, args.other, now=now)
    return {"matches": reg.find(" ".join(args.words))}


def _send(config, seed, agent, state, transport):
    board = (config.get("scope_pin") or {}).get("board", "babb-work")
    principal = agent or config["operator"]
    facets = {"topic": "identity", "service": "registry",
              "sensitivity": "private"}

    def submit(key, bridge, act):
        env = _sign(config, seed, agent, _envelope(
            config, agent, board, "registry", bridge, facets, act, key))
        receipt = post(config, "/api/writer/submit", {"envelope": env},
                       transport)
        if receipt.get("census"):
            return {"status": "refused", "reason": receipt.get("error")}
        return receipt

    return send_mod.send(register_mod.Register(state),
                         names.fold_name(board, "board"),
                         names.fold_name(principal, "principal"),
                         submit, BonjourError,
                         config.get("provider_command")
                         if config.get("provider_kind") == "subprocess"
                         else config["provider_url"])


_transport = [None]


def main(argv=None, transport=None):
    parser = argparse.ArgumentParser(prog="bonjour")
    parser.add_argument("--state", default="~/.bonjour")
    parser.add_argument("--agent", choices=sorted(bi.AGENTS))
    sub = parser.add_subparsers(dest="command", required=True)
    init_p = sub.add_parser("init")
    init_p.add_argument("--operator", default="morgen")
    init_p.add_argument("--provider-url",
                        default="http://127.0.0.1:8765")
    init_p.add_argument("--provider-token")
    sub.add_parser("whoami")
    stance = sub.add_parser("stance"); stance.add_argument("value", nargs="?")
    scope = sub.add_parser("scope")
    scope.add_argument("action", choices=["pin", "show", "clear"])
    scope.add_argument("board", nargs="?")
    scope.add_argument("service", nargs="?")
    sub.add_parser("provision")
    registry = sub.add_parser("registry")
    registry.add_argument("action", choices=["list", "describe", "verify"])
    registry.add_argument("id", nargs="?")
    for name in ("questions", "logger"):
        svc = sub.add_parser(name)
        svc.add_argument("action", choices=["capture", "list", "read"])
        svc.add_argument("text", nargs="*")
        svc.add_argument("--topic", default="stream")
        svc.add_argument("--sensitivity", default="private")
        svc.add_argument("--digest")
        svc.add_argument("--search")
    dispatch_p = sub.add_parser("dispatch")
    dispatch_p.add_argument("action", choices=["assign", "list"])
    dispatch_p.add_argument("assignee", nargs="?")
    dispatch_p.add_argument("--capture")
    dispatch_p.add_argument("--request-key")
    dispatch_p.add_argument("--topic")
    dispatch_p.add_argument("--sensitivity", default="private")
    dispatch_p.add_argument("--declare-kinds", action="store_true")
    dispatch_p.add_argument("--digest")
    dispatch_p.add_argument("--status")
    returns_p = sub.add_parser("returns")
    returns_p.add_argument("action", choices=["submit", "list"])
    returns_p.add_argument("text", nargs="*")
    returns_p.add_argument("--dispatch", dest="dispatch_digest")
    returns_p.add_argument("--request-key")
    returns_p.add_argument("--topic")
    returns_p.add_argument("--sensitivity", default="private")
    returns_p.add_argument("--digest")
    returns_p.add_argument("--status")
    review_p = sub.add_parser("review")
    review_p.add_argument("action", choices=["accept", "refuse", "join"])
    review_p.add_argument("reason", nargs="*")
    review_p.add_argument("--return", dest="return_digest")
    review_p.add_argument("--review", dest="review_digest")
    review_p.add_argument("--request-key")
    review_p.add_argument("--topic")
    review_p.add_argument("--sensitivity", default="private")
    review_p.add_argument("--declare-kinds", action="store_true")
    sub.add_parser("status")
    connect = sub.add_parser("connect")
    connect.add_argument("name", nargs="?", default="babb")
    connect.add_argument("--provider-url",
                         default="http://127.0.0.1:8765")
    connect.add_argument("--board", default="babb-work")
    connect.add_argument("--operator", default="morgen")
    connect.add_argument("--provider-kind",
                         choices=["http", "subprocess"], default="http")
    connect.add_argument("--provider-command")
    sub.add_parser("doctor")
    receipt_p = sub.add_parser("receipt")
    receipt_p.add_argument("request_key")
    conns = sub.add_parser("connections")
    conns.add_argument("action", choices=["list", "use"])
    conns.add_argument("name", nargs="?")
    board_p = sub.add_parser("board")
    board_p.add_argument("action", choices=["init", "status"])
    board_p.add_argument("name", nargs="?")
    log_p = sub.add_parser("log")
    log_p.add_argument("action", choices=["create", "status", "verify"])
    log_p.add_argument("name", nargs="?")
    services_p = sub.add_parser("services")
    services_p.add_argument("action", choices=["list", "describe"])
    services_p.add_argument("id", nargs="?")
    frame_p = sub.add_parser("frame")
    frame_p.add_argument("action", choices=["plan"])
    frame_p.add_argument("file")
    key_p = sub.add_parser("key")
    key_p.add_argument("action", choices=["protect", "rotate",
                                           "revoke", "status"])
    delegate_p = sub.add_parser("delegate")
    delegate_p.add_argument("action", choices=["issue", "verify"])
    delegate_p.add_argument("agent", nargs="?")
    delegate_p.add_argument("--board")
    delegate_p.add_argument("--hours", type=int, default=8)
    delegate_p.add_argument("--token")
    manifest_p = sub.add_parser("manifest")
    manifest_p.add_argument("action", choices=["sign", "verify"])
    manifest_p.add_argument("file", nargs="?")
    new_p = sub.add_parser("new", help="make a thing; works offline")
    new_p.add_argument("kind")
    new_p.add_argument("words", nargs="*", metavar="name")
    who_p = sub.add_parser("who", help="look up a number, code or name")
    who_p.add_argument("words", nargs="+", metavar="ref")
    name_p = sub.add_parser("name", help="name or rename a thing")
    name_p.add_argument("ref")
    name_p.add_argument("words", nargs="+", metavar="name")
    same_p = sub.add_parser("same", help="say two entries are one thing")
    same_p.add_argument("keep", help="the one used from now on")
    same_p.add_argument("other")
    sub.add_parser("send", help="send what is unsent to the board")
    args = parser.parse_args(argv)
    _transport[0] = transport
    try:
        if args.command == "init":
            result = init(args.state, operator=args.operator,
                          provider_url=args.provider_url,
                          provider_token=args.provider_token)
        elif args.command in ("new", "who", "name", "same"):
            result = _offline(args)
        else:
            config, seed = _load(args.state)
            board = (config.get("scope_pin") or {}).get("board",
                                                        "babb-work")
            if args.command == "whoami":
                result = {**config, "agent": args.agent,
                          "public_key": bi.public_key_hex(seed),
                          "authentication": "bonjour-signed-session",
                          "scope_authority": "none"}
            elif args.command == "stance":
                if args.value:
                    config["operator_stance"] = args.value
                    _save(args.state, config)
                result = {"operator_stance": config["operator_stance"]}
            elif args.command == "scope":
                if args.action == "pin":
                    config["scope_pin"] = {
                        "board": args.board or board,
                        "service": args.service or "questions"}
                    _save(args.state, config)
                elif args.action == "clear":
                    config["scope_pin"] = None
                    _save(args.state, config)
                result = {"scope_pin": config.get("scope_pin"),
                          "scope_authority": "none"}
            elif args.command == "provision":
                result = post(config, "/api/writer/provision",
                              {"board": board,
                               "owner": config["operator"]}, transport)
            elif args.command == "registry":
                result = post(config, f"/api/registry/{args.action}",
                              {"id": args.id or ""}, transport)
            elif args.command == "connect":
                config.setdefault("connections", {})[args.name] = {
                    "provider_url": args.provider_url,
                    "board": args.board, "operator": args.operator,
                    "provider_kind": args.provider_kind,
                    "provider_command": args.provider_command}
                config.update({
                    "connection": args.name,
                    "provider_url": args.provider_url,
                    "provider_kind": args.provider_kind,
                    "provider_command": args.provider_command,
                    "operator": args.operator,
                    "scope_pin": {"board": args.board,
                                  "service": "questions"}})
                _save(args.state, config)
                result = {"connection": args.name,
                          "provider_url": args.provider_url,
                          "board": args.board,
                          "operator": args.operator,
                          "token_source": "BONJOUR_PROVIDER_TOKEN env"
                          if os.environ.get("BONJOUR_PROVIDER_TOKEN")
                          else "config or none",
                          "next": "bonjour doctor"}
            elif args.command == "doctor":
                checks = {}
                checks["identity"] = {
                    "operator": config["operator"],
                    "public_key": bi.public_key_hex(seed),
                    "trusted_key_env": "STREAM_BONJOUR_TRUSTED_KEYS="
                    f"{config['operator']}={bi.public_key_hex(seed)}"}
                checks["connection"] = {
                    "name": config.get("connection", "default"),
                    "provider_url": config["provider_url"],
                    "board": board,
                    "token_present": bool(
                        os.environ.get("BONJOUR_PROVIDER_TOKEN")
                        or config.get("provider_token"))}
                try:
                    checks["registry_verify"] = post(
                        config, "/api/registry/verify", {}, transport)
                    checks["board_status"] = post(
                        config, "/api/writer/status",
                        {"board": board}, transport)
                    checks["provider_reachable"] = True
                except BonjourError as exc:
                    checks["provider_reachable"] = False
                    checks["provider_error"] = str(exc)
                result = checks
            elif args.command == "receipt":
                result = post(config, "/api/writer/receipt",
                              {"board": board,
                               "request_key": args.request_key},
                              transport)
            elif args.command == "connections":
                if args.action == "use":
                    saved = (config.get("connections") or {}).get(
                        args.name or "")
                    if not saved:
                        raise BonjourError(
                            f"unknown connection {args.name!r}")
                    config.update({
                        "connection": args.name,
                        "provider_url": saved["provider_url"],
                        "operator": saved["operator"],
                        "scope_pin": {"board": saved["board"],
                                      "service": "questions"}})
                    _save(args.state, config)
                result = {"active": config.get("connection"),
                          "connections": config.get("connections", {})}
            elif args.command in ("board", "log"):
                name = args.name or board
                if args.action in ("init", "create"):
                    result = post(config, "/api/writer/provision",
                                  {"board": name,
                                   "owner": config["operator"]},
                                  transport)
                    result = {"board": name, "log": "created-or-existing",
                              **result}
                else:
                    result = post(config, "/api/writer/status",
                                  {"board": name}, transport)
            elif args.command == "services":
                if args.action == "list":
                    result = {"authority": "none",
                              "services": services_mod.declarations()}
                else:
                    decl = services_mod.describe(args.id or "")
                    if decl is None:
                        raise BonjourError(
                            f"unknown service {args.id!r}")
                    result = decl
            elif args.command == "frame":
                frame = json.loads(pathlib.Path(args.file).read_text())
                members = frame.get("members")
                if not isinstance(members, list) or not members:
                    raise BonjourError(
                        "frame needs non-empty members list")
                result = {"frame": "bonjour.frame/v1",
                          "atomic": bool(frame.get("atomic", False)),
                          "members": len(members),
                          "outcome_rule": "partial honest per-act; "
                          "atomic only when declared",
                          "expands_to": "separate acts before "
                          "judgement/digest/replay"}
            elif args.command == "key":
                root, _, key_path = _paths(args.state)
                if args.action == "status":
                    result = {"public_key": bi.public_key_hex(seed),
                              "revoked": (root / "revoked.json").exists(),
                              "encrypted_copy": (root / "operator.key.enc").exists()}
                elif args.action == "protect":
                    passphrase = os.environ.get(
                        "BONJOUR_KEY_PASSPHRASE") or getpass.getpass(
                            "Key passphrase: ")
                    keystore.save_encrypted(
                        root / "operator.key.enc", seed, passphrase)
                    result = {"protected": True,
                              "note": "plaintext key retained until "
                              "operator removes it"}
                elif args.action == "rotate":
                    old = bi.public_key_hex(seed)
                    new_seed = secrets.token_bytes(32)
                    fd = os.open(key_path, os.O_WRONLY | os.O_TRUNC,
                                 0o600)
                    with os.fdopen(fd, "wb") as f:
                        f.write(new_seed)
                    result = {"rotated": True, "old_public_key": old,
                              "new_public_key": bi.public_key_hex(new_seed),
                              "next": "update provider trusted keys"}
                else:
                    (root / "revoked.json").write_text(json.dumps({
                        "public_key": bi.public_key_hex(seed),
                        "revoked_at": int(time.time())}))
                    result = {"revoked": True,
                              "note": "local revocation; remove from "
                              "provider trusted keys"}
            elif args.command == "delegate":
                if args.action == "issue":
                    if args.agent not in bi.AGENTS:
                        raise BonjourError("unknown agent")
                    now = int(time.time())
                    token = {"format": "bonjour-delegation/v1",
                             "operator": config["operator"],
                             "agent": args.agent,
                             "board": args.board or board,
                             "issued_at": now,
                             "expires_at": now + args.hours * 3600,
                             "authority": "none; board grants govern"}
                    canonical = json.dumps(token, sort_keys=True,
                                           separators=(",", ":")).encode()
                    token["signature"] = bi.sign(seed, canonical).hex()
                    token["public_key"] = bi.public_key_hex(seed)
                    result = token
                else:
                    token = json.loads(args.token or "{}")
                    signature = token.pop("signature", "")
                    public = token.pop("public_key", "")
                    canonical = json.dumps(token, sort_keys=True,
                                           separators=(",", ":")).encode()
                    ok = bi.verify(bytes.fromhex(public), canonical,
                                   bytes.fromhex(signature)) if public else False
                    result = {"valid": bool(ok and token.get(
                        "expires_at", 0) > int(time.time())),
                        "token": token}
            elif args.command == "manifest":
                decls = services_mod.declarations()
                canonical = json.dumps(decls, sort_keys=True,
                                       separators=(",", ":")).encode()
                digest = "sha256:" + hashlib.sha256(canonical).hexdigest()
                if args.action == "sign":
                    result = {"manifest": "bonjour-registry/v1",
                              "digest": digest,
                              "signature": bi.sign(seed, canonical).hex(),
                              "public_key": bi.public_key_hex(seed)}
                else:
                    record = json.loads(pathlib.Path(args.file).read_text())
                    ok = (record.get("digest") == digest and bi.verify(
                        bytes.fromhex(record["public_key"]), canonical,
                        bytes.fromhex(record["signature"])))
                    result = {"valid": bool(ok), "digest": digest}
            elif args.command in ("dispatch", "returns", "review"):
                ingress = config.get("connection", "default")
                principal = args.agent or config["operator"]
                if args.action == "list":
                    body = {"board": board}
                    for field, value in (
                            ("digest", args.digest),
                            ("status", args.status),
                            ("topic", args.topic),
                            ("agent", args.assignee
                             if args.command == "dispatch" else args.agent),
                            ("dispatch_digest",
                             getattr(args, "dispatch_digest", None))):
                        if value:
                            body[field] = value
                    result = post(config, f"/api/{args.command}/list",
                                  body, transport)
                else:
                    if not args.request_key:
                        raise BonjourError(
                            "explicit --request-key required "
                            "(idempotency; never generated)")
                    body = {"board": board,
                            "request_key": args.request_key,
                            "ingress": ingress,
                            "sensitivity": args.sensitivity}
                    if args.topic:
                        body["topic"] = args.topic
                    if args.command == "dispatch":
                        if args.assignee not in bi.AGENTS or not args.capture:
                            raise BonjourError(
                                "dispatch assign <claude|codex|muse> "
                                "--capture sha256:<digest>")
                        body.update({"capture_digest": args.capture,
                                     "agent": args.assignee,
                                     "principal": principal,
                                     "declare_kinds": args.declare_kinds})
                        path = "/api/dispatch/assign"
                    elif args.command == "returns":
                        if not args.agent or not args.dispatch_digest \
                                or not args.text:
                            raise BonjourError(
                                "--agent <name> returns submit <text> "
                                "--dispatch sha256:<digest>")
                        body.update({
                            "dispatch_digest": args.dispatch_digest,
                            "agent": args.agent,
                            "text": " ".join(args.text)})
                        path = "/api/returns/submit"
                    else:
                        if not args.return_digest or not args.reason:
                            raise BonjourError(
                                "review accept|refuse|join <reason> "
                                "--return sha256:<digest>")
                        body.update({
                            "return_digest": args.return_digest,
                            "reason": " ".join(args.reason),
                            "principal": principal,
                            "declare_kinds": args.declare_kinds})
                        if args.action == "join":
                            if not args.review_digest:
                                raise BonjourError(
                                    "review join needs --review "
                                    "sha256:<digest>")
                            body["review_digest"] = args.review_digest
                        path = f"/api/review/{args.action}"
                    result = _service_write(
                        config, seed, args.agent, path, body, args.state)
            elif args.command == "send":
                result = _send(config, seed, args.agent, args.state,
                               transport)
                print(json.dumps(result, indent=2))
                return 1 if result["problems"] else 0
            elif args.command == "status":
                result = post(config, "/api/writer/status",
                              {"board": board}, transport)
            elif args.action == "capture":
                result = _capture(config, seed, args.agent, args.command,
                                  " ".join(args.text), args.topic,
                                  args.sensitivity, transport,
                                  args.state)
            elif args.action == "list":
                result = post(config, f"/api/{args.command}/list",
                              {"board": board,
                               "search": args.search}, transport)
            else:
                result = post(config, f"/api/{args.command}/read",
                              {"board": board,
                               "digest": args.digest or ""}, transport)
    except (BonjourError, ids.IdError, register_mod.RegisterError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
