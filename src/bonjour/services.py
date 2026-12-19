"""Bundled service census declarations. Discovery grants nothing."""
from __future__ import annotations

import hashlib
import json

SERVICES = [
    ("questions", "available", ["capture", "list", "read"],
     ["relate", "develop", "review", "spawn"]),
    ("logger", "available", ["capture", "list", "read"], ["search-cas"]),
    ("registry", "available", ["list", "describe", "verify"], []),
    ("writer", "available", ["submit", "receipt", "provision-board",
                             "status"], ["multi-board-contact"]),
    ("reader", "available", ["list", "read", "status", "verify"], []),
    ("genero", "unmapped", [], ["route"]),
    ("dispatch", "available", ["assign", "list"], []),
    ("returns", "partial", ["list"], ["submit:long-text-cas"]),
    ("review", "partial", ["accept", "refuse"],
     ["join:single-return", "list"]),
    ("publishing", "unmapped", [], ["publish"]),
    ("filing", "unmapped", [], ["file"]),
    ("tracking", "unmapped", [], ["track"]),
    ("accounting", "unmapped", [], ["post", "books"]),
    ("make", "unmapped", [], ["declare", "build"]),
    ("heavymap", "unmapped", [], ["describe"]),
]


def declarations():
    out = []
    for service_id, status, available, unmapped in SERVICES:
        decl = {"id": service_id, "version": 1, "status": status,
                "authority": "none",
                "operations": (
                    [{"name": n, "status": "available"}
                     for n in available]
                    + [{"name": n.split(":")[0],
                        "status": "partial" if ":" in n else "unmapped",
                        **({"notes": n.split(":", 1)[1]} if ":" in n
                           else {})}
                       for n in unmapped])}
        canonical = json.dumps(decl, sort_keys=True,
                               separators=(",", ":")).encode()
        decl["hash"] = "sha256:" + hashlib.sha256(canonical).hexdigest()
        out.append(decl)
    return out


def describe(service_id):
    for decl in declarations():
        if decl["id"] == service_id:
            return decl
    return None
