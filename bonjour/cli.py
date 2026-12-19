"""Workable-v1 candidate: signed-session development commands and health only."""
import argparse
import json
import os
from pathlib import Path
import sys
from . import security


def save_token(directory, token):
    path = security.private_directory(directory) / 'session.json'
    temporary = path.with_name('session.' + os.urandom(12).hex() + '.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'w') as out:
            json.dump(token, out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists(): temporary.unlink()


def read_token(directory):
    path = security.private_directory(directory) / 'session.json'
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as src:
        info = os.fstat(src.fileno())
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('unsafe session permissions')
        return json.load(src)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='bonjour', description='Work in progress; no live provider is enabled')
    parser.add_argument('--state', default=str(Path.home() / '.local/state/bonjour'))
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('init')
    start = sub.add_parser('session-start')
    start.add_argument('--operator', required=True); start.add_argument('--stance', required=True)
    start.add_argument('--agent', choices=['claude', 'codex', 'muse'])
    sub.add_parser('whoami'); sub.add_parser('session-revoke'); sub.add_parser('health')
    args = parser.parse_args(argv)
    try:
        if args.command == 'init':
            security.init_key(args.state)
            result = {'state': 'initialized', 'authentication': 'local-os-user-and-key', 'provider': 'unavailable'}
        elif args.command == 'session-start':
            token = security.issue(args.state, args.operator, args.stance, args.agent)
            save_token(args.state, token)
            result = {'session': 'issued', 'claims': token['claims'], 'provider_authorization': 'not_evaluated'}
        elif args.command == 'whoami':
            result = {'claims': security.verify(args.state, read_token(args.state)), 'provider_authorization': 'not_evaluated',
                      'agent_identity_proof': 'not_implemented'}
        elif args.command == 'session-revoke':
            security.revoke(args.state, read_token(args.state)); result = {'session': 'revoked'}
        else:
            result = {'status': 'blocked', 'provider': 'unavailable', 'reason': 'no qualified real-data provider or verified authority',
                      'stream_pin': 'ddc065509a083446414c2e104a5d0e4613fac172', 'live_operations': 'disabled'}
        print(json.dumps(result, indent=2)); return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr); return 1

if __name__ == '__main__':
    sys.exit(main())
