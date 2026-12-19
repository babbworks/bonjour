"""Compare the reviewed provider checkout and declaration to exact local pins."""
import hashlib
from pathlib import Path
import re
import subprocess


def verify_provider(repo, commit, declaration, declaration_sha256, kernel, kernel_sha256):
    repo = Path(repo).resolve()
    if not re.fullmatch(r'[0-9a-f]{40}', commit): raise ValueError('full provider commit required')
    for pin in (declaration_sha256, kernel_sha256):
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', pin): raise ValueError('tagged sha256 pin required')
    def git(*args):
        return subprocess.run(['git', *args], cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout
    head = git('rev-parse', 'HEAD').decode().strip()
    if head != commit: raise ValueError('provider commit mismatch')
    if git('status', '--porcelain=v1', '--untracked-files=all'):
        raise ValueError('provider checkout dirty or untracked')
    declaration_path = Path(declaration)
    if declaration_path.is_absolute() or '..' in declaration_path.parts: raise ValueError('invalid declaration path')
    actual_path = (repo / declaration_path).resolve()
    if not actual_path.is_relative_to(repo): raise ValueError('declaration outside provider')
    tracked = git('show', f'{commit}:{declaration_path.as_posix()}')
    file_bytes = actual_path.read_bytes()
    if tracked != file_bytes or 'sha256:' + hashlib.sha256(file_bytes).hexdigest() != declaration_sha256:
        raise ValueError('declaration hash mismatch')
    if 'sha256:' + hashlib.sha256(Path(kernel).read_bytes()).hexdigest() != kernel_sha256:
        raise ValueError('kernel hash mismatch')
    return {'provider_commit': commit, 'declaration_hash': declaration_sha256, 'kernel_hash': kernel_sha256,
            'authority': 'none', 'limitations': ['local pins do not authenticate Git origin', 'ignored files and runtime dependencies not checked']}
