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
    PATH = "/api/dispatch/assign"
    DIGEST = "sha256:" + "ab" * 32

    def _plan(self, path=None, body=None):
        from tests.test_dispatch import plan_envelope
        path = path or self.PATH
        body = body or {"request_key": "dispatch-ab", "board": "babb-work",
                        "capture_digest": self.DIGEST, "agent": "claude",
                        "principal": "morgen",
                        "sensitivity": "private"}
        return path, body, plan_envelope(path, body, "morgen",
                                         cli.PLAN_CONTRACT[path]["service"])

    def _run(self, mutate, path=None, body=None):
        import json, tempfile
        path, body, env = self._plan(path, body)
        env = mutate(copy.deepcopy(env))
        state = tempfile.mkdtemp()
        sent = []

        def transport(p, b):
            sent.append(b)
            return {"status": "planned", "envelope": env}
        cli._transport[0] = transport
        try:
            with self.assertRaises(cli.SigningRefused):
                cli._service_write(CONFIG, SEED, None, path, dict(body),
                                   state)
        finally:
            cli._transport[0] = None
        self.assertTrue(all("identity" not in b for b in sent))
        with open(pathlib.Path(state) / "intents.jsonl") as f:
            self.assertEqual(json.loads(f.readlines()[-1])["status"],
                             "refused-unsigned")

    def test_header_mismatches(self):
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

    def test_unknown_bridge_and_service_refused(self):
        def bridge(e): e["bridge"] = {"id": "bridge/other-thing/1"}; return e
        def wrong_path_bridge(e):
            e["bridge"] = {"id": "bridge/returns-submit/1"}; return e
        def service(e): e["scope_pin"]["service"] = "writer"; return e
        for m in (bridge, wrong_path_bridge, service):
            self._run(m)

    def test_act_content_must_match_request(self):
        def cites(e): e["act"]["cites"] = ["cd" * 32]; return e
        def agent(e): e["act"]["for"] = "codex"; return e
        def kind(e): e["act"]["k"] = "join"; return e
        def so(e): e["act"]["s"] = "stranger"; return e
        def src(e): e["act"]["src"] = "assemble-return"; return e
        def extra_bucket(e):
            e["act"]["data"]["bridge"]["note"] = {}; return e
        def kernel(e): e["act"]["data"]["kernel"] = {"x": 1}; return e
        def extra_key(e): e["act"]["extra"] = 1; return e
        def coord(e): e["act"]["c"] = 42; return e
        def op(e):
            e["act"]["data"]["bridge"]["assemble"]["operation"] = "x"
            return e
        def env_key(e): e["surprise"] = 1; return e
        def sens(e): e["facets"] = {"sensitivity": "public"}; return e
        def sens_missing(e): e["facets"] = {}; return e
        def svc_facet(e):
            e["facets"] = {"sensitivity": "private", "service": "writer"}
            return e
        def bridge_extra(e): e["bridge"]["x"] = 1; return e
        def pin_extra(e): e["scope_pin"]["x"] = 1; return e
        def material(e):
            e["material"] = [{"digest": "sha256:" + "11" * 32}]; return e
        def facet_name(e): e["facets"] = {"owner": "x"}; return e
        for m in (cites, agent, kind, so, src, extra_bucket, kernel,
                  extra_key, coord, op, env_key, sens, facet_name,
                  sens_missing, svc_facet, bridge_extra, pin_extra,
                  material):
            self._run(m)

    def test_review_paths_refuse_injected_src_and_for(self):
        body = {"request_key": "rev-1", "board": "babb-work",
                "return_digest": self.DIGEST, "reason": "ok",
                "review_digest": self.DIGEST}
        for path in ("/api/review/accept", "/api/review/join"):
            def src(e): e["act"]["src"] = "assemble-review"; return e
            def foor(e): e["act"]["for"] = "claude"; return e
            self._run(src, path, body)
            self._run(foor, path, body)

    def test_matching_facets_pass(self):
        path, body, env = self._plan()
        env["facets"] = {"topic": "stream", "service": "dispatch",
                         "sensitivity": "private"}
        body["topic"] = "stream"
        cli._check_planned(CONFIG, None, env, "dispatch-ab", "babb-work",
                           path, body)

    def test_return_text_and_digest(self):
        path = "/api/returns/submit"
        body = {"request_key": "ret-1", "board": "babb-work",
                "dispatch_digest": self.DIGEST, "agent": "claude",
                "text": "x" * 2000}
        cfg_agent = dict(body)

        def tamper(e): e["act"]["m"]["value"] = "sha256:" + "00" * 32; return e
        import json, tempfile
        from tests.test_dispatch import plan_envelope
        env = plan_envelope(path, body, "claude", "returns")
        import hashlib
        env["act"]["m"] = {"type": "digest", "value": "sha256:"
                           + hashlib.sha256(b"x" * 2000).hexdigest()}
        good = {"digest": env["act"]["m"]["value"], "bytes": 2000,
                "media_type": "text/plain;charset=utf-8"}
        env["material"] = [good]
        cli._check_planned(CONFIG, "claude", env, "ret-1", "babb-work",
                           path, body)  # honest large text + material passes
        for bad in ([{**good, "digest": "sha256:" + "22" * 32}],
                    [{**good, "extra": 1}], [{**good, "bytes": 1}],
                    [good, good], [{"digest": good["digest"]}]):
            env["material"] = bad
            with self.assertRaises(cli.SigningRefused):
                cli._check_planned(CONFIG, "claude", env, "ret-1",
                                   "babb-work", path, body)
        del env["material"]
        env["act"]["m"] = {"type": "text", "value": "x" * 2000}
        with self.assertRaises(cli.SigningRefused):  # inline over limit
            cli._check_planned(CONFIG, "claude", env, "ret-1", "babb-work",
                               path, body)
        env["act"]["m"] = {"type": "text", "value": "swapped"}
        body["text"] = "short"
        with self.assertRaises(cli.SigningRefused):
            cli._check_planned(CONFIG, "claude", env, "ret-1", "babb-work",
                               path, body)

    def test_honest_plan_passes(self):
        path, body, env = self._plan()
        cli._check_planned(CONFIG, None, env, "dispatch-ab", "babb-work",
                           path, body)


if __name__ == "__main__":
    unittest.main()
