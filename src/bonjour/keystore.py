"""Passphrase-encrypted operator key storage (stdlib only).

scrypt KDF + HMAC-SHA256 keystream + encrypt-then-MAC. Wrong
passphrase or tampering fails closed. OS keychain integration is
an interface point: BONJOUR_KEY_PASSPHRASE env or getpass prompt;
no passphrase is stored.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets


def _keys(passphrase, salt):
    material = hashlib.scrypt(passphrase.encode(), salt=salt,
                              n=2 ** 14, r=8, p=1, dklen=64)
    return material[:32], material[32:]


def _stream(key, nonce, length):
    out = b""
    counter = 0
    while len(out) < length:
        out += hmac.new(key, nonce + counter.to_bytes(4, "big"),
                        hashlib.sha256).digest()
        counter += 1
    return out[:length]


def encrypt_seed(seed, passphrase):
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(16)
    enc_key, mac_key = _keys(passphrase, salt)
    cipher = bytes(a ^ b for a, b in zip(seed, _stream(enc_key, nonce,
                                                       len(seed))))
    tag = hmac.new(mac_key, salt + nonce + cipher,
                   hashlib.sha256).hexdigest()
    return {"format": "bonjour-key/v1", "salt": salt.hex(),
            "nonce": nonce.hex(), "cipher": cipher.hex(), "tag": tag}


def decrypt_seed(record, passphrase):
    if record.get("format") != "bonjour-key/v1":
        raise ValueError("unknown key format")
    salt = bytes.fromhex(record["salt"])
    nonce = bytes.fromhex(record["nonce"])
    cipher = bytes.fromhex(record["cipher"])
    enc_key, mac_key = _keys(passphrase, salt)
    tag = hmac.new(mac_key, salt + nonce + cipher,
                   hashlib.sha256).hexdigest()
    if not hmac.compare_digest(tag, record["tag"]):
        raise ValueError("wrong passphrase or tampered key file")
    return bytes(a ^ b for a, b in zip(cipher, _stream(enc_key, nonce,
                                                       len(cipher))))


def save_encrypted(path, seed, passphrase):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(encrypt_seed(seed, passphrase), f)


def load_encrypted(path, passphrase):
    with open(path) as f:
        return decrypt_seed(json.load(f), passphrase)
