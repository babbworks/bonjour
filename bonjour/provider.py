"""Subprocess adapter for the observed Assemble JSON CLI, not a provider authority.

Caller must independently establish provider version, policy, board and authorization.
This adapter intentionally does not automatically retry an uncertain request.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from .security import private_directory


class ProviderError(ValueError):
    pass


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def atomic(path, data):
    tmp = path.with_name('.' + path.name + '.' + os.urandom(8).hex())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data); out.flush(); os.fsync(out.fileno())
        os.replace(tmp, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
    finally:
        if tmp.exists(): tmp.unlink()


def read_private(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as src:
        s = os.fstat(src.fileno())
        if s.st_uid != os.getuid() or s.st_mode & 0o077: raise ProviderError('unsafe queue file')
        return json.load(src)


def check_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}', value):
        raise ProviderError('invalid request id')
    return value


def validate_request(service, operation, data):
    if service not in ('questions', 'logger') or operation not in ('describe', 'capture', 'list', 'inspect'):
        raise ProviderError('unsupported operation')
    required = {'describe': set(), 'capture': {'caller', 'request_key', 'source', 'original_base64'},
                'list': {'caller'}, 'inspect': {'caller', 'record'}}[operation]
    optional = {'sensitivity', 'rights', 'target_owner', 'ingress'} if operation == 'capture' else set()
    if not isinstance(data, dict) or not required <= set(data) or set(data) - required - optional:
        raise ProviderError('missing or undeclared request fields')
    if operation == 'capture':
        import base64, binascii
        check_id(data['request_key'])
        try:
            body = base64.b64decode(data['original_base64'], validate=True)
            if not body or len(body) > 1048576 or base64.b64encode(body).decode('ascii') != data['original_base64']:
                raise ValueError()
        except (ValueError, TypeError, binascii.Error) as exc:
            raise ProviderError('invalid original bytes') from exc
        if 'ingress' in data and data['ingress'] is not None:
            ingress = data['ingress']
            required_ingress = {'claimant', 'recorder', 'operator_stance', 'sector_profile', 'scope_pin'}
            optional_ingress = {'authenticated_principal', 'authentication_evidence'}
            if not isinstance(ingress, dict) or not required_ingress <= set(ingress) or set(ingress) - required_ingress - optional_ingress:
                raise ProviderError('invalid ingress fields')
        if data.get('sensitivity', 'private') not in ('private', 'internal', 'public'):
            raise ProviderError('invalid sensitivity')
        data = dict(data); data.setdefault('sensitivity', 'private')
    return data


class LocalProvider:
    def __init__(self, state, provider_dir, db, kernel, board, *, timeout=30, runner=subprocess.run):
        self.state = private_directory(state)
        self.queue = private_directory(self.state / 'queue')
        self.provider_dir, self.db, self.kernel, self.board = map(str, (provider_dir, db, kernel, board))
        self.timeout, self.runner = timeout, runner

    def invoke(self, request_id, service, operation, data):
        request_id = check_id(request_id)
        data = validate_request(service, operation, data)
        if operation == 'capture' and data['request_key'] != request_id:
            raise ProviderError('request key must equal queue id')
        request = {'version': 1, 'service': service, 'operation': operation, 'data': data}
        fingerprint = 'sha256:' + hashlib.sha256(encode(request)).hexdigest()
        lock_path = self.queue / (request_id + '.lock')
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, 'r+b') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                return self._invoke_locked(request_id, request, fingerprint)
        except Exception:
            raise

    def _invoke_locked(self, request_id, request, fingerprint):
        path = self.queue / (request_id + '.json')
        if path.exists():
            prior = read_private(path)
            if prior['fingerprint'] != fingerprint: raise ProviderError('request id conflict')
            if prior['state'] == 'finished': return prior['receipt']
            return {'request_id': request_id, 'status': 'unknown', 'recovery': 'reconcile with provider before retry'}
        record = {'version': 1, 'fingerprint': fingerprint, 'state': 'started', 'request': request}
        atomic(path, encode(record))
        cmd = [sys.executable, '-m', 'assemble', '--db', self.db, '--kernel', self.kernel, '--board', self.board,
               request['service'], request['operation']]
        try:
            result = self.runner(cmd, input=encode(request['data']), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 cwd=self.provider_dir, timeout=self.timeout, check=False)
            parsed = json.loads(result.stdout)
            if not isinstance(parsed, dict) or not isinstance(parsed.get('ok'), bool): raise ValueError('invalid provider response')
            if (result.returncode == 0) != parsed['ok']:
                raise ValueError('inconsistent provider transport outcome')
            body = parsed.get('result')
            if body is None:
                # A local input error cannot prove the provider didn't perform a write.
                status = 'unknown' if request['operation'] == 'capture' else 'provider_error'
            elif not isinstance(body, dict): raise ValueError('invalid provider result')
            else: status = body.get('status', 'returned' if parsed['ok'] else 'unknown')
            if parsed['ok'] and status in ('refused', 'request_conflict', 'partial', 'unknown'):
                raise ValueError('inconsistent provider outcome')
            if not parsed['ok'] and status in ('accepted_record_only', 'complete', 'returned'):
                raise ValueError('inconsistent provider outcome')
            if status not in ('accepted_record_only', 'refused', 'request_conflict', 'partial', 'unknown', 'complete', 'returned', 'provider_error'):
                status = 'unknown'
            receipt = {'request_id': request_id, 'status': status, 'provider_result': body,
                       'provider_ok': parsed['ok'], 'authority': 'provider_verdict_only',
                       'recovery': 'reconcile with provider before retry' if status == 'unknown' else 'none'}
        except (subprocess.TimeoutExpired, OSError, ValueError, TypeError, json.JSONDecodeError):
            receipt = {'request_id': request_id, 'status': 'unknown', 'recovery': 'reconcile with provider before retry'}
        # Unknown stays started; a restart must never cause a blind re-invocation.
        if receipt['status'] != 'unknown':
            record.update(state='finished', receipt=receipt); atomic(path, encode(record))
        return receipt

    def receipt(self, request_id):
        record = read_private(self.queue / (check_id(request_id) + '.json'))
        if record['state'] == 'finished': return record['receipt']
        return {'request_id': request_id, 'status': 'unknown', 'recovery': 'reconcile with provider before retry'}
