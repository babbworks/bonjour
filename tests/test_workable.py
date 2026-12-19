import copy
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import unittest
from bonjour import facets, security

ROOT = Path(__file__).resolve().parents[1]

class SignedSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'secure'
        security.init_key(self.path)
        self.now = dt.datetime(2026, 12, 19, tzinfo=dt.timezone.utc)
        self.token = security.issue(self.path, 'operator:morgen', 'babb', 'codex', now=self.now)

    def tearDown(self): self.tmp.cleanup()

    def test_verified_signature_is_not_provider_authority(self):
        claims = security.verify(self.path, self.token, now=self.now)
        self.assertEqual(claims['os_uid'], os.getuid())
        self.assertEqual(claims['agent'], 'codex')
        self.assertIsNone(claims['scope_pin'])
        self.assertNotIn('grant', claims)

    def test_tampering_expiration_and_revoke(self):
        forged = copy.deepcopy(self.token)
        forged['claims']['operator'] = 'operator:other'
        with self.assertRaisesRegex(ValueError, 'signature'): security.verify(self.path, forged, now=self.now)
        with self.assertRaisesRegex(ValueError, 'expired'): security.verify(self.path, self.token, now=self.now + dt.timedelta(hours=1))
        # Revoke checks actual clock; issue a currently valid session for this check.
        current = security.issue(self.path, 'operator:morgen', 'babb')
        security.revoke(self.path, current)
        with self.assertRaisesRegex(ValueError, 'revoked'): security.verify(self.path, current)

    def test_permissions_and_agent_allowlist(self):
        with self.assertRaisesRegex(ValueError, 'agent'): security.issue(self.path, 'operator:morgen', 'babb', 'unknown')
        os.chmod(self.path / 'session-signing.key', 0o644)
        with self.assertRaisesRegex(ValueError, 'permissions'): security.verify(self.path, self.token, now=self.now)

class FacetTests(unittest.TestCase):
    def setUp(self): self.v = json.loads((ROOT / 'configs/babb/facets-v1.json').read_text())

    def test_seed_and_narrowing(self):
        facets.validate_vocabulary(self.v)
        child = copy.deepcopy(self.v)
        child['facets']['topic']['values'] = ['stream']
        facets.validate_vocabulary(child, self.v)
        child['facets']['topic']['values'].append('undeclared')
        with self.assertRaisesRegex(ValueError, 'narrow'): facets.validate_vocabulary(child, self.v)

    def test_partial_preserves_capture_and_undeclared_refuses(self):
        entries = [{'kind': 'topic', 'value': 'bonjour', 'assertor': 'operator:morgen'},
                   {'kind': 'topic', 'value': 'not-declared', 'assertor': 'operator:morgen'}]
        receipt = facets.plan(self.v, entries, 'accepted_record_only')
        self.assertEqual(receipt['status'], 'partial')
        self.assertEqual(receipt['capture'], 'accepted_record_only')
        self.assertEqual([r['status'] for r in receipt['facets']], ['unmapped', 'refused'])
        self.assertEqual(facets.plan(self.v, entries, 'refused')['facets'][0]['status'], 'not_attempted')

if __name__ == '__main__': unittest.main()

class CLITests(unittest.TestCase):
    def test_restart_and_revocation(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as d:
            cmd = [sys.executable, '-m', 'bonjour.cli', '--state', str(Path(d) / 'state')]
            def run(*args):
                return subprocess.run(cmd + list(args), text=True, capture_output=True)
            self.assertEqual(run('init', '--operator', 'operator:example').returncode, 0)
            self.assertNotEqual(run('session-start', '--operator', 'operator:other', '--stance', 'example').returncode, 0)
            self.assertEqual(run('session-start', '--operator', 'operator:example', '--stance', 'example', '--agent', 'muse').returncode, 0)
            who = run('whoami')
            self.assertEqual(who.returncode, 0)
            self.assertEqual(json.loads(who.stdout)['claims']['agent'], 'muse')
            self.assertEqual(run('session-revoke').returncode, 0)
            self.assertNotEqual(run('whoami').returncode, 0)
            self.assertEqual(json.loads(run('health').stdout)['live_operations'], 'disabled')

class FrameTests(unittest.TestCase):
    def test_pinned_frame_and_rejections(self):
        path = ROOT / 'configs/babb/facets-v1.json'
        pin = facets.digest(path)
        v = facets.load_pinned(path, pin)
        frame = {'format': 'bonjour.frame/v1', 'atomic': False,
                 'capture': {'request_id': 'test', 'original_base64': 'V2h5Pw==', 'sensitivity': 'private'},
                 'facets': [{'kind': 'topic', 'value': 'missing', 'assertor': 'operator:morgen'}],
                 'sector_profile': {'vocabulary_id': v['id'], 'vocabulary_version': v['version'], 'vocabulary_hash': pin}}
        raw = json.dumps(frame).encode()
        decoded = facets.decode_frame(raw, v, v['id'], v['version'], pin, path)
        self.assertEqual(facets.plan(v, decoded['facets'], 'accepted_record_only')['facets'][0]['status'], 'refused')
        with self.assertRaisesRegex(ValueError, 'pin mismatch'):
            facets.decode_frame(raw, v, v['id'], v['version'], 'sha256:' + '0'*64, path)
        frame['facets'].append({'kind': 'sensitivity', 'value': 'public', 'assertor': 'operator:morgen'})
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            facets.decode_frame(json.dumps(frame).encode(), v, v['id'], v['version'], pin, path)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            facets.decode_frame(b'{"format":"x","format":"y"}', v, v['id'], v['version'], pin, path)
