"""Workable-v1 candidate: signed-session development commands and health only."""
import argparse
import json
import os
from pathlib import Path
import sys
from . import security, lab
from .provider import LocalProvider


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
    init = sub.add_parser('init'); init.add_argument('--operator', required=True)
    start = sub.add_parser('session-start')
    start.add_argument('--operator', required=True); start.add_argument('--stance', required=True)
    start.add_argument('--agent', choices=['claude', 'codex', 'muse'])
    sub.add_parser('whoami'); sub.add_parser('session-revoke'); sub.add_parser('health')
    receive = sub.add_parser('receipt'); receive.add_argument('request_id')
    reg = sub.add_parser('registry'); reg.add_argument('action', choices=['list', 'verify', 'describe']); reg.add_argument('--manifest', required=True); reg.add_argument('--id')
    sub.add_parser('verify')
    capture = sub.add_parser('capture'); capture.add_argument('file'); capture.add_argument('--request-id', required=True)
    sub.add_parser('list')
    read = sub.add_parser('read'); read.add_argument('record')
    logger = sub.add_parser('logger'); logger.add_argument('file'); logger.add_argument('--request-id', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'init':
            if not args.operator.strip(): raise ValueError('operator required')
            security.init_key(args.state)
            config_path = security.private_directory(args.state) / 'identity.json'
            fd = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, 'w') as out: json.dump({'operator': args.operator, 'os_uid': os.getuid()}, out)
            result = {'state': 'initialized', 'authentication': 'local-os-user-and-key', 'provider': 'unavailable'}
        elif args.command == 'session-start':
            config_path = security.private_directory(args.state) / 'identity.json'
            fd = os.open(config_path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd) as source:
                info = os.fstat(source.fileno())
                if info.st_uid != os.getuid() or info.st_mode & 0o077: raise ValueError('unsafe identity configuration')
                identity = json.load(source)
            if set(identity) != {'operator', 'os_uid'} or identity['os_uid'] != os.getuid() or identity['operator'] != args.operator:
                raise ValueError('operator does not match configured OS-user identity')
            token = security.issue(args.state, args.operator, args.stance, args.agent)
            save_token(args.state, token)
            result = {'session': 'issued', 'claims': token['claims'], 'provider_authorization': 'not_evaluated'}
        elif args.command == 'whoami':
            result = {'claims': security.verify(args.state, read_token(args.state)), 'provider_authorization': 'not_evaluated',
                      'agent_identity_proof': 'not_implemented'}
        elif args.command == 'session-revoke':
            security.revoke(args.state, read_token(args.state)); result = {'session': 'revoked'}
        elif args.command == 'receipt':
            result = LocalProvider(args.state, '.', '', '', '').receipt(args.request_id)
        elif args.command == 'registry':
            records = lab.registry(args.manifest)
            if args.action == 'describe':
                if not args.id: raise ValueError('registry describe requires --id')
                result = lab.describe(records, args.id)
            else:
                result = [{k: r[k] for k in ('id', 'version', 'digest', 'problems')} for r in records]
                if args.action == 'verify' and any(r['problems'] for r in records):
                    print(json.dumps(result, indent=2)); return 1
        elif args.command in ('capture', 'list', 'read', 'logger'):
            raise ValueError('live provider disabled pending Assemble re-pin and verified board authority')
        else:
            result = {'status': 'blocked', 'provider': 'unavailable', 'reason': 'no qualified real-data provider or verified authority',
                      'stream_pin': 'f43a4b4ca72077f70c79d09838e2fc431224122d', 'live_operations': 'disabled'}
        print(json.dumps(result, indent=2)); return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr); return 1

if __name__ == '__main__':
    sys.exit(main())
