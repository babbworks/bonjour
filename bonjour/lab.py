"""Offline identity and registry lab. No authentication or effects are implemented."""
import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
import sys


def now():
    return dt.datetime.now(dt.timezone.utc)


def parse_time(value):
    parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('timestamp must include timezone')
    return parsed


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def validate_config(config):
    if not isinstance(config.get('primary_operator'), str) or not config['primary_operator']:
        raise ValueError('primary_operator required')
    if not isinstance(config.get('stances'), list) or not config['stances']:
        raise ValueError('stances required')
    if len(set(config['stances'])) != len(config['stances']):
        raise ValueError('duplicate stance')
    if config.get('session_minutes', 0) <= 0:
        raise ValueError('positive session_minutes required')
    if 'profile' in config:
        raise ValueError('bare profile is forbidden; use sector_profile or operator_stance explicitly')
    return config


def session(config, state, at=None):
    at = at or now()
    if not state or parse_time(state['expires_at']) <= at:
        raise ValueError('session missing or expired; select a stance again')
    if state['operator'] != config['primary_operator'] or state['operator_stance'] not in config['stances']:
        raise ValueError('session no longer matches configuration')
    return state


def switch(config, stance, at=None):
    if stance not in config['stances']:
        raise ValueError('unknown stance')
    at = at or now()
    return {'operator': config['primary_operator'], 'operator_stance': stance,
            'expires_at': (at + dt.timedelta(minutes=config['session_minutes'])).isoformat(), 'scope_pin': None}


def pin(config, state, scope, at=None):
    current = dict(session(config, state, at))
    if not isinstance(scope, str) or not scope.strip():
        raise ValueError('scope required')
    current['scope_pin'] = scope
    return current


def identity(config, state, agent=None, claimant=None, recorder=None, at=None):
    current = session(config, state, at)
    # Labels are deliberately not proofs, grants, or substitutions for each other.
    return {'principal': None, 'operator': current['operator'], 'agent': agent,
            'claimant': claimant, 'recorder': recorder, 'operator_stance': current['operator_stance'],
            'scope_pin': current['scope_pin'], 'expires_at': current['expires_at'],
            'authentication': 'unverified', 'authorization': 'not_evaluated'}


def registry(path, at=None):
    at = at or now()
    manifest_path = Path(path).resolve()
    manifest = read(manifest_path)
    if manifest.get('schema_id') != 'bonjour.registry/v1' or manifest.get('schema_version') != 1:
        raise ValueError('unsupported registry schema')
    if not isinstance(manifest.get('entries'), list) or not manifest['entries']:
        raise ValueError('registry entries required')
    records = []
    seen = set()
    for entry in manifest['entries']:
        if not all(isinstance(entry.get(k), str) and entry[k] for k in ('id', 'version', 'file', 'digest', 'valid_until', 'status')):
            raise ValueError('invalid registry entry')
        if entry['id'] in seen:
            raise ValueError('duplicate registry id')
        seen.add(entry['id'])
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', entry['digest']):
            raise ValueError('invalid tagged digest')
        if entry['status'] not in ('active', 'deprecated', 'withdrawn'):
            raise ValueError('unknown registry status')
        relative = Path(entry['file'])
        target = (manifest_path.parent / relative).resolve()
        if relative.is_absolute() or not target.is_relative_to(manifest_path.parent):
            raise ValueError('registry entry outside registry directory')
        data = target.read_bytes()
        digest = 'sha256:' + hashlib.sha256(data).hexdigest()
        description = json.loads(data)
        problems = []
        if digest != entry['digest']:
            problems.append('hash_mismatch')
        if description.get('id') != entry['id'] or description.get('version') != entry['version']:
            problems.append('identity_mismatch')
        if parse_time(entry['valid_until']) <= at:
            problems.append('stale')
        if entry['status'] != 'active':
            problems.append(entry['status'])
        records.append({'id': entry['id'], 'version': entry['version'], 'digest': digest,
                        'problems': problems, 'description': description})
    return records


def describe(records, name):
    matches = [r for r in records if r['id'] == name]
    if len(matches) != 1:
        raise ValueError('registry id missing or ambiguous')
    return matches[0]


def envelope(config, state, records, capability, agent=None):
    ident = identity(config, state, agent=agent)
    record = describe(records, capability)
    if record['problems']:
        raise ValueError('registry verification failed: ' + ', '.join(record['problems']))
    if capability != 'assemble.describe':
        raise ValueError('only assemble.describe is supported in this offline lab')
    return {'schema_id': 'bonjour.invoke-envelope/v1', 'request': {'operation': capability, 'mode': 'dry_run'},
            'identity': ident, 'scope': {'pin': ident['scope_pin'], 'authority': 'none'},
            'capability': {'id': record['id'], 'version': record['version'], 'digest': record['digest']},
            'data': {'kernel_checked': {}, 'bridge_envelope': {'public_metadata': {}, 'restricted_references': [], 'payload': None}, 'provenance_policy': {}},
            'sensitivity': {'classification': 'synthetic', 'policy': 'no_real_data', 'unknown': 'deny'},
            'receipt': {'outcome': 'prepared', 'steps': [{'name': 'registry_verify', 'status': 'passed'},
                        {'name': 'provider_describe', 'status': 'not_attempted'}],
                        'record_outcome': 'not_attempted', 'external_effect': 'not_attempted',
                        'gaps': ['no authentication', 'no authorization', 'no provider call']}}


def main(argv=None):
    p = argparse.ArgumentParser(prog='bonjour')
    p.add_argument('--config', default='examples/config.json')
    p.add_argument('--state', default='.bonjour-lab/session.json')
    p.add_argument('--registry', default='examples/registry/manifest.json')
    sub = p.add_subparsers(dest='command', required=True)
    who = sub.add_parser('whoami'); who.add_argument('--agent'); who.add_argument('--claimant'); who.add_argument('--recorder')
    stance = sub.add_parser('stance').add_subparsers(dest='action', required=True)
    stance.add_parser('list'); s = stance.add_parser('switch'); s.add_argument('name')
    scope = sub.add_parser('scope').add_subparsers(dest='action', required=True)
    s = scope.add_parser('pin'); s.add_argument('name'); scope.add_parser('show'); scope.add_parser('clear')
    reg = sub.add_parser('registry').add_subparsers(dest='action', required=True)
    reg.add_parser('list'); s = reg.add_parser('describe'); s.add_argument('id'); reg.add_parser('verify')
    inv = sub.add_parser('invoke'); inv.add_argument('id'); inv.add_argument('--dry-run', action='store_true', required=True); inv.add_argument('--agent')
    a = p.parse_args(argv)
    try:
        config = validate_config(read(a.config))
        state = read(a.state) if Path(a.state).exists() else None
        if a.command == 'stance':
            if a.action == 'list': result = {'stances': config['stances']}
            else:
                result = switch(config, a.name); write(a.state, result)
        elif a.command == 'whoami': result = identity(config, state, a.agent, a.claimant, a.recorder)
        elif a.command == 'scope':
            current = session(config, state)
            if a.action == 'pin': current = pin(config, current, a.name); write(a.state, current)
            if a.action == 'clear': current = dict(current, scope_pin=None); write(a.state, current)
            result = {'scope_pin': current['scope_pin'], 'authority': 'none'}
        elif a.command == 'registry':
            records = registry(a.registry)
            if a.action == 'describe': result = describe(records, a.id)
            else: result = [{k: r[k] for k in ('id', 'version', 'digest', 'problems')} for r in records]
            if a.action == 'verify' and any(r['problems'] for r in records):
                print(json.dumps(result, indent=2)); return 1
        else: result = envelope(config, state, registry(a.registry), a.id, a.agent)
        print(json.dumps(result, indent=2)); return 0
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr); return 1

if __name__ == '__main__':
    sys.exit(main())
