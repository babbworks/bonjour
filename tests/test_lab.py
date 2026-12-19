import copy
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from bonjour import lab

ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 19, tzinfo=dt.timezone.utc)

class LabTests(unittest.TestCase):
    def setUp(self):
        self.config = lab.validate_config(lab.read(ROOT / 'examples/config.json'))
        self.state = lab.switch(self.config, 'personal', NOW)
        self.registry = ROOT / 'examples/registry/manifest.json'

    def test_identity_labels_do_not_become_principal_or_authority(self):
        who = lab.identity(self.config, self.state, agent='operator:example', claimant='principal:admin', recorder='principal:admin', at=NOW)
        self.assertIsNone(who['principal'])
        self.assertEqual(who['authentication'], 'unverified')
        self.assertEqual(who['authorization'], 'not_evaluated')
        self.assertEqual(who['operator'], self.config['primary_operator'])
        self.assertEqual(who['agent'], 'operator:example')

    def test_pin_grants_nothing_and_switch_clears(self):
        state = lab.pin(self.config, self.state, 'board:any', NOW)
        self.assertEqual(lab.identity(self.config, state, at=NOW)['authorization'], 'not_evaluated')
        self.assertIsNone(lab.switch(self.config, 'organization', NOW)['scope_pin'])

    def test_expiry_and_config_changes_reject_session(self):
        with self.assertRaisesRegex(ValueError, 'expired'):
            lab.session(self.config, self.state, NOW + dt.timedelta(minutes=30))
        changed = dict(self.config, primary_operator='operator:other')
        with self.assertRaisesRegex(ValueError, 'configuration'):
            lab.session(changed, self.state, NOW)

    def test_stale_and_deprecated_not_invokable(self):
        records = lab.registry(self.registry, dt.datetime(2031, 1, 1, tzinfo=dt.timezone.utc))
        self.assertIn('stale', records[0]['problems'])
        with self.assertRaisesRegex(ValueError, 'stale'):
            lab.envelope(self.config, lab.switch(self.config, 'personal'), records, 'assemble.describe')
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); m = lab.read(self.registry); m['entries'][0]['status'] = 'deprecated'
            (d / 'assemble-describe.json').write_bytes((self.registry.parent / 'assemble-describe.json').read_bytes())
            lab.write(d / 'manifest.json', m)
            self.assertIn('deprecated', lab.registry(d / 'manifest.json', NOW)[0]['problems'])

    def test_hash_mismatch_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); m = lab.read(self.registry); m['entries'][0]['digest'] = 'sha256:' + '0' * 64
            (d / 'assemble-describe.json').write_bytes((self.registry.parent / 'assemble-describe.json').read_bytes())
            lab.write(d / 'manifest.json', m)
            records = lab.registry(d / 'manifest.json', NOW)
            self.assertIn('hash_mismatch', records[0]['problems'])
            with self.assertRaisesRegex(ValueError, 'hash_mismatch'):
                lab.envelope(self.config, lab.switch(self.config, 'personal'), records, 'assemble.describe')

    def test_config_separation_and_profile_rule(self):
        babb = lab.validate_config(lab.read(ROOT / 'configs/babb/config.example.json'))
        self.assertNotEqual(babb['primary_operator'], self.config['primary_operator'])
        with self.assertRaisesRegex(ValueError, 'bare profile'):
            lab.validate_config(dict(self.config, profile='ambiguous'))
        lab.validate_config(dict(self.config, sector_profile='illustrative'))
        self.assertNotIn('babb', (ROOT / 'bonjour/lab.py').read_text().lower())

    def test_dry_run_is_honest(self):
        env = lab.envelope(self.config, lab.switch(self.config, 'personal'), lab.registry(self.registry, NOW), 'assemble.describe', agent='agent:demo')
        self.assertEqual(env['scope']['authority'], 'none')
        self.assertEqual(env['receipt']['steps'][1]['status'], 'not_attempted')
        self.assertEqual(env['receipt']['outcome'], 'prepared')
        self.assertIsNone(env['data']['bridge_envelope']['payload'])
        with self.assertRaises(ValueError):
            lab.envelope(self.config, lab.switch(self.config, 'personal'), lab.registry(self.registry, NOW), 'other.operation')

if __name__ == '__main__': unittest.main()
