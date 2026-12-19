"""Local signed assertions; OS-user ownership is a boundary, not an agent authenticator."""
import base64
import datetime as dt
import json
import os
from pathlib import Path
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def private_directory(path):
    path = Path(path)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if path.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('state directory must be owned by current OS user and mode 0700')
    return path


def init_key(directory):
    directory = private_directory(directory)
    path = directory / 'session-signing.key'
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as out:
        out.write(raw)
    return path


def load_key(directory):
    path = private_directory(directory) / 'session-signing.key'
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as src:
        info = os.fstat(src.fileno())
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('unsafe key ownership or permissions')
        raw = src.read(33)
    return Ed25519PrivateKey.from_private_bytes(raw)


def issue(directory, operator, stance, agent=None, duration=1800, now=None):
    if agent not in (None, 'claude', 'codex', 'muse'):
        raise ValueError('unknown agent')
    if not isinstance(operator, str) or not operator or not isinstance(stance, str) or not stance:
        raise ValueError('operator and stance required')
    if type(duration) is not int or not 1 <= duration <= 3600:
        raise ValueError('duration out of range')
    now = now or dt.datetime.now(dt.timezone.utc)
    claims = {'version': 1, 'id': secrets.token_hex(16), 'os_uid': os.getuid(), 'operator': operator,
              'agent': agent, 'operator_stance': stance, 'scope_pin': None,
              'issued_at': now.isoformat(), 'expires_at': (now + dt.timedelta(seconds=duration)).isoformat()}
    signature = load_key(directory).sign(canonical(claims))
    return {'claims': claims, 'signature': base64.b64encode(signature).decode('ascii')}


def verify(directory, token, now=None):
    if not isinstance(token, dict) or set(token) != {'claims', 'signature'}:
        raise ValueError('invalid signed session')
    claims = token['claims']
    if not isinstance(claims, dict) or set(claims) != {'version', 'id', 'os_uid', 'operator', 'agent', 'operator_stance', 'scope_pin', 'issued_at', 'expires_at'}:
        raise ValueError('invalid signed claims')
    public_key = load_key(directory).public_key()
    try:
        public_key.verify(base64.b64decode(token['signature'], validate=True), canonical(claims))
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise ValueError('invalid signature') from exc
    if claims['version'] != 1 or claims['os_uid'] != os.getuid() or claims['agent'] not in (None, 'claude', 'codex', 'muse'):
        raise ValueError('invalid session identity')
    now = now or dt.datetime.now(dt.timezone.utc)
    issued = dt.datetime.fromisoformat(claims['issued_at'])
    expiry = dt.datetime.fromisoformat(claims['expires_at'])
    if issued.tzinfo is None or expiry.tzinfo is None or not issued <= now < expiry or (expiry - issued).total_seconds() > 3600:
        raise ValueError('expired or invalid session interval')
    revoked = private_directory(directory) / ('revoked-' + claims['id'])
    if revoked.exists():
        raise ValueError('session revoked')
    return claims


def revoke(directory, token):
    claims = verify(directory, token)
    path = private_directory(directory) / ('revoked-' + claims['id'])
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    os.close(fd)
