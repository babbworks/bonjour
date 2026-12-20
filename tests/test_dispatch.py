"""Dispatch/Returns/Review commands: plan -> sign -> call."""
import contextlib
import io
import json
import pathlib
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bonjour import cli, identity as bi, services  # noqa: E402

DIGEST = "sha256:" + "b" * 64


def run(state, argv, transport=None):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(["--state", state] + argv, transport=transport)
    return code, json.loads(out.getvalue())


def plan_envelope(path, body, principal, service):
    """Contract-shaped plan (assemble @ 18293f0 build_act)."""
    bare = lambda d: d.removeprefix("sha256:")
    c = cli.PLAN_CONTRACT[path]
    act = {"kind": "act", "c": c["c"], "phase": "instant",
           "stratum": c["stratum"], "s": principal, "o": body["board"],
           "k": c["k"], "data": {"kernel": {}, "bridge": {"assemble": {
               "operation": c["op"], "bridge": c["bridge"]}},
               "provenance": {"source": c["src"] or "assemble-review"}}}
    if c["src"]:
        act["src"] = c["src"]
    if path.endswith("assign"):
        act.update(m={"type": "void"}, cites=[bare(body["capture_digest"])],
                   **{"for": body["agent"]})
    elif path.endswith("submit"):
        act.update(m={"type": "text", "value": body["text"]},
                   cites=[bare(body["dispatch_digest"])])
    else:
        cites = [bare(body["return_digest"])]
        if path.endswith("join"):
            cites.append(bare(body["review_digest"]))
        act.update(m={"type": "text", "value": body["reason"]}, cites=cites)
    return {"request_key": f"op:default:{body['request_key']}:act",
            "board": body["board"], "principal": principal,
            "recorder": principal, "operator_stance": "operator",
            "scope_pin": {"board": body["board"], "service": service},
            "bridge": {"id": c["bridge"]},
            "facets": {"topic": body.get("topic", c["topic_default"]),
                       "service": c["service"],
                       "sensitivity": body.get("sensitivity", "private")},
            "act": act}


class DispatchCommands(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp()
        _, self.init = run(self.state, ["init"])
        self.seen = []

        def transport(path, body):
            self.seen.append((path, json.loads(json.dumps(body))))
            if body.get("plan"):
                principal = body.get("principal") or body.get("agent")
                service = path.split("/")[2]
                return {"status": "planned",
                        "envelope": plan_envelope(path, body, principal,
                                                  service)}
            planned = self.seen[-2][1]
            principal = planned.get("principal") or planned.get("agent")
            env = plan_envelope(path, planned, principal,
                                path.split("/")[2])
            env["identity"] = body["identity"]
            verdict = bi.verify_claim(
                env, {self.init["operator"]: self.init["public_key"]},
                int(time.time()))
            return {"status": "accepted", "authentication": verdict}

        self.transport = transport

    def test_assign_plan_sign_call(self):
        code, result = run(self.state, [
            "dispatch", "assign", "claude", "--capture", DIGEST,
            "--request-key", "d1", "--declare-kinds"], self.transport)
        self.assertEqual(code, 0)
        self.assertEqual(result["authentication"]["status"], "verified")
        plan_body, call_body = self.seen[0][1], self.seen[1][1]
        self.assertTrue(plan_body["plan"])
        self.assertNotIn("plan", call_body)
        self.assertEqual(call_body["principal"], "morgen")
        self.assertEqual(call_body["agent"], "claude")
        self.assertEqual(call_body["ingress"], "default")
        self.assertIn("identity", call_body)

    def test_returns_and_review(self):
        code, result = run(self.state, [
            "--agent", "claude", "returns", "submit", "done",
            "--dispatch", DIGEST, "--request-key", "r1"],
            self.transport)
        self.assertEqual((code, result["status"]), (0, "accepted"))
        self.assertEqual(self.seen[1][1]["agent"], "claude")
        code, result = run(self.state, [
            "review", "join", "promote", "--return", DIGEST,
            "--review", DIGEST, "--request-key", "j1"], self.transport)
        self.assertEqual((code, result["status"]), (0, "accepted"))
        self.assertEqual(self.seen[-1][0], "/api/review/join")

    def test_request_key_required_and_list(self):
        code, result = run(self.state, [
            "dispatch", "assign", "claude", "--capture", DIGEST],
            self.transport)
        self.assertEqual(code, 1)
        self.assertIn("request-key", result["error"])
        code, _ = run(self.state, ["dispatch", "list", "--status",
                                   "assigned"],
                      lambda p, b: {"status": "read", "items": []})
        self.assertEqual(code, 0)

    def test_census_partial_and_int_version(self):
        decls = {d["id"]: d for d in services.declarations()}
        self.assertEqual(decls["dispatch"]["status"], "available")
        self.assertEqual(decls["returns"]["status"], "partial")
        self.assertEqual(decls["review"]["status"], "partial")
        ops = {o["name"]: o["status"]
               for o in decls["review"]["operations"]}
        self.assertEqual(ops, {"accept": "available",
                               "refuse": "available",
                               "join": "partial", "list": "unmapped"})
        self.assertTrue(all(isinstance(d["version"], int)
                            for d in decls.values()))


if __name__ == "__main__":
    unittest.main()
