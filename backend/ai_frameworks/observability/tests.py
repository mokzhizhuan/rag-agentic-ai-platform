from unittest.mock import patch
from types import SimpleNamespace
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate
from .models import Execution
from .privacy import sanitize_metadata
from .views import overview, export_run
from core.test_people import ADMIN, people


@people()
class ObservabilityTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.run = Execution.objects.create(owner_sub='owner-a', source='chat',
            started_at=timezone.now(), ended_at=timezone.now(),
            metadata={'engine':'custom','provider':'synthetic','status':'success'})

    def request(self, method, owner, data=None):
        req = getattr(self.factory, method)('/api/observability/', data or {}, format='json')
        force_authenticate(req, user=SimpleNamespace(sub=owner, is_authenticated=True, roles=[ADMIN]))
        return req

    def test_privacy(self):
        self.assertEqual(sanitize_metadata({'engine':'custom','question':'secret',
            'execution_path':['router','secret'], 'duration_ms':float('nan')}),
            {'engine':'custom','execution_path':['router']})

    def test_owner_list(self):
        self.assertEqual(overview(self.request('get','owner-b')).data['runs'], [])
        self.assertEqual(len(overview(self.request('get','owner-a')).data['runs']), 1)

    @patch('ai_frameworks.observability.views.is_tracing_enabled', return_value=True)
    @patch('ai_frameworks.observability.views.get_tracing_config', return_value={'configured':True})
    @patch('ai_frameworks.observability.views.submit_trace', return_value='00000000-0000-0000-0000-000000000001')
    def test_export_once_and_isolation(self, submit, config, enabled):
        self.assertEqual(export_run(self.request('post','owner-b',{'confirm':True}), self.run.pk).status_code,404)
        self.assertEqual(export_run(self.request('post','owner-a',{'confirm':True}), self.run.pk).status_code,200)
        self.assertEqual(export_run(self.request('post','owner-a',{'confirm':True}), self.run.pk).status_code,409)
        submit.assert_called_once()

    @patch('ai_frameworks.observability.views.is_tracing_enabled', return_value=True)
    @patch('ai_frameworks.observability.views.get_tracing_config', return_value={'configured':True})
    @patch('ai_frameworks.observability.views.DAILY_LIMIT', 0)
    @patch('ai_frameworks.observability.views.submit_trace')
    def test_quota(self, submit, config, enabled):
        self.assertEqual(export_run(self.request('post','owner-a',{'confirm':True}), self.run.pk).status_code,429)
        submit.assert_not_called()


    @patch('ai_frameworks.observability.views.is_langfuse_enabled', return_value=True)
    @patch('ai_frameworks.observability.views.get_langfuse_config', return_value={'configured':True})
    @patch('ai_frameworks.observability.views.submit_langfuse_trace', return_value='a'*32)
    @patch('ai_frameworks.observability.views.is_tracing_enabled', return_value=True)
    @patch('ai_frameworks.observability.views.get_tracing_config', return_value={'configured':True})
    @patch('ai_frameworks.observability.views.submit_trace', return_value='b'*32)
    def test_independent_exports(self, smith, sc, se, fuse, fc, fe):
        from .models import ExecutionExport
        self.assertEqual(export_run(self.request('post','owner-b',{'confirm':True}), self.run.pk, 'langfuse').status_code,404)
        self.assertEqual(export_run(self.request('post','owner-a',{}), self.run.pk, 'langfuse').status_code,400)
        self.assertEqual(export_run(self.request('post','owner-a',{'confirm':True}), self.run.pk, 'langfuse').status_code,200)
        self.assertEqual(export_run(self.request('post','owner-a',{'confirm':True}), self.run.pk, 'langfuse').status_code,409)
        self.assertEqual(export_run(self.request('post','owner-a',{'confirm':True}), self.run.pk).status_code,200)
        self.assertEqual(ExecutionExport.objects.filter(execution=self.run).count(),2)
        smith.assert_called_once()
        fuse.assert_called_once()
        self.assertEqual(overview(self.request('get','owner-a')).data['runs'][0]['exports']['langfuse']['trace_id'],'a'*32)

    @patch('ai_frameworks.observability.views.is_langfuse_enabled', return_value=True)
    @patch('ai_frameworks.observability.views.get_langfuse_config', return_value={'configured':True})
    @patch('ai_frameworks.observability.views.submit_langfuse_trace', side_effect=RuntimeError('private'))
    def test_failed_export_reservation(self, submit, config, enabled):
        from .models import ExecutionExport
        response = export_run(self.request('post','owner-a',{'confirm':True}), self.run.pk, 'langfuse')
        self.assertEqual(response.status_code,502)
        self.assertNotIn('private', str(response.data))
        self.assertEqual(ExecutionExport.objects.get(execution=self.run,provider='langfuse').export_state,'failed')
        self.assertEqual(export_run(self.request('post','owner-a',{'confirm':True}), self.run.pk, 'langfuse').status_code,409)
        submit.assert_called_once()

    @patch('ai_frameworks.observability.views.is_langfuse_enabled', return_value=True)
    @patch('ai_frameworks.observability.views.get_langfuse_config', return_value={'configured':True})
    @patch('ai_frameworks.observability.views.submit_langfuse_trace')
    @patch('ai_frameworks.observability.views.MONTHLY_LIMIT', 1)
    def test_provider_quota(self, submit, config, enabled):
        from .models import ExecutionExport
        ExecutionExport.objects.create(execution=self.run,provider='langfuse',attempted_at=timezone.now())
        other = Execution.objects.create(owner_sub='owner-b',source='chat',started_at=timezone.now(),ended_at=timezone.now())
        self.assertEqual(export_run(self.request('post','owner-b',{'confirm':True}),other.pk,'langfuse').status_code,429)
        submit.assert_not_called()

    @patch('ai_frameworks.observability.views.is_langfuse_enabled', return_value=False)
    @patch('ai_frameworks.observability.views.submit_langfuse_trace')
    def test_disabled_langfuse(self, submit, enabled):
        self.assertEqual(export_run(self.request('post','owner-a',{'confirm':True}),self.run.pk,'langfuse').status_code,403)
        submit.assert_not_called()
