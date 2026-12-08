"""Offline helper tests; no Docker, real repository credentials or live DB required."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import backup
import common
import docker_validation as helper
import gate
import regression


class OfflineValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_plan_is_same_as_original_regression_and_backup(self):
        plan=helper.plan()
        self.assertEqual({group['label']:group['modules'] for group in plan['unit']},regression.UNIT)
        self.assertEqual({group['label']:group['modules'] for group in plan['django']},regression.DJANGO)
        self.assertEqual(plan['backend'],regression.BACKEND)
        self.assertEqual(plan['sql']['TABLES'],backup.TABLES_SQL)
        self.assertEqual(plan['preflight'],regression.PREFLIGHT)
        self.assertEqual(plan['idle'],regression.IDLE)
        self.assertEqual(len(plan['frontend_groups']),4)

    def test_audit_uses_exact_tracked_list_without_git_or_docker(self):
        (self.root/'tracked.bin').write_bytes(b'example.py\0')
        (self.root/'example.py').write_text('print(1)')
        with patch.object(helper,'WORK',self.root),patch.object(common,'ROOT',self.root),patch.object(common,'command',side_effect=AssertionError('No host command')):
            result=helper.audit()
            self.assertEqual(result['tracked_files'],1)
            self.assertEqual(result['credential_candidates'],[])
            self.assertEqual(result['private_paths'],[])
            (self.root/'tracked.bin').write_bytes(b'../outside\0')
            with self.assertRaises(common.ReleaseError): helper.audit()

    def write_snapshot(self, directory):
        directory.mkdir(parents=True)
        tables={'public.chat_agentrun':1,'public.chat_agentapproval':0,'public.chat_agentevent':2,
                'public.knowledge_knowledgechunk':1,'public.knowledge_knowledgedocument':1,
                'public.django_migrations':30,'public.artifacts_generationjob':0}
        data={'ragdb-tables': '\n'.join(json.dumps(row) for row in tables.items()),
              'ragdb-extensions':'["vector","0.8.7"]','ragdb-vector':'[768,1]',
              'ragdb-cosine':'t','ragdb-media':'["knowledge","knowledge/a.txt"]',
              'keycloak-tables':'["public.user_entity",1]\n["public.realm",1]',
              'keycloak-extensions':'["plpgsql","1.0"]'}
        for name,text in data.items(): (directory/(name+'.txt')).write_text(text)

    def prepare_capture(self):
        self.write_snapshot(self.root/'.capture'/'before')
        self.write_snapshot(self.root/'.capture'/'after')
        meta={'source':{'head':'a'*40,'tree':'b'*40,'branch':'phase11-agentic-ai'},
              'postgres_image':'sha256:'+'c'*64,'langflow_image':'sha256:'+'d'*64}
        common.write_json(self.root/'capture-meta.json',meta)
        with zipfile.ZipFile(self.root/'source.zip','w') as archive:
            archive.comment=meta['source']['head'].encode(); archive.writestr('README.md','synthetic')
        for db in backup.DATABASES: (self.root/(db+'.dump')).write_bytes(b'PGDMP fixture')
        fixtures=self.root/'fixtures'; fixtures.mkdir()
        (fixtures/'.env').write_text('synthetic')
        secrets=fixtures/'secrets';secrets.mkdir()
        for name in common.SECRET_FILES: (secrets/name).write_bytes(b'')
        backup.create_host_tar(self.root/'config.tar',[(fixtures/'.env','.env'),(secrets,'secrets')])
        media=fixtures/'media'/'knowledge';media.mkdir(parents=True);(media/'a.txt').write_text('synthetic')
        backup.create_host_tar(self.root/'media.tar',[(media.parent,'media')])
        db=fixtures/'langflow.db'
        conn=sqlite3.connect(db)
        try:
            with conn: conn.execute('CREATE TABLE flow(id INTEGER)')
        finally: conn.close()
        backup.create_host_tar(self.root/'langflow.tar',[(db,'langflow.db')])

    def test_snapshot_rejects_wrong_cosine(self):
        directory=self.root/'snapshot';self.write_snapshot(directory)
        self.assertEqual(helper.snapshot(directory)[0]['ragdb']['vector_dimensions'],[[768,1]])
        (directory/'ragdb-cosine.txt').write_text('f')
        with self.assertRaises(common.ReleaseError): helper.snapshot(directory)

    def test_capture_manifest_verifies_archives_inventory_and_hashes(self):
        self.prepare_capture()
        with patch.object(helper,'WORK',self.root):
            report=helper.capture_manifest()
            self.assertEqual(set(report['files']),set(backup.PAYLOADS))
            self.assertEqual(report['media_reference_count'],1)
            self.assertEqual(report['langflow_sqlite']['integrity'],'ok')
            self.assertEqual(report['files']['ragdb.dump']['sha256'],common.sha256(self.root/'ragdb.dump'))
            common.write_json(self.root/'manifest.json',report)
            self.assertEqual(backup.verify_payloads(self.root)[1],report)
            (self.root/'.capture'/'after'/'keycloak-tables.txt').write_text('["public.user_entity",2]\n["public.realm",1]')
            with self.assertRaises(common.ReleaseError): helper.capture_manifest()

    def test_restored_report_validates_recovered_inventory(self):
        self.prepare_capture()
        with patch.object(helper,'WORK',self.root): manifest=helper.capture_manifest()
        common.write_json(self.root/'manifest.json',manifest)
        work=self.root/'work';work.mkdir();self.write_snapshot(work/'restored')
        original=backup.verify_payloads
        with patch.object(helper,'WORK',work),patch.object(backup,'verify_payloads',side_effect=lambda _:original(self.root)):
            self.assertEqual(helper.verify_before_restore(),manifest)
            report=helper.restored_report()
            self.assertEqual(report['status'],'pass')
            self.assertEqual(report['manifest_sha256'],common.sha256(self.root/'manifest.json'))
            self.assertEqual(report['databases'],manifest['databases'])
            (work/'restored'/'ragdb-media.txt').write_text('["knowledge","missing.txt"]')
            with self.assertRaises(common.ReleaseError): helper.restored_report()

if __name__=='__main__': unittest.main()
