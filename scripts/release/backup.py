"""Quiesced private backup and isolated, non-production restoration verification.

Run from the repository via host Python. Never upload the backup directory.
The operator must supply a protected/encrypted destination and stop all writers.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from uuid import uuid4
import zipfile

from common import (ROOT, SECRET_FILES, ReleaseError, candidate_tree, capture, command,
                    compose, new_directory, outside_repository, private_path,
                    require_source_audit, sha256, write_json)

DATABASES = ('ragdb', 'keycloak')
PAYLOADS = ('source.zip', 'ragdb.dump', 'keycloak.dump', 'config.tar', 'media.tar', 'langflow.tar')
SCHEMA = 'phase11-release-backup-v1'
VERIFY_SCHEMA = 'phase11-release-restore-v1'
IMAGE = re.compile(r'sha256:[a-f0-9]{64}\Z')
CONTAINER = re.compile(r'[a-f0-9]{12,64}\Z')
VOLUME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*\Z')
ACTIVE_SQL = """SELECT json_build_array(
 (SELECT count(*) FROM chat_agentrun WHERE status IN ('queued','running','awaiting_approval')),
 (SELECT count(*) FROM chat_agentapproval WHERE status IN ('pending','approved')),
 (SELECT count(*) FROM artifacts_generationjob WHERE status IN ('queued','running')),
 (SELECT count(*) FROM knowledge_knowledgedocument WHERE status='processing'));
"""
CLIENTS_SQL = """SELECT count(*) FROM pg_stat_activity WHERE backend_type='client backend'
 AND datname IN ('ragdb','keycloak') AND pid<>pg_backend_pid();"""
TABLES_SQL = r"""SELECT format('SELECT json_build_array(%L,count(*)) FROM %I.%I;',
    schemaname||'.'||tablename, schemaname, tablename)
 FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')
 AND schemaname NOT LIKE 'pg\_%' ORDER BY schemaname,tablename
\gexec
"""
EXTENSIONS_SQL = "SELECT json_build_array(extname,extversion) FROM pg_extension ORDER BY extname;"
VECTOR_SQL = "SELECT json_build_array(vector_dims(embedding),count(*)) FROM knowledge_knowledgechunk GROUP BY vector_dims(embedding) ORDER BY vector_dims(embedding);"
MEDIA_SQL = """SELECT json_build_array('knowledge',file) FROM knowledge_knowledgedocument WHERE file<>''
 UNION ALL SELECT json_build_array('attachment',content) FROM chat_savedattachment WHERE content<>''
 UNION ALL SELECT json_build_array('artifact',content) FROM artifacts_generatedartifact WHERE content<>''
 UNION ALL SELECT json_build_array('character',image) FROM artifacts_characterprofile WHERE image<>''
 UNION ALL SELECT json_build_array('job_input',file) FROM artifacts_generationjobinput WHERE file<>'';"""


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ReleaseError('Missing or invalid release JSON evidence.') from None


def json_rows(output):
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def source_sql(database, sql):
    if database not in DATABASES:
        raise ReleaseError('Unexpected source database.')
    return compose('exec','-T','db','sh','-ec',
                   'exec psql -X -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1"',
                   'sh', database, data=sql.encode('utf-8'), timeout=180).decode('utf-8').strip()


def restore_sql(container, database, sql):
    if not CONTAINER.fullmatch(container) or database not in DATABASES:
        raise ReleaseError('Invalid isolated restore target.')
    return capture(['docker','exec','-i',container,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d',database],
                   data=sql.encode('utf-8'),timeout=180)


def database_snapshot(query, database):
    tables = dict(json_rows(query(database,TABLES_SQL)))
    extensions = dict(json_rows(query(database,EXTENSIONS_SQL)))
    if not tables or any(type(value) is not int or value<0 for value in tables.values()):
        raise ReleaseError('Database table inventory is missing or invalid.')
    snapshot = {'tables':tables,'extensions':extensions}
    if database == 'ragdb':
        required = {'public.chat_agentrun','public.chat_agentapproval','public.chat_agentevent',
                    'public.knowledge_knowledgechunk','public.knowledge_knowledgedocument',
                    'public.django_migrations','public.artifacts_generationjob'}
        if not required <= tables.keys() or 'vector' not in extensions:
            raise ReleaseError('Expected application tables or pgvector extension are missing.')
        dims = json_rows(query(database,VECTOR_SQL))
        if sum(row[1] for row in dims) != tables['public.knowledge_knowledgechunk']:
            raise ReleaseError('Vector dimension inventory does not match chunk count.')
        snapshot['vector_dimensions'] = dims
        if query(database,"SELECT ('[1,0]'::vector <=> '[1,0]'::vector)=0;") != 't':
            raise ReleaseError('Synthetic cosine-distance check failed.')
    elif 'public.user_entity' not in tables or 'public.realm' not in tables:
        raise ReleaseError('Expected Keycloak tables are missing.')
    return snapshot


def container_inspect(service):
    ids = compose('ps','--all','--quiet',service,timeout=30).decode('utf-8').split()
    if len(ids)!=1 or not CONTAINER.fullmatch(ids[0]):
        raise ReleaseError(f'Expected one existing {service} container.')
    # Config may include private env values: never print the inspect object.
    result = json.loads(capture(['docker','inspect','--format','{{json .}}',ids[0]],timeout=30))
    return result


def check_quiescent():
    running = set(compose('--profile','*','ps','--status','running','--services',timeout=30).decode('utf-8').split())
    if running != {'db'}:
        raise ReleaseError('Stop frontend, backend, agent-worker, generation-worker, keycloak and langflow. Leave only db running.')
    actual = source_sql('ragdb','SELECT current_database();')
    if actual!='ragdb':
        raise ReleaseError('Unexpected PostgreSQL database name.')
    # Require the standard source DB configuration, not a redirected backend.
    backend = container_inspect('backend')
    if backend['State']['Running']:
        raise ReleaseError('Backend must be stopped.')
    env = dict(item.split('=',1) for item in backend['Config']['Env'] if '=' in item)
    if env.get('POSTGRES_DB','ragdb')!='ragdb' or env.get('POSTGRES_HOST')!='db' or env.get('MEDIA_ROOT','/app/media')!='/app/media':
        raise ReleaseError('Custom database or media configuration needs a tailored backup procedure.')
    if json.loads(source_sql('ragdb',ACTIVE_SQL)) != [0,0,0,0]:
        raise ReleaseError('Active agent, approval, generation or document-processing records remain. Resolve before backup.')
    if source_sql('ragdb',CLIENTS_SQL) != '0':
        raise ReleaseError('Other PostgreSQL client sessions remain. Ensure writers are stopped and retry.')


def canonical_member(name):
    if not isinstance(name,str) or not name or '\\' in name or ':' in name or '\x00' in name:
        raise ReleaseError('Archive contains an unsafe member path.')
    path = PurePosixPath(name)
    if path.is_absolute() or '..' in path.parts:
        raise ReleaseError('Archive contains an unsafe member path.')
    return path.as_posix()


def validate_tar(path):
    """No extraction: validate member names/types and read every regular file."""
    members = {}
    seen = set()
    with tarfile.open(path,'r:*') as archive:
        for item in archive:
            name = canonical_member(item.name)
            if name.casefold() in seen or (name=='.' and not item.isdir()) or not (item.isdir() or item.isreg()):
                raise ReleaseError('Archive contains duplicate, linked or special members.')
            seen.add(name.casefold())
            if item.isreg():
                with archive.extractfile(item) as stream:
                    size = sum(len(block) for block in iter(lambda:stream.read(1024*1024),b''))
                if size != item.size:
                    raise ReleaseError('Archive member length differs from its header.')
                members[name]=item.size
    return members


def create_host_tar(destination, paths):
    """Only declared local paths, no dereferencing symlinks or reparse points."""
    def validate_source(path):
        info=path.lstat()
        if path.is_symlink() or getattr(info,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0):
            raise ReleaseError('Local backup source contains a link or reparse point; review manually.')
        if stat.S_ISDIR(info.st_mode):
            for child in path.iterdir():
                validate_source(child)
        elif not stat.S_ISREG(info.st_mode):
            raise ReleaseError('Local backup source contains a special file.')
    def filter_info(info):
        canonical_member(info.name)
        if not (info.isreg() or info.isdir()):
            raise ReleaseError('Local backup source contains linked or special files.')
        return info
    with tarfile.open(destination,'x',dereference=False) as archive:
        for source,name in paths:
            validate_source(source)
            archive.add(source,arcname=name,filter=filter_info)


def check_media(query, archive_members):
    records=json_rows(query('ragdb',MEDIA_SQL))
    missing=0
    for _,path in records:
        try:
            name=canonical_member(path)
            if name=='.' or 'media/'+name not in archive_members:
                missing+=1
        except ReleaseError:
            missing+=1
    if missing:
        raise ReleaseError(f'{missing} database media references are missing or unsafe. Preserve the records and investigate privately.')
    return len(records)


def check_config(members):
    required={'.env',*['secrets/'+name for name in SECRET_FILES]}
    if not required<=members.keys() or members['.env']<=0:
        raise ReleaseError('Configuration archive is missing .env or required secret files.')


def check_source_zip(path, commit):
    with zipfile.ZipFile(path) as archive:
        if archive.comment.decode('ascii',errors='replace')!=commit or archive.testzip() is not None:
            raise ReleaseError('Source archive integrity or Git archive commit mismatch.')
        seen=set()
        for item in archive.infolist():
            name=canonical_member(item.filename)
            if name.casefold() in seen or (not item.is_dir() and private_path(name)):
                raise ReleaseError('Source archive contains duplicate or private paths.')
            seen.add(name.casefold())


def verify_langflow_sqlite(path, members, temporary_parent):
    candidates=[name for name in members if PurePosixPath(name).name.lower() in ('langflow.db','langflow.sqlite','langflow.sqlite3')]
    if len(candidates)!=1:
        raise ReleaseError('Expected exactly one Langflow SQLite database; inspect the private archive and adapt if configured differently.')
    member=candidates[0]
    # Use fixed filenames and only the database plus its WAL/SHM, never extract an archive tree.
    with tempfile.TemporaryDirectory(prefix='sqlite-verify-',dir=temporary_parent) as tmp:
        local=Path(tmp)/'database.sqlite'
        with tarfile.open(path,'r:*') as archive:
            indexed={canonical_member(item.name):item for item in archive if item.isreg()}
            for suffix in ('','-wal','-shm'):
                if member+suffix not in indexed:
                    continue
                with archive.extractfile(indexed[member+suffix]) as src, Path(str(local)+suffix).open('xb') as dst:
                    shutil.copyfileobj(src,dst,1024*1024)
        try:
            db=sqlite3.connect(local.as_uri()+'?mode=ro',uri=True)
            try:
                rows=db.execute('PRAGMA integrity_check').fetchall()
                table_count=db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0]
                if rows!=[('ok',)] or table_count<=0:
                    raise ReleaseError('Langflow SQLite integrity check failed.')
                has_flow=db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='flow'").fetchone()[0]
                flows=db.execute('SELECT count(*) FROM flow').fetchone()[0] if has_flow else None
                return {'integrity':'ok','tables':table_count,'flows':flows}
            finally:
                db.close()
        except sqlite3.Error:
            raise ReleaseError('Langflow SQLite database could not be opened or verified.') from None


def create_backup(destination):
    candidate=candidate_tree(committed=True)
    if candidate['branch'] not in ('phase11-agentic-ai', 'phase13-production-ai-engineering'):
        raise ReleaseError('Unexpected release branch.')
    require_source_audit()
    check_quiescent()
    dest=new_directory(destination)
    print('Creating private backup. Keep writers stopped; do not upload this directory.',flush=True)
    before={name:database_snapshot(source_sql,name) for name in DATABASES}
    db=container_inspect('db')
    lf=container_inspect('langflow')
    if not db['State']['Running'] or lf['State']['Running']:
        raise ReleaseError('Unexpected db or Langflow state.')
    db_image,lf_image=db['Image'],lf['Image']
    if not IMAGE.fullmatch(db_image) or not IMAGE.fullmatch(lf_image):
        raise ReleaseError('Unexpected container image ID.')
    mounts=[m for m in lf['Mounts'] if m['Destination']=='/app/langflow' and m['Type']=='volume']
    if len(mounts)!=1 or not VOLUME.fullmatch(mounts[0]['Name']):
        raise ReleaseError('Expected existing Langflow named volume.')
    volume=mounts[0]['Name']
    command(['docker','volume','inspect',volume],timeout=30)
    if capture(['docker','ps','--filter','volume='+volume,'--quiet'],timeout=30):
        raise ReleaseError('A running container still mounts the Langflow volume.')
    with (dest/'source.zip').open('xb') as output:
        command(['git','archive','--format=zip','HEAD'],stdout=output,timeout=120)
    check_source_zip(dest/'source.zip',candidate['head'])
    for name in DATABASES:
        print('Backing up '+name,flush=True)
        with (dest/(name+'.dump')).open('xb') as output:
            compose('exec','-T','db','sh','-ec','exec pg_dump -Fc --no-owner --no-acl -U "$POSTGRES_USER" -d "$1"',
                    'sh',name,stdout=output,timeout=1800)
        with (dest/(name+'.dump')).open('rb') as source:
            if source.read(5)!=b'PGDMP':
                raise ReleaseError('PostgreSQL custom-format dump header missing.')
    create_host_tar(dest/'config.tar',[(ROOT/'.env','.env'),(ROOT/'secrets','secrets')])
    create_host_tar(dest/'media.tar',[(ROOT/'backend'/'media','media')])
    print('Backing up stopped Langflow volume (read-only mount)',flush=True)
    with (dest/'langflow.tar').open('xb') as output:
        command(['docker','run','--rm','--pull','never','--network','none','--user','0:0',
                 '--mount',f'type=volume,src={volume},dst=/backup-data,readonly',
                 '--entrypoint','tar',lf_image,'-C','/backup-data','-cf','-','.'],stdout=output,timeout=1800)
    check_config(validate_tar(dest/'config.tar'))
    media=validate_tar(dest/'media.tar')
    references=check_media(source_sql,media)
    langflow=validate_tar(dest/'langflow.tar')
    sqlite=verify_langflow_sqlite(dest/'langflow.tar',langflow,dest)
    check_quiescent()
    after={name:database_snapshot(source_sql,name) for name in DATABASES}
    if before!=after or candidate_tree(committed=True)!=candidate:
        raise ReleaseError('Database inventory or source changed during backup. Backup is incomplete.')
    files={name:{'size':(dest/name).stat().st_size,'sha256':sha256(dest/name)} for name in PAYLOADS}
    manifest={'schema':SCHEMA,'created_utc':utc(),'source':candidate,'postgres_image':db_image,
              'langflow_image':lf_image,'databases':before,'media_reference_count':references,
              'langflow_sqlite':sqlite,'files':files}
    write_json(dest/'manifest.json',manifest)
    print('BACKUP CAPTURE PASS; isolated PostgreSQL restore is still required.',flush=True)
    return manifest


def verify_payloads(destination):
    dest=outside_repository(destination)
    manifest=read_json(dest/'manifest.json')
    if not isinstance(manifest,dict) or manifest.get('schema')!=SCHEMA or not isinstance(manifest.get('files'),dict) or set(manifest['files'])!=set(PAYLOADS):
        raise ReleaseError('Backup manifest schema or expected payload list is invalid.')
    if not IMAGE.fullmatch(str(manifest.get('postgres_image',''))):
        raise ReleaseError('Invalid PostgreSQL image identity.')
    source=manifest.get('source')
    if not isinstance(source,dict) or not re.fullmatch(r'[a-f0-9]{40,64}',str(source.get('head',''))) or not re.fullmatch(r'[a-f0-9]{40,64}',str(source.get('tree',''))):
        raise ReleaseError('Invalid backup source identity.')
    for name in PAYLOADS:
        item=manifest['files'][name]
        path=dest/name
        if not isinstance(item,dict) or path.is_symlink() or not path.is_file() or path.stat().st_size!=item.get('size') or sha256(path)!=item.get('sha256'):
            raise ReleaseError('Missing or altered backup payload: '+name)
    check_source_zip(dest/'source.zip',source['head'])
    return dest,manifest


def restore_verify(destination):
    dest,manifest=verify_payloads(destination)
    if (dest/'restore-report.json').exists():
        raise ReleaseError('Restore report already exists. Preserve it; use a new backup or move the old report privately before retry.')
    print('Backup hashes verified; checking archive structures.',flush=True)
    check_config(validate_tar(dest/'config.tar'))
    media=validate_tar(dest/'media.tar')
    sqlite=verify_langflow_sqlite(dest/'langflow.tar',validate_tar(dest/'langflow.tar'),dest)
    if sqlite!=manifest.get('langflow_sqlite'):
        raise ReleaseError('Langflow SQLite inventory differs from capture.')
    image=manifest['postgres_image']
    command(['docker','image','inspect',image],timeout=30)
    name='rag-release-verify-'+uuid4().hex
    print('Starting isolated PostgreSQL verification container (no network, ports or source mounts).',flush=True)
    container=capture(['docker','run','--detach','--rm','--pull','never','--network','none','--name',name,
                       '--label','rag-platform.release-verification=true','-e','POSTGRES_HOST_AUTH_METHOD=trust',
                       '-e','POSTGRES_USER=postgres','-e','POSTGRES_DB=postgres',image],timeout=120)
    if not CONTAINER.fullmatch(container):
        raise ReleaseError('Unexpected isolated container identity. Inspect only the named verification container: '+name)
    snapshots={}
    try:
        inspect=json.loads(capture(['docker','inspect','--format','{{json .}}',container],timeout=30))
        if inspect['HostConfig']['NetworkMode']!='none' or inspect['HostConfig'].get('PortBindings') or inspect['HostConfig'].get('Binds') or any(m['Type']!='volume' or m['Destination']!='/var/lib/postgresql/data' for m in inspect['Mounts']):
            raise ReleaseError('Isolated restore container configuration is unexpected.')
        for _ in range(60):
            result=subprocess.run(['docker','exec',container,'pg_isready','-h','127.0.0.1','-U','postgres'],cwd=ROOT,
                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
            if result.returncode==0:
                break
            time.sleep(2)
        else:
            raise ReleaseError('Isolated PostgreSQL did not become ready.')
        def query(database,sql):
            return restore_sql(container,database,sql)
        for database in DATABASES:
            print('Restoring and checking '+database,flush=True)
            command(['docker','exec',container,'createdb','-U','postgres','-T','template0',database],timeout=60)
            with (dest/(database+'.dump')).open('rb') as source:
                command(['docker','exec','-i',container,'pg_restore','--exit-on-error','--no-owner','--no-acl','-U','postgres','-d',database],stdin=source,timeout=1800)
            snapshots[database]=database_snapshot(query,database)
            if snapshots[database]!=manifest['databases'][database]:
                raise ReleaseError('Restored table counts, extensions or vector dimensions differ for '+database)
        references=check_media(query,media)
        if references!=manifest.get('media_reference_count'):
            raise ReleaseError('Restored media reference count differs.')
    finally:
        # Stop only the freshly returned container ID; --rm also removes its anonymous volume.
        command(['docker','stop','--time','10',container],timeout=60)
    verify_payloads(dest)
    report={'schema':VERIFY_SCHEMA,'status':'pass','verified_utc':utc(),'manifest_sha256':sha256(dest/'manifest.json'),
            'source':manifest['source'],'databases':snapshots,'media_reference_count':references,
            'langflow_sqlite':sqlite,'isolated_container_removed':True,
            'scope':'logical PostgreSQL restore, table counts, extension/vector inventory, media references and offline Langflow SQLite; no full application login or cross-laptop restore'}
    write_json(dest/'restore-report.json',report)
    print('ISOLATED RESTORE PASS; original Compose databases and volumes were not targeted.',flush=True)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='operation',required=True)
    for operation in ('create','verify'):
        sub=commands.add_parser(operation)
        sub.add_argument('directory',help='Private backup directory outside repository (new for create)')
        sub.add_argument('--confirm-private-destination',action='store_true',required=True,
                         help='Operator confirms protected/encrypted local storage and trusted own backup')
    args=parser.parse_args()
    try:
        if args.operation=='create':
            create_backup(args.directory)
        else:
            restore_verify(args.directory)
    except (ReleaseError,OSError,ValueError,KeyError,TypeError,tarfile.TarError,zipfile.BadZipFile,subprocess.TimeoutExpired) as exc:
        message=str(exc) if isinstance(exc,ReleaseError) else type(exc).__name__
        print('BACKUP/RESTORE NOT ACCEPTED:',message,file=sys.stderr)
        print('Keep partial evidence private; no successful report is implied. Check service status before resuming.',file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    sys.exit(main())
