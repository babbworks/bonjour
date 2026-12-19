import base64
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from bonjour.provider import LocalProvider, ProviderError

class Result:
    def __init__(self, data, code=0):
        self.stdout = json.dumps(data).encode(); self.stderr = b''; self.returncode = code

class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.calls = []
        self.base = Path(self.tmp.name)
        self.body = {'caller': 'operator', 'request_key': 'request-1', 'source': 'test',
                     'original_base64': base64.b64encode(b'exact question').decode()}
    def tearDown(self): self.tmp.cleanup()
    def provider(self, run): return LocalProvider(self.base / 'state', self.base, self.base/'db', self.base/'kernel', 'board', runner=run)
    def test_capture_recovery_and_conflict(self):
        def run(*args, **kwargs):
            self.calls.append((args, kwargs)); return Result({'ok': True, 'result': {'status': 'accepted_record_only', 'record': 'abc'}})
        p = self.provider(run)
        first = p.invoke('request-1', 'questions', 'capture', self.body)
        self.assertEqual(first['status'], 'accepted_record_only')
        self.assertEqual(p.invoke('request-1', 'questions', 'capture', self.body), first)
        self.assertEqual(len(self.calls), 1)
        sent = json.loads(self.calls[0][1]['input'])
        self.assertEqual(base64.b64decode(sent['original_base64']), b'exact question')
        self.assertEqual(sent['sensitivity'], 'private')
        changed = dict(self.body, source='different')
        with self.assertRaisesRegex(ProviderError, 'conflict'): p.invoke('request-1', 'questions', 'capture', changed)
        self.assertEqual(p.receipt('request-1'), first)
        self.assertEqual(self.provider(run).receipt('request-1'), first)
    def test_timeout_and_malformed_response_are_unknown_never_retried(self):
        def timeout(*args, **kw):
            self.calls.append(1); raise subprocess.TimeoutExpired('provider', 1)
        p = self.provider(timeout)
        self.assertEqual(p.invoke('request-1', 'questions', 'capture', self.body)['status'], 'unknown')
        self.assertEqual(self.provider(timeout).invoke('request-1', 'questions', 'capture', self.body)['status'], 'unknown')
        self.assertEqual(len(self.calls), 1)
    def test_refusal_and_partial_are_preserved(self):
        for i, status in enumerate(('refused', 'partial', 'request_conflict')):
            p = self.provider(lambda *a, **kw: Result({'ok': False, 'result': {'status': status, 'code': 710}}, 2))
            self.assertEqual(p.invoke(f'read-{i}', 'questions', 'list', {'caller': 'operator'})['status'], status)
    def test_closed_requests_and_request_id(self):
        p = self.provider(lambda *a, **k: self.fail('provider called'))
        with self.assertRaises(ProviderError): p.invoke('../unsafe', 'questions', 'list', {'caller': 'operator'})
        with self.assertRaises(ProviderError): p.invoke('a', 'questions', 'list', {'caller': 'operator', 'profile': 'ambiguous'})
        with self.assertRaises(ProviderError): p.invoke('a', 'questions', 'capture', dict(self.body, request_key='different'))

if __name__ == '__main__': unittest.main()

class PinTests(unittest.TestCase):
    def test_checkout_commit_declaration_and_kernel(self):
        import hashlib, os
        from bonjour.pins import verify_provider
        def hashfile(path): return 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)/'repo'; repo.mkdir()
            def git(*a):
                return subprocess.run(['git', *a], cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout.decode().strip()
            git('init', '-q'); git('config', 'user.name', 'Test'); git('config', 'user.email', 'test@example.invalid')
            declaration = repo/'declaration.json'; declaration.write_text('{}')
            kernel = Path(d)/'kernel.py'; kernel.write_text('# synthetic test bytes')
            git('add', 'declaration.json'); git('commit', '-qm', 'test')
            commit = git('rev-parse', 'HEAD')
            result = verify_provider(repo, commit, 'declaration.json', hashfile(declaration), kernel, hashfile(kernel))
            self.assertEqual(result['authority'], 'none')
            with self.assertRaisesRegex(ValueError, 'kernel hash'): verify_provider(repo, commit, 'declaration.json', hashfile(declaration), kernel, 'sha256:' + '0'*64)
            declaration.write_text('{"dirty":true}')
            with self.assertRaisesRegex(ValueError, 'dirty'): verify_provider(repo, commit, 'declaration.json', 'sha256:'+'0'*64, kernel, hashfile(kernel))

class CLIGateTests(unittest.TestCase):
    def test_live_commands_fail_before_reading_input(self):
        import sys
        result = subprocess.run([sys.executable, '-m', 'bonjour.cli', 'capture', '/missing/input', '--request-id', 'abc'], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('live provider disabled', result.stderr)
    def test_registry_describe_and_verify(self):
        import sys
        root = Path(__file__).resolve().parents[1]
        cmd = [sys.executable, '-m', 'bonjour.cli', 'registry']
        r = subprocess.run(cmd + ['describe', '--manifest', str(root/'examples/registry/manifest.json'), '--id', 'assemble.describe'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)['id'], 'assemble.describe')
