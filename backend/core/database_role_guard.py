"""Opt-in local deployment guard. No grants, DDL or credentials in output."""
import os
import sys


def verify(cursor, mode):
    if mode not in ('runtime', 'migration'):
        raise ValueError('invalid mode')
    expected = 'rag_runtime' if mode == 'runtime' else 'rag_migrator'
    cursor.execute('''SELECT current_user = %s AND session_user = %s,
        NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
        FROM pg_roles WHERE rolname = current_user''', [expected, expected])
    if cursor.fetchone() != (True, True):
        raise RuntimeError('role identity or flags')
    cursor.execute('''SELECT NOT EXISTS (SELECT 1 FROM pg_roles r
        WHERE r.rolname <> current_user AND pg_has_role(current_user,r.oid,'MEMBER')
        AND (r.rolname <> %s OR r.rolcanlogin OR r.rolsuper OR r.rolcreatedb
             OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls))''',
        ['rag_runtime_group' if mode == 'runtime' else 'rag_migrator'])
    if cursor.fetchone() != (True,):
        raise RuntimeError('unexpected role membership')
    cursor.execute('''SELECT current_database() <> %s AND EXISTS (
        SELECT 1 FROM pg_database WHERE datname=%s AND
        NOT has_database_privilege(current_user,oid,'CONNECT'))''', ['keycloak','keycloak'])
    if cursor.fetchone() != (True,):
        raise RuntimeError('database boundary')
    if mode == 'runtime':
        cursor.execute('''SELECT NOT has_database_privilege(current_user,current_database(),'CREATE'),
            NOT EXISTS (SELECT 1 FROM pg_namespace n WHERE left(n.nspname,3) <> 'pg_'
              AND n.nspname <> 'information_schema' AND has_schema_privilege(current_user,n.oid,'CREATE')),
            NOT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
              WHERE left(n.nspname,3) <> 'pg_' AND n.nspname <> 'information_schema'
              AND pg_has_role(current_user,c.relowner,'MEMBER')),
            NOT EXISTS (SELECT 1 FROM pg_database d WHERE d.datname=current_database()
              AND pg_has_role(current_user,d.datdba,'MEMBER')),
            NOT EXISTS (SELECT 1 FROM pg_namespace n WHERE left(n.nspname,3) <> 'pg_'
              AND n.nspname <> 'information_schema' AND pg_has_role(current_user,n.nspowner,'MEMBER'))''')
        if cursor.fetchone() != (True, True, True, True, True):
            raise RuntimeError('runtime ownership or DDL privilege')


def main():
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in ('runtime','migration'):
            raise ValueError('mode')
        os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
        import django
        django.setup()
        from django.db import connection
        with connection.cursor() as cursor:
            verify(cursor, sys.argv[1])
        connection.close()
    except Exception:
        print('PHASE17 DATABASE GUARD BLOCKED; review role configuration locally', file=sys.stderr)
        return 1
    print('PHASE17 DATABASE GUARD PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
