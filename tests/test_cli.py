"""Standalone Bonjour: signed envelopes, no provider imports."""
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

from bonjour import cli, identity as bi  # noqa: E402


class Standalone(unittest.TestCase):
    def test_no_provider_imports(self):
        for path in (ROOT / "src/bonjour").glob("*.py"):
            text = path.read_text()
            for forbidden in ("gen2_adapter", "writer_boundary",
                              "questions_service", "logger_service",
                              "registry_service", "provision_service"):
                self.assertNotIn(forbidden, text, path)

    def test_signed_capture_over_transport(self):
        state = tempfile.mkdtemp()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["--state", state, "init"]), 0)
        init = json.loads(out.getvalue())
        seen = []

        def transport(path, body):
            seen.append((path, body))
            if path == "/api/writer/submit":
                env = body["envelope"]
                verdict = bi.verify_claim(
                    env, {init["operator"]: init["public_key"]},
                    int(time.time()))
                self.assertEqual(verdict["status"], "verified")
                return {"status": "accepted",
                        "act_digest": "sha256:" + "a" * 64,
                        "authentication": verdict}
            return {"ok": True}

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(
                ["--state", state, "--agent", "muse", "questions",
                 "capture", "Standalone?", "--topic", "bonjour"],
                transport=transport)
        self.assertEqual(code, 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(len(seen), 4)  # capture + 3 facet assertions
        self.assertEqual(result["capture"]["authentication"]["agent"],
                         "muse")


if __name__ == "__main__":
    unittest.main()


class Hardening(unittest.TestCase):
    def test_keystore_wrong_passphrase_fails(self):
        from bonjour import keystore
        record = keystore.encrypt_seed(b"x" * 32, "correct horse")
        self.assertEqual(keystore.decrypt_seed(record, "correct horse"),
                         b"x" * 32)
        with self.assertRaises(ValueError):
            keystore.decrypt_seed(record, "wrong")

    def test_delegation_and_manifest(self):
        state = tempfile.mkdtemp()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["--state", state, "init"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["--state", state, "delegate", "issue", "muse"])
        token = json.loads(out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["--state", state, "delegate", "verify",
                      "--token", json.dumps(token)])
        self.assertTrue(json.loads(out.getvalue())["valid"])
        token["agent"] = "codex"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["--state", state, "delegate", "verify",
                      "--token", json.dumps(token)])
        self.assertFalse(json.loads(out.getvalue())["valid"])
