import json
from datetime import timedelta
from urllib.parse import parse_qs,urlsplit
from unittest import skipUnless
from unittest.mock import patch
import httpx
from cryptography.fernet import Fernet
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection
from django.http import Http404
from django.test import override_settings,SimpleTestCase
from django.urls import reverse
from django.utils import timezone
from analytics.providers import AnalyticsClient,SCOPE,AnalyticsError
from analytics.models import AnalyticsConnection,AnalyticsAttempt
from analytics import services
from audits.models import AuditJob
from audits.worker import claim_next,run_job,worker_lock
from tests.test_reporting import ReportFixtures
from workspace.models import Membership

KEY=Fernet.generate_key().decode()
SETTINGS={'DEBUG':True,'GOOGLE_ANALYTICS_CLIENT_ID':'test-ga-client','GOOGLE_ANALYTICS_CLIENT_SECRET':'test-private-ga-secret','GOOGLE_ANALYTICS_REDIRECT_URI':'http://127.0.0.1:8000/integrations/analytics/callback/','GOOGLE_ANALYTICS_ENCRYPTION_KEY':KEY}
TOKEN={'access_token':'private-ga-access','refresh_token':'private-ga-refresh','scope':SCOPE,'expires_in':3600,'token_type':'Bearer'}


def handler(request):
    if '/accountSummaries' in request.url.path: return httpx.Response(200,json={'accountSummaries':[{'propertySummaries':[{'property':'properties/123','displayName':'Proyecto'}]}]})
    if '/dataStreams' in request.url.path: return httpx.Response(200,json={'dataStreams':[{'webStreamData':{'defaultUri':'https://tienda.example/'}}]})
    body=json.loads(request.content)
    if request.url.path.endswith(':checkCompatibility'):
        return httpx.Response(200,json={key:[{meta:{'apiName':item['name']},'compatibility':'COMPATIBLE'} for item in body[items]] for key,meta,items in [('dimensionCompatibilities','dimensionMetadata','dimensions'),('metricCompatibilities','metricMetadata','metrics')]})
    dimensions=body['dimensions'];metrics=body['metrics']
    return httpx.Response(200,json={'dimensionHeaders':dimensions,'metricHeaders':[{'name':item['name'],'type':'TYPE_FLOAT'} for item in metrics],
        'rows':[{'dimensionValues':[{'value':'purchase' if dimensions[0]['name']=='eventName' else '/productos/'} for item in dimensions],'metricValues':[{'value':'3'} for item in metrics]}],
        'rowCount':1,'metadata':{'currencyCode':'MXN','timeZone':'America/Mexico_City','subjectToThresholding':True}})

@override_settings(**SETTINGS)
class AnalyticsTests(ReportFixtures):
    def connect(self): return AnalyticsConnection.objects.create(project=self.project,authorized_by=self.admin,sealed_credentials=services.seal(services.tokens(TOKEN)),checked_domain=self.project.domain,selected_property='properties/123',properties={'items':[],'partial':False})
    def dates(self):
        end=timezone.now().date()-timedelta(days=3);return end-timedelta(days=27),end
    def test_contract_checks_compatibility_and_filters_exact_host_and_channel(self):
        calls=[]
        def capture(request): calls.append(request);return handler(request)
        client=AnalyticsClient(transport=httpx.MockTransport(capture))
        data=client.report('secret','properties/123','tienda.example',*self.dates(),'commerce')
        self.assertEqual(len(calls),2)
        body=json.loads(calls[1].content)
        self.assertEqual(body['dimensionFilter']['andGroup']['expressions'][0]['filter']['stringFilter']['value'],'tienda.example')
        self.assertEqual(body['dimensionFilter']['andGroup']['expressions'][1]['filter']['stringFilter']['value'],'Organic Search')
        self.assertEqual(data['metadata']['currencyCode'],'MXN');self.assertTrue(data['metadata']['subjectToThresholding'])
        self.assertIn('purchaseRevenue',data['rows'][0]['metrics'])
    def test_incompatible_metrics_and_wrong_stream_stop_without_report(self):
        client=AnalyticsClient(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={})))
        with self.assertRaises(AnalyticsError): client.report('secret','properties/123','tienda.example',*self.dates(),'summary')
        with self.assertRaises(AnalyticsError): client.verify_property('secret','properties/123','other.example')
    def test_empty_rows_are_not_zero_and_wrong_headers_are_rejected(self):
        def empty(request):
            if request.url.path.endswith(':checkCompatibility'): return handler(request)
            body=json.loads(request.content)
            return httpx.Response(200,json={'dimensionHeaders':body['dimensions'],'metricHeaders':body['metrics'],'metadata':{'emptyReason':'No data'}})
        result=AnalyticsClient(transport=httpx.MockTransport(empty)).report('secret','properties/123','tienda.example',*self.dates(),'summary')
        self.assertEqual(result['rows'],[]);self.assertEqual(result['metadata']['emptyReason'],'No data')
    def test_states_are_hashed_session_bound_one_use_and_connection_is_encrypted(self):
        url=services.begin(self.admin,self.project.pk,'session');state=parse_qs(urlsplit(url).query)['state'][0]
        self.assertNotEqual(AnalyticsAttempt.objects.get().state_digest,state)
        with self.assertRaises(AnalyticsError): services.consume(self.admin,state,'wrong')
        attempt=services.consume(self.admin,state,'session')
        with self.assertRaises(AnalyticsError): services.consume(self.admin,state,'session')
        with patch('analytics.services.AnalyticsClient') as provider:
            provider.return_value.exchange.return_value=TOKEN;provider.return_value.properties.return_value={'items':[{'id':'properties/123','name':'Not yet checked'}],'partial':False}
            saved=services.complete(self.admin,attempt,'code')
        self.assertNotIn(TOKEN['access_token'],saved.sealed_credentials)
        self.assertEqual(saved.properties['items'],[])
        self.assertEqual(services.unseal(saved)['refresh_token'],TOKEN['refresh_token'])
    def test_selection_rechecks_authorization_and_caches_only_selected_property(self):
        self.connect()
        provider=AnalyticsClient(transport=httpx.MockTransport(handler))
        with patch('analytics.services.AnalyticsClient',return_value=provider): saved=services.select(self.admin,self.project.pk,'123')
        self.assertEqual(saved.selected_property,'properties/123')
        self.assertEqual(saved.properties['items'],[{'id':'properties/123','name':'Proyecto'}])
        with self.assertRaises(PermissionDenied): services.begin(self.reader,self.project.pk,'session')
    def test_refresh_preserves_refresh_token_and_binds_client(self):
        row=self.connect();data=services.unseal(row);data['expires_at']=0;row.sealed_credentials=services.seal(data);row.save()
        with patch('analytics.services.AnalyticsClient') as provider:
            provider.return_value.refresh.return_value={'access_token':'new-private-token','token_type':'Bearer','expires_in':3600}
            self.assertEqual(services.access_token(row.pk),'new-private-token')
        row.refresh_from_db();self.assertEqual(services.unseal(row)['refresh_token'],TOKEN['refresh_token'])
        with self.settings(GOOGLE_ANALYTICS_CLIENT_ID='other'),self.assertRaises(AnalyticsError): services.access_token(row.pk)
    def test_callback_no_login_has_no_code_in_next_and_denial_consumes_state(self):
        response=self.client.get(reverse('analytics_callback'),{'code':'private-code'})
        self.assertEqual(response['Location'],reverse('login'));self.assertEqual(response['Referrer-Policy'],'no-referrer')
        self.client.force_login(self.admin);response=self.client.post(reverse('analytics_connect',args=[self.project.pk]));state=parse_qs(urlsplit(response['Location']).query)['state'][0]
        response=self.client.get(reverse('analytics_callback'),{'state':state,'error':'denied'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(self.client.get(reverse('analytics_callback'),{'state':state,'code':'code'}).status_code,400)
    def test_disconnect_fences_inflight_oauth_and_removes_credentials(self):
        state=parse_qs(urlsplit(services.begin(self.admin,self.project.pk,'session')).query)['state'][0];attempt=services.consume(self.admin,state,'session')
        def exchange(code): services.disconnect(self.admin,self.project.pk);return TOKEN
        with patch('analytics.services.AnalyticsClient') as provider:
            provider.return_value.exchange.side_effect=exchange;provider.return_value.properties.return_value={'items':[],'partial':False}
            with self.assertRaises(AnalyticsError): services.complete(self.admin,attempt,'code')
        self.assertFalse(AnalyticsConnection.objects.exists())
    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_worker_saves_four_sets_without_tiendanube_and_reads_are_isolated(self):
        self.connect();job,_=services.enqueue(self.editor,self.project.pk,*self.dates())
        with patch('analytics.services.AnalyticsClient',return_value=AnalyticsClient(transport=httpx.MockTransport(handler))),worker_lock() as guard: run_job(guard,claim_next(guard))
        job.refresh_from_db();self.assertEqual(job.status,'succeeded',job.message)
        self.assertEqual(set(job.analytics_import.datasets),{'summary','landing','events','commerce'})
        self.client.force_login(self.reader);response=self.client.get(reverse('analytics_report',args=[self.project.pk,job.pk]))
        self.assertContains(response,'America/Mexico_City');self.assertNotContains(response,TOKEN['access_token'])
        self.client.force_login(self.other);self.assertEqual(self.client.get(reverse('analytics_report',args=[self.project.pk,job.pk])).status_code,404)
    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_worker_discards_response_after_disconnect_cancel_or_permission_loss(self):
        for scenario in ['disconnect','cancel','permission']:
            self.connect();job,_=services.enqueue(self.admin,self.project.pk,*self.dates())
            def late(*args):
                if scenario=='disconnect': services.disconnect(self.admin,self.project.pk)
                if scenario=='cancel': AuditJob.objects.filter(pk=job.pk).update(cancel_requested=True)
                if scenario=='permission': Membership.objects.filter(user=self.admin,organization=self.org).update(role='member')
                return {'rows':[],'metadata':{},'metrics':[]}
            with patch('analytics.services.AnalyticsClient') as provider,worker_lock() as guard:
                provider.return_value.properties.return_value={'items':[{'id':'properties/123'}],'partial':False}
                provider.return_value.report.side_effect=late
                run_job(guard,claim_next(guard))
            job.refresh_from_db();self.assertIn(job.status,['failed','cancelled']);self.assertEqual(job.analytics_import.datasets,{})
            Membership.objects.filter(user=self.admin,organization=self.org).update(role='admin');AnalyticsConnection.objects.filter(project=self.project).delete()
    def test_analytics_can_be_reported_without_converting_sessions_to_clicks(self):
        from reporting.snapshot import build
        self.connect();job,_=services.enqueue(self.editor,self.project.pk,*self.dates())
        snapshot=job.analytics_import
        snapshot.datasets={'summary':{'rows':[{'keys':[],'metrics':{'sessions':7,'activeUsers':5}}],'metrics':['sessions','activeUsers'],'metadata':{'timeZone':'Europe/Madrid'}}}
        snapshot.save();data=build(job)
        self.assertEqual(data['cards'][0]['value'],7)
        self.assertNotIn('clicks',data['analytics_tables'][0]['rows'][0]['metrics'])
        self.assertTrue(any('No se equiparan' in value for value in data['limits']))
