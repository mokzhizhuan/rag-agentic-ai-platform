"""Offline cross-surface integration, using existing synthetic test seams."""
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import patch
import time
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.db import connection
from django.test import TransactionTestCase, TestCase, override_settings
from rest_framework.test import APIClient
from enterprise_workflows import schema_five_integration_test as five
from ai_frameworks.evaluation import quality_integration_test as quality
from core.test_people import ADMIN, signed_in
from knowledge.models import KnowledgeDocument


class SignedRouteTests(TestCase):
    @override_settings(KEYCLOAK_ISSUER='https://synthetic.example/realms/test', KEYCLOAK_AUDIENCE='synthetic-api')
    def test_signed_token_owner_scope_across_routes(self):
        self.assertEqual(connection.settings_dict['NAME'], 'test_ragdb')
        from core.authentication import TokenUser
        from artifacts.jobs import GenerationJob
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        owner, other = 'phase1611-signed-a', 'phase1611-signed-b'
        job = GenerationJob.objects.create(owner_sub=owner, prompt='Synthetic', provider='ollama', output_format='text', status='completed')
        def client(sub):
            token = jwt.encode(dict(sub=sub, iat=int(time.time()), realm_access=dict(roles=[ADMIN]), iss='https://synthetic.example/realms/test', aud='synthetic-api', exp=int(time.time())+300),key,algorithm='RS256')
            c=APIClient(); c.credentials(HTTP_AUTHORIZATION='Bearer '+token); return c
        path='/api/artifacts/jobs/'+str(job.pk)+'/'
        life='/api/lifecycle/activities/generation/'+str(job.pk)+'/'
        with patch('core.authentication._jwks_client.get_signing_key_from_jwt',return_value=SimpleNamespace(key=key.public_key())), patch.dict('os.environ',{'RAG_PHASE13_QUOTAS':'0'}):
            for url in (path,life):
                self.assertEqual(client(owner).get(url).status_code,200)
                self.assertEqual(client(other).get(url).status_code,404)
                self.assertIn(APIClient().get(url).status_code,(401,403))


class WorkflowSurfaceTests(TransactionTestCase):
    # Borrow fixture methods, not the original test methods.
    def setUp(self):
        five.SchemaFiveTests.setUp(self)
        for client, owner in ((self.client, five.legacy.OWNER), (self.other, five.legacy.OTHER)):
            client.force_authenticate(user=signed_in(owner, ADMIN))  # Quality records need more than an ordinary user.
    mock=five.SchemaFiveTests.mock
    document=five.SchemaFiveTests.document
    reference=five.SchemaFiveTests.reference
    outcome=five.SchemaFiveTests.outcome
    make_run=five.SchemaFiveTests.make_run
    tick=five.SchemaFiveTests.tick
    approve=five.SchemaFiveTests.approve
    version=five.SchemaFiveTests.version
    submit_export=five.SchemaFiveTests.submit_export
    complete=five.SchemaFiveTests.complete
    url=five.SchemaFiveTests.url

    def test_export_hash_and_lifecycle_agree(self):
        run,row=self.complete()
        life='/api/lifecycle/activities/'
        prov='/api/quality-provenance/workflows/'+str(run.pk)+'/artifact/'
        workflow=life+'workflow/'+str(run.pk)+'/'
        generation=life+'generation/'+str(row.job_id)+'/'
        for url,other_kind,other_id in ((workflow,'generation',row.job_id),(generation,'workflow',run.pk)):
            r=self.client.get(url); self.assertEqual(r.status_code,200)
            self.assertEqual(r.data['activity']['status'],'completed')
            self.assertEqual(r.data['related'],[{'kind':other_kind,'id':str(other_id)}])
            self.assertEqual(self.other.get(url).status_code,404)
        downloaded=self.client.get(self.url(run,'artifact/'))
        self.assertEqual(downloaded.status_code,200)
        metadata=self.client.get(prov); self.assertEqual(metadata.status_code,200)
        self.assertEqual(metadata.data['verification'],'verified_current_records')
        self.assertEqual(metadata.data['artifact']['sha256'],sha256(downloaded.content).hexdigest())
        self.assertEqual(self.other.get(prov).status_code,404)

    def test_revoked_export_does_not_rewrite_execution_history(self):
        run,row=self.complete(); self.doc_a.delete()
        detail=self.client.get(self.url(run)); self.assertEqual(detail.status_code,200)
        self.assertTrue(detail.data['output_unavailable'])
        self.assertEqual(self.client.get(self.url(run,'artifact/')).status_code,404)
        p=self.client.get('/api/quality-provenance/workflows/'+str(run.pk)+'/artifact/')
        self.assertEqual(p.status_code,200); self.assertEqual(p.data['verification'],'unavailable')
        l=self.client.get('/api/lifecycle/activities/workflow/'+str(run.pk)+'/')
        self.assertEqual(l.status_code,200); self.assertEqual(l.data['activity']['status'],'completed')


class QualitySurfaceTests(TransactionTestCase):
    def setUp(self):
        quality.QualityIntegrationTests.setUp(self)
        for client, owner in ((self.client, quality.OWNER), (self.other, quality.OTHER)):
            client.force_authenticate(user=signed_in(owner, ADMIN))
    make_doc=quality.QualityIntegrationTests.make_doc
    make_case=quality.QualityIntegrationTests.make_case
    publish=quality.QualityIntegrationTests.publish
    body=quality.QualityIntegrationTests.body
    submit=quality.QualityIntegrationTests.submit
    fake_capture=quality.QualityIntegrationTests.fake_capture

    def test_quality_execution_lifecycle_and_review_agree(self):
        ds=self.publish(); job=self.submit(ds)
        self.assertTrue(quality.process_one()); self.assertFalse(quality.process_one())
        ident=job['id']; lifecycle='/api/lifecycle/activities/quality/'+ident+'/'
        detail=self.client.get(lifecycle); self.assertEqual(detail.status_code,200)
        self.assertEqual(detail.data['activity']['status'],'completed')
        review='/api/quality-provenance/evaluations/'
        result=self.client.get(review,{'kind':'quality','id':ident}); self.assertEqual(result.status_code,200)
        self.assertEqual(result.data['items'][0]['deterministic_status'],'pass')
        self.assertEqual(self.other.get(lifecycle).status_code,404)
        self.assertEqual(self.other.get(review,{'kind':'quality','id':ident}).status_code,404)
