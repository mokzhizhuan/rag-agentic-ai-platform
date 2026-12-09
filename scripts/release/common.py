"""Shared local release tooling; Python 3.10+, no third-party packages."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SECRET_FILES = ('openai_api_key.txt', 'langsmith_api_key.txt', 'langfuse_public_key.txt',
                'langfuse_secret_key.txt', 'langflow_api_key.txt')


class ReleaseError(RuntimeError):
    pass


def command(args, *, data=None, stdin=None, stdout=None, cwd=ROOT, timeout=None):
    """Never invoke a host shell or print environment/credential values."""
    if data is not None and stdin is not None:
        raise ValueError('Cannot provide both input and stdin')
    try:
        kw = {'input': data} if data is not None else {'stdin': stdin}
        result = subprocess.run(list(args), cwd=cwd, stdout=stdout if stdout is not None else subprocess.PIPE,
                                stderr=subprocess.PIPE, check=False, timeout=timeout, **kw)
    except (OSError, subprocess.TimeoutExpired):
        raise ReleaseError(f'Could not complete {args[0]} command.') from None
    if result.returncode:
        # A failed database command can include private SQL details. Don't echo it.
        raise ReleaseError(f'{args[0]} command failed (exit {result.returncode}).')
    return result.stdout


def capture(args, **kwargs):
    return command(args, **kwargs).decode('utf-8').strip()


def git(*args):
    return capture(['git', *args])


def compose(*args, **kwargs):
    return command(['docker', 'compose', *args], **kwargs)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, data):
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    temp.replace(path)


def outside_repository(path):
    value = Path(path).expanduser().resolve()
    if value == ROOT or ROOT in value.parents:
        raise ReleaseError('Release evidence and private backups must be outside the Git repository.')
    return value


def new_directory(path):
    path = outside_repository(path)
    try:
        path.mkdir(parents=True, exist_ok=False, mode=0o700)
    except FileExistsError:
        raise ReleaseError('Destination already exists. Choose a new directory; nothing was overwritten.') from None
    return path


def tracked_paths():
    return [x.decode('utf-8') for x in command(['git', 'ls-files', '-z']).split(b'\0') if x]


def private_path(path):
    """Filename-only guard, deliberately not a full secret scanner."""
    p = PurePosixPath(path.lower())
    parts = p.parts
    if any(part == '.env' or (part.startswith('.env.') and part != '.env.example') for part in parts):
        return True
    if any(part in ('secrets', 'release-backups', 'release-evidence', 'node_modules',
                    '.integration-test-build', '.evaluation-test-build', '.chat-stream-test-build',
                    '.chat-attachment-test-build', '.retrieval-test-build') for part in parts):
        return True
    if parts[:2] == ('backend', 'media'):
        return True
    return p.name.endswith(('.dump', '.pgdump', '.sqlite', '.sqlite3', '.db', '.pem', '.key', '.pfx', '.p12',
                            '.zip', '.tar', '.tar.gz', '.tgz', '.7z', '.bak.sql'))


# The exact synthetic marker in the existing negative test is intentional.
KEY_MARKER_FIXTURE = 'backend/ai_frameworks/langgraph_agent/security_test.py'
KEY_MARKER_LINE = b"'AKIA'+'X'*16, '-----BEGIN " b"PRIVATE KEY-----',"
PATTERNS = (
    ('private-key', re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----')),
    ('openai-like', re.compile(rb'\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{30,}')),
    ('github-like', re.compile(rb'\bgh[pousr]_[A-Za-z0-9]{30,}')),
    ('github-pat-like', re.compile(rb'\bgithub_pat_[A-Za-z0-9_]{30,}')),
    ('aws-like', re.compile(rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b')),
)


def credential_findings(path, content):
    findings = []
    for label, pattern in PATTERNS:
        for match in pattern.finditer(content):
            line = content[:match.start()].count(b'\n') + 1
            if label == 'private-key' and path == KEY_MARKER_FIXTURE:
                if content.splitlines()[line-1].strip() == KEY_MARKER_LINE:
                    continue
            findings.append({'path': path, 'line': line, 'kind': label})
    return findings


def audit_source():
    paths = tracked_paths()
    private = [path for path in paths if private_path(path)]
    findings = []
    historical = []
    for path in paths:
        p = ROOT / path
        if p.is_symlink() or not p.is_file():
            raise ReleaseError('Tracked symlink or missing file requires manual release review.')
        findings.extend(credential_findings(path, p.read_bytes()))
        if '.bak' in p.name or '.backup' in p.name or '.old' in p.name:
            historical.append(path)
    return {'tracked_files': len(paths), 'private_paths': private, 'credential_candidates': findings,
            'historical_copy_count': len(historical), 'historical_copies': historical,
            'scope': 'current working tree tracked/indexed files only; heuristic, not Git history or runtime audit'}


def candidate_tree(*, committed=False):
    # Tests must refer to exactly the staged bytes. Untracked source can otherwise affect imports.
    status = command(['git','status','--porcelain','--untracked-files=normal']).decode('utf-8').rstrip('\r\n')
    if committed and status:
        raise ReleaseError('Commit and clean the working tree before creating a release backup.')
    if any(line.startswith('??') or (len(line) > 1 and line[1] != ' ') for line in status.splitlines()):
        raise ReleaseError('Unstaged or untracked files exist. Inspect them and stage only the intended release files.')
    if any(line[:2] in ('DD','AU','UD','UA','DU','AA','UU') for line in status.splitlines()):
        raise ReleaseError('Unresolved Git conflict.')
    return {'head': git('rev-parse', 'HEAD'), 'tree': git('write-tree'), 'branch': git('branch', '--show-current')}


def require_source_audit():
    result = audit_source()
    if result['private_paths'] or result['credential_candidates']:
        # Only locations, never matched values.
        print(json.dumps({'private_paths': result['private_paths'], 'credential_candidates': result['credential_candidates']}, indent=2))
        raise ReleaseError('Potential private data detected. Review listed locations before release.')
    return result
