"""Bonjour: standalone front door. No Stream/Assemble imports.

Bonjour holds operator identity, stance and scope pin, signs each
exact provider envelope, and invokes provider services over HTTP.
Scope pin grants nothing; provider board grants are the authority
basis. Generic core: operator, board and provider URL are config,
not hard-coded Babb assumptions (defaults are first configuration).
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import secrets
import sys
import time
import urllib.request
import uuid

from . import identity as bi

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
    req = urllib.request.Request(
        config["provider_url"].rstrip("/") + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"X-Stream-Token": config["provider_token"]}
                    if config.get("provider_token") else {})},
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
    return env


def _sign(config, seed, agent, env):
    now = int(time.time())
    env["identity"] = bi.make_claim(
        env, operator=config["operator"], agent=agent,
        operator_stance=env["operator_stance"],
        scope_pin=env["scope_pin"], session_id=config["session_id"],
        issued_at=now, expires_at=now + 1800, os_uid=os.getuid(),
        secret_seed=seed)
    return env


def _capture(config, seed, agent, service, text, topic, sensitivity,
             transport):
    if topic not in TOPICS:
        raise BonjourError(f"undeclared topic {topic!r}")
    if sensitivity not in SENSITIVITIES:
        raise BonjourError(f"undeclared sensitivity {sensitivity!r}")
    if not text.strip():
        raise BonjourError("text must be non-empty")
    board = (config.get("scope_pin") or {}).get("board", "babb-work")
    principal = agent or config["operator"]
    owner = config["operator"]
    key = f"{service}-{uuid.uuid4().hex}"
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
    receipt = post(config, "/api/writer/submit", {"envelope": env},
                   transport)
    result = {"status": receipt.get("status"), "board": board,
              "request_key": key, "capture": receipt, "facets": []}
    if receipt.get("status") != "accepted":
        return result
    digest = receipt.get("act_digest")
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
    sub.add_parser("status")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            result = init(args.state, operator=args.operator,
                          provider_url=args.provider_url,
                          provider_token=args.provider_token)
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
            elif args.command == "status":
                result = post(config, "/api/writer/status",
                              {"board": board}, transport)
            elif args.action == "capture":
                result = _capture(config, seed, args.agent, args.command,
                                  " ".join(args.text), args.topic,
                                  args.sensitivity, transport)
            elif args.action == "list":
                result = post(config, f"/api/{args.command}/list",
                              {"board": board,
                               "search": args.search}, transport)
            else:
                result = post(config, f"/api/{args.command}/read",
                              {"board": board,
                               "digest": args.digest or ""}, transport)
    except BonjourError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
