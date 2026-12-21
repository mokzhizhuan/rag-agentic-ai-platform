"""Dependency-free checks; mocked Docker calls never contact a live environment."""
import io
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

import backup
import common
import gate
import regression
from common import ReleaseError


class SourceGuardTests(unittest.TestCase):
    def test_private_filenames_and_template(self):
        for name in ('.env','.env.cloud','backend/.env.local','secrets/a.txt','backend/media/knowledge/a.pdf',
                     'ragdb.dump','backup.7z','private.pem','config.tar','private.db','a/b/data.zip'):
            with self.subTest(name=name):
                self.assertTrue(common.private_path(name))
        for name in ('.env.example','deploy/.env.example','backend/core/integration.py','docs/README.md','postgres/init-keycloak.sql'):
            self.assertFalse(common.private_path(name))

    def test_credentials_only_report_location(self):
        synthetic=b'sk-proj-'+b'x'*45
        result=common.credential_findings('example.py',b'first\n'+synthetic+b'\n')
        self.assertEqual(result,[{'path':'example.py','line':2,'kind':'openai-like'}])
        self.assertNotIn(synthetic.decode(),str(result))

    def test_exact_known_synthetic_fixture_is_not_a_secret(self):
        self.assertEqual(common.credential_findings(common.KEY_MARKER_FIXTURE,common.KEY_MARKER_LINE),[])
        self.assertTrue(common.credential_findings('different.py',common.KEY_MARKER_LINE))
        self.assertTrue(common.credential_findings(common.KEY_MARKER_FIXTURE,common.KEY_MARKER_LINE+b' actual key'))

    def test_paths_outside_repo(self):
        with self.assertRaises(ReleaseError): common.outside_repository(common.ROOT/'output')
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(common.outside_repository(tmp),Path(tmp).resolve())
            with self.assertRaises(ReleaseError): common.new_directory(tmp)

    @patch('common.git')
    @patch('common.command',return_value=b' M frontend/src/App.tsx\n')
    def test_unstaged_first_line_keeps_leading_space(self, command, git):
        with self.assertRaises(ReleaseError): common.candidate_tree()
        git.assert_not_called()

    @patch('common.git',side_effect=['a','b','phase11-agentic-ai'])
    @patch('common.command',return_value=b'M  frontend/src/App.tsx\nA  scripts/new.py\n')
    def test_staged_tree_allowed_but_not_committed(self, command, git):
        self.assertEqual(common.candidate_tree(),{'head':'a','tree':'b','branch':'phase11-agentic-ai'})
        with self.assertRaises(ReleaseError): common.candidate_tree(committed=True)

    @patch('common.command',return_value=b'?? unexpected.txt\n')
    def test_untracked_files_fail(self, command):
        with self.assertRaises(ReleaseError): common.candidate_tree()


class RegressionEvidenceTests(unittest.TestCase):
    def test_python_summary(self):
        self.assertEqual(regression.parse_test_summary('......\nRan 12 tests in 0.1s\n\nOK\n','python'),12)
        for output in ('Ran 0 tests in 0s\nOK','Ran 4 tests in 0s\nOK (skipped=1)','Ran 4 tests in 0s\nFAILED','OK'):
            with self.assertRaises(ReleaseError): regression.parse_test_summary(output,'python')

    def test_node_summary(self):
        report='# tests 5\n# pass 5\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n'
        self.assertEqual(regression.parse_test_summary(report,'node'),5)
        for altered in (report.replace('# pass 5','# pass 4'),report.replace('# skipped 0','# skipped 1'),report.replace('# todo 0','# todo 1'),report.replace('# cancelled 0','# cancelled 1'),report.replace('# fail 0','# fail 1'),report.replace('# tests 5','# tests 0')):
            with self.assertRaises(ReleaseError): regression.parse_test_summary(altered,'node')

    @patch('regression.capture')
    def test_database_preflight_refuses_existing_or_wrong_db(self,capture):
        for record in (['ragdb','test_ragdb',True],['other','test_ragdb',False],['ragdb','ragdb',False]):
            capture.return_value='RELEASE_DB='+json.dumps(record)
            with self.assertRaises(ReleaseError): regression.preflight()
        capture.return_value='25 objects imported automatically.\nRELEASE_DB=["ragdb","test_ragdb",false]'
        regression.preflight()

    @patch('regression.capture')
    def test_regression_refuses_active_work(self,capture):
        for record in ([1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]):
            capture.return_value='RELEASE_IDLE='+json.dumps(record)
            with self.assertRaises(ReleaseError): regression.require_idle()
        capture.return_value='RELEASE_IDLE=[0,0,0,0]'
        regression.require_idle()

    def test_explicit_modules_exist_unique_and_exclude_live_smokes(self):
        modules=[name for group in (regression.UNIT,regression.DJANGO) for names in group.values() for name in names]
        self.assertEqual(len(modules),len(set(modules)))
        self.assertFalse(any('smoke_test' in name or '.persistence.integration_test' in name for name in modules))
        for module in modules:
            self.assertTrue((common.ROOT/'backend'/(module.replace('.','/')+'.py')).is_file(),module)

    def test_release_gate_requires_all_logs_and_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            rows=[]
            for label,is_test in gate.expected_suites().items():
                log=directory/(label+'.log')
                if is_test and label.startswith('frontend-'):
                    body='# tests 3\n# pass 3\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n'
                elif is_test:
                    body='Ran 3 tests in 0.1s\nOK\n'
                else:
                    body='pass\n'
                log.write_text(body,encoding='utf-8')
                rows.append({'suite':label,'status':'pass','tests':3 if is_test else None,'log':log.name,'sha256':common.sha256(log)})
            total=sum(r['tests'] or 0 for r in rows)
            summary={'schema':'release-regression-v1','status':'pass','candidate':{'tree':'abc'},'suites':rows,'test_executions':total}
            common.write_json(directory/'summary.json',summary)
            self.assertEqual(gate.verify_regression(directory,'abc'),total)
            with self.assertRaises(ReleaseError): gate.verify_regression(directory,'different')
            (directory/rows[0]['log']).write_text('changed')
            with self.assertRaises(ReleaseError): gate.verify_regression(directory,'abc')
            summary['suites']=rows[:-1]
            common.write_json(directory/'summary.json',summary)
            with self.assertRaises(ReleaseError): gate.verify_regression(directory,'abc')


class BackupArchiveTests(unittest.TestCase):
    @patch('backup.compose',return_value=b'db\nbackend\n')
    @patch('backup.source_sql')
    def test_backup_refuses_running_writer(self,sql,compose):
        with self.assertRaises(ReleaseError): backup.check_quiescent()
        sql.assert_not_called()

    @patch('backup.compose',return_value=b'db\n')
    @patch('backup.container_inspect',return_value={'State':{'Running':False},'Config':{'Env':['POSTGRES_DB=ragdb','POSTGRES_HOST=db']}})
    @patch('backup.source_sql')
    def test_backup_refuses_active_rows_or_other_clients(self,sql,inspect,compose):
        sql.side_effect=['ragdb','[0,1,0,0]']
        with self.assertRaises(ReleaseError): backup.check_quiescent()
        sql.side_effect=['ragdb','[0,0,0,0]','1']
        with self.assertRaises(ReleaseError): backup.check_quiescent()
        sql.side_effect=['ragdb','[0,0,0,0]','0']
        backup.check_quiescent()

    @patch('backup.compose',return_value=b'db\n')
    @patch('backup.container_inspect',return_value={'State':{'Running':False},'Config':{'Env':['POSTGRES_DB=ragdb','POSTGRES_HOST=db','MEDIA_ROOT=/custom/path']}})
    @patch('backup.source_sql',return_value='ragdb')
    def test_backup_refuses_custom_media_root(self,sql,inspect,compose):
        with self.assertRaises(ReleaseError): backup.check_quiescent()

    def test_archive_paths_reject_traversal_absolute_and_windows_forms(self):
        for name in ('../a','x/../../a','/a','C:/x','x\\y','a\x00b',''):
            with self.subTest(name=name),self.assertRaises(ReleaseError): backup.canonical_member(name)
        self.assertEqual(backup.canonical_member('./a/b'),'a/b')

    def test_tar_rejects_links_and_case_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'bad.tar'
            for kind in ('link','duplicate'):
                with tarfile.open(p,'w') as tar:
                    first=tarfile.TarInfo('data');first.size=1;tar.addfile(first,io.BytesIO(b'x'))
                    second=tarfile.TarInfo('other' if kind=='link' else 'DATA')
                    if kind=='link': second.type=tarfile.SYMTYPE;second.linkname='../../outside'
                    tar.addfile(second)
                with self.assertRaises(ReleaseError): backup.validate_tar(p)

    def test_tar_and_media_reference_consistency(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);media=root/'input';media.mkdir();(media/'a.txt').write_text('synthetic')
            archive=root/'media.tar'
            backup.create_host_tar(archive,[(media,'media')])
            members=backup.validate_tar(archive)
            self.assertEqual(members,{'media/a.txt':9})
            self.assertEqual(backup.check_media(lambda *_:'["knowledge","a.txt"]',members),1)
            for path in ('missing.txt','../a.txt','/a.txt'):
                with self.assertRaises(ReleaseError): backup.check_media(lambda *_:json.dumps(['knowledge',path]),members)

    def test_config_requires_all_five_secret_files_and_env(self):
        members={'.env':10,**{'secrets/'+name:0 for name in common.SECRET_FILES}}
        backup.check_config(members)
        for name in list(members):
            invalid=dict(members);invalid.pop(name)
            with self.assertRaises(ReleaseError): backup.check_config(invalid)
        with self.assertRaises(ReleaseError): backup.check_config({**members,'.env':0})

    def test_sqlite_restore_uses_fixed_extraction_and_checks_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);db=root/'langflow.db';archive=root/'langflow.tar'
            with sqlite3.connect(db) as connection:
                connection.execute('CREATE TABLE flow(id INTEGER PRIMARY KEY)')
                connection.execute('INSERT INTO flow VALUES(1)')
            connection.close()
            backup.create_host_tar(archive,[(db,'config/langflow.db')])
            self.assertEqual(backup.verify_langflow_sqlite(archive,backup.validate_tar(archive),root),{'integrity':'ok','tables':1,'flows':1})
            self.assertFalse(list(root.glob('sqlite-verify-*')))
            with self.assertRaises(ReleaseError): backup.verify_langflow_sqlite(archive,{},root)

    def test_source_archive_must_match_commit_and_exclude_private_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'source.zip';commit='a'*40
            with zipfile.ZipFile(p,'w') as archive:
                archive.comment=commit.encode();archive.writestr('README.md','release')
            backup.check_source_zip(p,commit)
            with self.assertRaises(ReleaseError): backup.check_source_zip(p,'b'*40)
            with zipfile.ZipFile(p,'a') as archive: archive.writestr('.env','not real credentials')
            with self.assertRaises(ReleaseError): backup.check_source_zip(p,commit)

    def test_manifest_checksum_validation_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);commit='a'*40;tree='b'*40
            for name in backup.PAYLOADS:
                (directory/name).write_bytes(b'synthetic')
            with zipfile.ZipFile(directory/'source.zip','w') as archive:
                archive.comment=commit.encode();archive.writestr('README.md','synthetic')
            manifest={'schema':backup.SCHEMA,'source':{'head':commit,'tree':tree},'postgres_image':'sha256:'+'c'*64,
                      'files':{name:{'size':(directory/name).stat().st_size,'sha256':common.sha256(directory/name)} for name in backup.PAYLOADS}}
            common.write_json(directory/'manifest.json',manifest)
            self.assertEqual(backup.verify_payloads(directory)[1],manifest)
            (directory/'ragdb.dump').write_bytes(b'changed')
            with self.assertRaises(ReleaseError): backup.verify_payloads(directory)
            manifest['files']['../private']={}
            common.write_json(directory/'manifest.json',manifest)
            with self.assertRaises(ReleaseError): backup.verify_payloads(directory)

    def test_database_snapshot_checks_vector_inventory(self):
        required={'public.chat_agentrun':1,'public.chat_agentapproval':2,'public.chat_agentevent':5,
                  'public.knowledge_knowledgechunk':3,'public.knowledge_knowledgedocument':1,
                  'public.django_migrations':30,'public.artifacts_generationjob':0}
        def query(database,sql):
            if sql==backup.TABLES_SQL: return '\n'.join(json.dumps(x) for x in required.items())
            if sql==backup.EXTENSIONS_SQL: return '["vector","0.8.7"]'
            if sql==backup.VECTOR_SQL: return '[768,3]'
            return 't'
        self.assertEqual(backup.database_snapshot(query,'ragdb')['vector_dimensions'],[[768,3]])
        required['public.knowledge_knowledgechunk']=4
        with self.assertRaises(ReleaseError): backup.database_snapshot(query,'ragdb')


class IsolatedRestoreTests(unittest.TestCase):
    def run_mock_restore(self, mismatch=False):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp);cid='a'*64;image='sha256:'+'b'*64
            for name in backup.DATABASES: (dest/(name+'.dump')).write_bytes(b'PGDMP synthetic')
            (dest/'manifest.json').write_text('{}')
            sqlite={'integrity':'ok','tables':1,'flows':1}
            databases={'ragdb':{'tables':{'a':1}},'keycloak':{'tables':{'b':2}}}
            manifest={'postgres_image':image,'langflow_sqlite':sqlite,'databases':databases,
                      'media_reference_count':2,'source':{'head':'a','tree':'b'}}
            def captured(args,**kwargs):
                if args[1]=='run': return cid
                if args[1]=='inspect': return json.dumps({'HostConfig':{'NetworkMode':'none','PortBindings':{},'Binds':None},'Mounts':[{'Type':'volume','Destination':'/var/lib/postgresql/data'}]})
                self.fail('Unexpected capture')
            def snapshot(query,database): return {'wrong':True} if mismatch else databases[database]
            with patch.object(backup,'verify_payloads',return_value=(dest,manifest)),patch.object(backup,'validate_tar',return_value={}), \
                 patch.object(backup,'check_config'),patch.object(backup,'verify_langflow_sqlite',return_value=sqlite), \
                 patch.object(backup,'check_media',return_value=2),patch.object(backup,'command') as command, \
                 patch.object(backup,'capture',side_effect=captured) as capture,patch.object(backup,'database_snapshot',side_effect=snapshot), \
                 patch.object(backup.subprocess,'run',return_value=SimpleNamespace(returncode=0)):
                if mismatch:
                    with self.assertRaises(ReleaseError): backup.restore_verify(dest)
                    self.assertFalse((dest/'restore-report.json').exists())
                else:
                    report=backup.restore_verify(dest)
                    self.assertEqual(report['status'],'pass');self.assertTrue((dest/'restore-report.json').exists())
                run=capture.call_args_list[0].args[0]
                self.assertIn('--rm',run);self.assertIn('--pull',run);self.assertIn('never',run)
                self.assertEqual(run[run.index('--network')+1],'none')
                self.assertNotIn('--mount',run);self.assertNotIn('-p',run);self.assertNotIn('-v',run)
                calls=[call.args[0] for call in command.call_args_list]
                for args in calls:
                    self.assertNotIn('compose',args)
                    if args[1]=='exec': self.assertIn(cid,args)
                self.assertEqual(calls[-1],['docker','stop','--time','10',cid])

    def test_success_restores_only_new_container_and_removes_it(self):
        self.run_mock_restore()

    def test_mismatch_stops_isolated_container_without_passing_report(self):
        self.run_mock_restore(mismatch=True)


if __name__=='__main__':
    unittest.main()
