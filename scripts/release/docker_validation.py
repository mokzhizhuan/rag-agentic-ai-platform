"""Pure validation for the Windows PowerShell release orchestration.
No Docker socket, no network, no host-command dispatch. Reuse original validators.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import backup
import common
import gate
import regression

WORK = Path('/work')


def plan(phase13=False):
    unit, django, frontend, backend = regression.UNIT, regression.DJANGO, regression.FRONTEND, regression.BACKEND
    if phase13:
        from phase13_plan import load
        p = load()
        unit, django, frontend, backend = p['unit'], p['django'], p['frontend_groups'], p['backend']
    return {
        'backend': backend,
        'frontend': regression.FRONT,
        'preflight': regression.PREFLIGHT,
        'idle': regression.IDLE,
        'unit': [{'label': label, 'modules': modules} for label, modules in unit.items()],
        'django': [{'label': label, 'modules': modules} for label, modules in django.items()],
        'frontend_groups': [{'name': name, 'build': build, 'tests': tests} for name, build, tests in frontend],
        'sql': {key: getattr(backup, key + '_SQL') for key in ('ACTIVE','CLIENTS','TABLES','EXTENSIONS','VECTOR','MEDIA')},
        'cosine': "SELECT ('[1,0]'::vector <=> '[1,0]'::vector)=0;",
    }


def audit():
    paths = [p.decode('utf-8') for p in (WORK/'tracked.bin').read_bytes().split(b'\0') if p]
    for path in paths:
        if backup.canonical_member(path) != path:
            raise common.ReleaseError('Unsafe tracked path')
    original = common.tracked_paths
    try:
        common.tracked_paths = lambda: paths
        result = common.audit_source()
    finally:
        common.tracked_paths = original
    return result


def snapshot(directory):
    sql = plan()['sql']
    queries = {sql[key]: key.lower() for key in ('TABLES','EXTENSIONS','VECTOR','MEDIA')}
    queries[plan()['cosine']] = 'cosine'
    def query(database, statement):
        return (directory/(database+'-'+queries[statement]+'.txt')).read_text(encoding='utf-8').strip()
    return {name: backup.database_snapshot(query,name) for name in backup.DATABASES}, query


def archive_inventory(directory, query):
    backup.check_config(backup.validate_tar(directory/'config.tar'))
    media = backup.validate_tar(directory/'media.tar')
    langflow = backup.validate_tar(directory/'langflow.tar')
    return {'media_reference_count': backup.check_media(query, media),
            'langflow_sqlite': backup.verify_langflow_sqlite(directory/'langflow.tar', langflow, WORK)}


def capture_manifest():
    meta = backup.read_json(WORK/'capture-meta.json')
    # Capture helper receives the writable backup directory as /work. SQL evidence
    # lives in its private .capture subdirectory, removed only after success by host.
    directory = WORK
    before, query = snapshot(directory/'.capture'/'before')
    after, _ = snapshot(directory/'.capture'/'after')
    if before != after:
        raise common.ReleaseError('Database inventory changed during capture.')
    backup.check_source_zip(directory/'source.zip',meta['source']['head'])
    for name in backup.DATABASES:
        with (directory/(name+'.dump')).open('rb') as source:
            if source.read(5) != b'PGDMP':
                raise common.ReleaseError('Invalid PostgreSQL dump header.')
    if not backup.IMAGE.fullmatch(meta['postgres_image']) or not backup.IMAGE.fullmatch(meta['langflow_image']):
        raise common.ReleaseError('Invalid image identity.')
    inventory = archive_inventory(directory,query)
    files = {name:{'size':(directory/name).stat().st_size,'sha256':common.sha256(directory/name)} for name in backup.PAYLOADS}
    return {'schema':backup.SCHEMA,'created_utc':backup.utc(),**meta,'databases':before,**inventory,'files':files}


def verify_before_restore():
    directory, manifest = backup.verify_payloads('/backup')
    backup.check_config(backup.validate_tar(directory/'config.tar'))
    backup.validate_tar(directory/'media.tar')
    sqlite = backup.verify_langflow_sqlite(directory/'langflow.tar',backup.validate_tar(directory/'langflow.tar'),WORK)
    if sqlite != manifest['langflow_sqlite']:
        raise common.ReleaseError('Langflow inventory differs from capture.')
    return manifest


def restored_report():
    directory, manifest = backup.verify_payloads('/backup')
    restored, query = snapshot(WORK/'restored')
    if restored != manifest['databases']:
        raise common.ReleaseError('Restored database inventory differs from capture.')
    inventory = archive_inventory(directory, query)
    if any(inventory[key] != manifest[key] for key in inventory):
        raise common.ReleaseError('Restored archive inventory differs from capture.')
    return {'schema':backup.VERIFY_SCHEMA,'status':'pass','verified_utc':backup.utc(),
            'manifest_sha256':common.sha256(directory/'manifest.json'),'source':manifest['source'],
            'databases':restored,**inventory,'isolated_container_removed':True,
            'scope':'Logical PostgreSQL restore, media references and offline Langflow SQLite; no full deployment restore.'}


def main():
    operation = sys.argv[1]
    if operation == 'plan': result = plan()
    elif operation == 'plan-phase13': result = plan(phase13=True)
    elif operation == 'phase13-gate':
        from phase13_acceptance import verify
        result = verify(WORK, Path('/evidence'), Path('/backup'))
    elif operation == 'audit': result = audit()
    elif operation == 'archive-host':
        backup.create_host_tar(WORK/'config.tar',[(common.ROOT/'.env','.env'),(common.ROOT/'secrets','secrets')])
        backup.create_host_tar(WORK/'media.tar',[(common.ROOT/'backend'/'media','media')])
        result = {'status':'pass'}
    elif operation == 'capture-manifest': result = capture_manifest()
    elif operation == 'verify-before-restore': result = verify_before_restore()
    elif operation == 'restored-report': result = restored_report()
    elif operation == 'gate':
        candidate = backup.read_json(WORK/'candidate.json')
        total = gate.verify_regression('/evidence',candidate['tree'])
        gate.verify_restore('/backup',candidate)
        result = {'status':'pass','commit':candidate['head'],'tree':candidate['tree'],'test_executions':total,
                  'scope':'Local development release; operator-attested live checks and protected backup; logical restore only.'}
    else: raise common.ReleaseError('Unknown validation operation.')
    print(json.dumps(result,ensure_ascii=True))


if __name__ == '__main__':
    try:
        main()
    except (common.ReleaseError,OSError,ValueError,KeyError,TypeError) as exc:
        print('OFFLINE VALIDATION FAILED: '+(str(exc) if isinstance(exc,common.ReleaseError) else type(exc).__name__),file=sys.stderr)
        sys.exit(1)
