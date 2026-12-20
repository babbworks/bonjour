"""Signing seam: viewer envelope, folded names, request-key grammar."""
import copy
import pathlib
import sys
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bonjour import cli, identity as bi, names, viewer  # noqa: E402

SEED = bytes(range(32))
CONFIG = {"operator": "morgen", "operator_stance": "operator",
          "session_id": "s1", "scope_pin": {"board": "babb-work"}}
TRUSTED = {"morgen": bi.public_key_hex(SEED)}
TARGET = {"digest": "sha256:" + "ab" * 32}


def verify_as_viewer(env, route, target, owner, now):
    """Mirror of Stream viewer_auth.authorize_private checks."""
    auth = bi.verify_claim(env, TRUSTED, now)
    reveal = env["act"]["data"]["bridge"]["reveal"]
    assert reveal == {"route": route, **target}, "binding"
    assert auth["operator"] == owner == env["principal"], "not-owner"
    return auth


class ViewerEnvelope(unittest.TestCase):
    def test_sign_verify_roundtrip(self):
        now = int(time.time())
        env = viewer.sign_viewer_envelope(
            CONFIG, SEED, "cas-read", TARGET, now=now)
        auth = verify_as_viewer(env, "cas-read", TARGET, "morgen", now)
        self.assertEqual(auth["status"], "verified")
        self.assertEqual(env["bridge"], {"id": viewer.REVEAL_BRIDGE_ID})
        self.assertEqual(env["principal"], "morgen")

    def test_replay_to_other_target_or_board_fails(self):
        now = int(time.time())
        env = viewer.sign_viewer_envelope(
            CONFIG, SEED, "cas-read", TARGET, now=now)
        other = copy.deepcopy(env)
        other["act"]["data"]["bridge"]["reveal"]["digest"] = (
            "sha256:" + "cd" * 32)
        with self.assertRaises(bi.IdentityError):
            bi.verify_claim(other, TRUSTED, now)
        other = copy.deepcopy(env)
        other["board"] = "other-board"
        with self.assertRaises(bi.IdentityError):
            bi.verify_claim(other, TRUSTED, now)
        other = copy.deepcopy(env)
        other["act"]["data"]["bridge"]["reveal"]["route"] = "receipt-read"
        with self.assertRaises(bi.IdentityError):
            bi.verify_claim(other, TRUSTED, now)

    def test_agent_presents_but_operator_is_principal(self):
        now = int(time.time())
        env = viewer.sign_viewer_envelope(
            CONFIG, SEED, "cas-read", TARGET, agent="claude", now=now)
        self.assertEqual(env["identity"]["agent"], "claude")
        self.assertEqual(env["principal"], "morgen")
        verify_as_viewer(env, "cas-read", TARGET, "morgen", now)

    def test_unknown_route_and_bad_board_refused(self):
        with self.assertRaises(names.NameError_):
            viewer.sign_viewer_envelope(CONFIG, SEED, "elsewhere", TARGET)
        with self.assertRaises(names.NameError_):
            viewer.sign_viewer_envelope(
                CONFIG, SEED, "cas-read", TARGET, board="Bàbb")


class FoldedNames(unittest.TestCase):
    def _signed(self, board, key, operator="morgen"):
        config = {**CONFIG, "operator": operator}
        env = cli._envelope(
            config, None, board, "questions", "bridge/Questions-Capture/1",
            {"Topic": "Stream"}, {"kind": "act"}, key)
        env["identity"] = None
        cli._sign(config, SEED, None, env)
        return env

    def test_case_twins_sign_identically(self):
        a = self._signed("Babb-Work", "Questions-AB12", "Morgen")
        b = self._signed("babb-work", "questions-ab12", "morgen")
        for env in (a, b):  # session/time differ; compare the signed body
            env["identity"]["issued_at"] = env["identity"]["expires_at"] = 0
        self.assertEqual(bi.envelope_digest(a), bi.envelope_digest(b))
        self.assertEqual(a["board"], "babb-work")
        self.assertEqual(a["identity"]["operator"], "morgen")
        self.assertEqual(a["bridge"]["id"], "bridge/questions-capture/1")
        self.assertEqual(a["facets"], {"topic": "stream"})

    def test_grammar_and_non_ascii_refused_before_signing(self):
        for board in ("bàbb", "babb work", "open", "-x", "a" * 33):
            with self.assertRaises(cli.BonjourError, msg=board):
                self._signed(board, "questions-ab12")


class RequestKey(unittest.TestCase):
    def test_fold_and_refusals(self):
        self.assertEqual(cli._fold_key("Dispatch-ABC:facet:Topic"),
                         "dispatch-abc:facet:topic")
        for bad in ("dispatch ab", "ключ", "x" * 65, "1abc", ""):
            with self.assertRaises(cli.BonjourError, msg=bad):
                cli._fold_key(bad)

    def test_service_write_persists_folded_key(self):
        import json, tempfile
        state = tempfile.mkdtemp()
        cli._transport[0] = lambda path, body: {"status": "refused"}
        try:
            cli._service_write(CONFIG, SEED, None, "/api/dispatch/assign",
                               {"request_key": "Dispatch-AB", "board":
                                "Babb-Work"}, state)
            lines = [json.loads(l) for l in
                     open(pathlib.Path(state) / "intents.jsonl")]
            self.assertTrue(all(l["request_key"] == "dispatch-ab"
                                and l["board"] == "babb-work"
                                for l in lines))
            with self.assertRaises(cli.BonjourError):
                cli._service_write(CONFIG, SEED, None, "/api/dispatch/assign",
                                   {"request_key": "bad key", "board": "b"},
                                   state)
            self.assertEqual(len(open(pathlib.Path(state)
                                      / "intents.jsonl").readlines()),
                             len(lines))  # refusal persisted nothing
        finally:
            cli._transport[0] = None


class PlanedEnvelopeGuard(unittest.TestCase):
    def _run(self, mutate):
        import json, tempfile
        state = tempfile.mkdtemp()
        sent = []
        good = cli._envelope(CONFIG, None, "babb-work", "dispatch",
                             "bridge/dispatch-assign/1", {"service":
                             "dispatch"}, {"kind": "act", "data": {
                                 "bridge": {}}}, "dispatch-ab")
        env = mutate(copy.deepcopy(good))

        def transport(path, body):
            sent.append(body)
            return {"status": "planned", "envelope": env}
        cli._transport[0] = transport
        try:
            with self.assertRaises(cli.SigningRefused):
                cli._service_write(CONFIG, SEED, None, "/api/dispatch/assign",
                                   {"request_key": "dispatch-ab",
                                    "board": "babb-work"}, state)
        finally:
            cli._transport[0] = None
        self.assertTrue(all("identity" not in b for b in sent))
        with open(pathlib.Path(state) / "intents.jsonl") as f:
            self.assertEqual(json.loads(f.readlines()[-1])["status"],
                             "refused-unsigned")

    def test_refuses_mismatches_and_reveal_bridge(self):
        def key(e): e["request_key"] = "other-key"; return e
        def board(e): e["board"] = "else"; return e
        def princ(e): e["principal"] = "stranger"; return e
        def noncanon(e): e["board"] = "Babb-Work"; return e
        def reveal(e):
            e["bridge"] = {"id": viewer.REVEAL_BRIDGE_ID}; return e
        def reveal_act(e):
            e["act"]["data"]["bridge"]["reveal"] = {"route": "cas-read"}
            return e
        for m in (key, board, princ, noncanon, reveal, reveal_act):
            self._run(m)


if __name__ == "__main__":
    unittest.main()
