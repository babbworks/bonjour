"""new, who, name and send. The send tests run the real Stream Writer:
set STREAM_REPO to a Stream checkout, or they are skipped."""
import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

from bonjour import cli, identity as bi  # noqa: E402

STREAM = os.environ.get("STREAM_REPO")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.state = str(self.tmp / "state")

    def run_cli(self, *argv, transport=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--state", self.state, *argv],
                            transport=transport)
        return code, json.loads(out.getvalue())


class Offline(Base):
    """No init, no key, no provider."""

    def test_new_who_and_name(self):
        code, made = self.run_cli("new", "person", "Ann", "R")
        self.assertEqual((code, made["name"]), (0, "Ann R"))
        code, found = self.run_cli("who", made["code"].lower())
        self.assertEqual(found["matches"][0]["id"], made["id"])
        code, named = self.run_cli("name", made["number"], "Ann", "Ray")
        self.assertEqual((code, named["name"], named["id"]),
                         (0, "Ann Ray", made["id"]))

    def test_same(self):
        _, a = self.run_cli("new", "person", "Ann")
        _, b = self.run_cli("new", "person", "Ann", "R")
        code, kept = self.run_cli("same", a["number"], b["number"])
        self.assertEqual((code, kept["id"], kept["also"]),
                         (0, a["id"], [b["code"]]))

    def test_unnamed(self):
        code, made = self.run_cli("new", "customer")
        self.assertEqual((code, made["name"]), (0, ""))

    def test_mistakes_are_answered_not_thrown(self):
        for argv in (("new", "big client"), ("name", "nobody", "Bo")):
            code, out = self.run_cli(*argv)
            self.assertEqual(code, 1, argv)
            self.assertIn("error", out)

    def test_send_before_init_says_what_to_run(self):
        self.run_cli("new", "person")
        code, out = self.run_cli("send")
        self.assertEqual(code, 1)
        self.assertIn("bonjour init", out["error"])


class BadReceipts(Base):
    """A later record cites the digest, and is signed: check it first."""

    def answer(self, digest):
        return lambda path, body: {"status": "accepted",
                                   "act_digest": digest}

    def test_a_malformed_digest_is_not_recorded(self):
        self.run_cli("init")
        self.run_cli("new", "person")
        for bad in (None, 7, "", "sha256:00", "sha256:" + "g" * 64,
                    "sha256:" + "a" * 64 + "\n"):
            code, out = self.run_cli("send", transport=self.answer(bad))
            self.assertEqual((code, out["sent"], out["waiting"]), (1, [], 1),
                             repr(bad))

    def test_one_digest_cannot_stand_for_two_records(self):
        self.run_cli("init")
        self.run_cli("new", "person")
        self.run_cli("new", "person")
        code, out = self.run_cli(
            "send", transport=self.answer("sha256:" + "a" * 64))
        self.assertEqual((code, len(out["sent"]), out["waiting"]), (1, 1, 1))


    def test_capture_signs_nothing_citing_a_bad_digest(self):
        self.run_cli("init")
        for bad in (None, 7, "sha256:00"):
            calls = []

            def answer(path, body):
                calls.append(path)
                return {"status": "accepted", "act_digest": bad}

            code, out = self.run_cli("questions", "capture", "Why?",
                                     transport=answer)
            self.assertEqual((out["status"], out["facets"], len(calls)),
                             ("partial", [], 1), repr(bad))


class Unreachable(Base):
    def test_everything_stays_waiting(self):
        self.run_cli("init")
        self.run_cli("new", "person")
        self.run_cli("new", "person")

        def down(path, body):
            raise cli.BonjourError("provider unreachable")

        code, out = self.run_cli("send", transport=down)
        self.assertEqual((code, out["sent"], out["waiting"]), (1, [], 2))
        self.assertIn("unreachable", out["problems"][0])


@unittest.skipUnless(STREAM, "STREAM_REPO not set")
class Sending(Base):
    def setUp(self):
        super().setUp()
        sys.path.insert(0, str(pathlib.Path(STREAM) / "kernel/v0.1c/app"))
        import gen2_adapter
        import provision_service
        import writer_boundary
        import writer_service
        self.run_cli("init")
        seed = (pathlib.Path(self.state) / "operator.key").read_bytes()
        self.writer = writer_boundary.Writer(
            self.tmp / "writer", gen2_adapter.judge,
            canonicalize=gen2_adapter.canonical_act,
            trusted_identity_keys={"morgen": bi.public_key_hex(seed)})
        provision_service.provision(self.writer, board="babb-work",
                                    owner="morgen", agents=(),
                                    template="plain")
        self.opening = len(self.writer.board("babb-work").acts())
        self.wire = lambda path, body: writer_service.dispatch(
            self.writer, path, body)

    def records(self):
        return self.writer.board("babb-work").acts()[self.opening:]

    def send(self, transport=None):
        return self.run_cli("send", transport=transport or self.wire)

    def test_births_and_names_arrive_signed_and_ids_hold(self):
        _, ann = self.run_cli("new", "person", "Ann")
        _, blank = self.run_cli("new", "customer")
        self.run_cli("name", ann["number"], "Ann R")
        code, out = self.send()
        self.assertEqual((code, out["waiting"], out["problems"]), (0, 0, []))
        acts = [r["envelope"]["act"] for r in self.records()]
        self.assertEqual([a["c"] for a in acts], [2, 2, 3])
        self.assertEqual(acts[0]["m"]["value"], "Ann")
        self.assertEqual(acts[1]["m"]["value"], blank["number"])
        for r in self.records():
            self.assertEqual(r["identity_verification"]["status"], "verified")
        self.assertEqual(acts[2]["cites"],
                         [self.records()[0]["act_digest"].split(":")[1]])
        from bonjour import ids
        self.assertEqual(ids.id_of(acts[0]["data"]["kernel"]["birth"]),
                         ann["id"])

    def test_same_arrives_citing_both_births(self):
        _, a = self.run_cli("new", "person", "Ann")
        _, b = self.run_cli("new", "person", "Ann")
        self.run_cli("same", a["number"], b["number"])
        code, out = self.send()
        self.assertEqual((code, out["problems"]), (0, []))
        last = self.records()[-1]["envelope"]["act"]
        self.assertEqual(last["c"], 10)
        self.assertEqual(last["cites"], [
            r["act_digest"].split(":")[1] for r in self.records()[:2]])
        self.assertEqual(last["data"]["kernel"]["same"]["into"], a["id"])

    def test_another_provider_still_gets_everything(self):
        self.run_cli("new", "person", "Ann")

        def elsewhere(path, body):
            return {"status": "accepted", "act_digest": "sha256:" + "0" * 64}

        self.send(elsewhere)
        self.run_cli("connect", "station", "--provider-url",
                     "http://127.0.0.1:1")
        code, out = self.send()
        self.assertEqual((code, len(out["sent"])), (0, 1))
        self.assertEqual(len(self.records()), 1)

    def test_sending_twice_adds_nothing(self):
        self.run_cli("new", "person", "Ann")
        self.send()
        code, out = self.send()
        self.assertEqual((code, out["sent"]), (0, []))
        self.assertEqual(len(self.records()), 1)

    def test_lost_reply_is_safe_to_send_again(self):
        _, ann = self.run_cli("new", "person", "Ann")

        def lose(path, body):
            self.wire(path, body)
            raise cli.BonjourError("reply lost")

        code, out = self.send(lose)
        self.assertEqual((code, out["waiting"]), (1, 1))
        code, out = self.send()
        self.assertEqual((code, out["waiting"]), (0, 0))
        self.assertEqual(len(self.records()), 1)

    def test_going_back_to_an_earlier_name_is_kept(self):
        _, ann = self.run_cli("new", "person", "Ann")
        for name in ("Bo", "Cy", "Bo"):
            self.run_cli("name", ann["number"], name)
        code, out = self.send()
        self.assertEqual((code, out["problems"]), (0, []))
        self.assertEqual(self.records()[-1]["envelope"]["act"]["m"]["value"],
                         "Bo")
        self.assertEqual(len(self.records()), 4)


if __name__ == "__main__":
    unittest.main()
