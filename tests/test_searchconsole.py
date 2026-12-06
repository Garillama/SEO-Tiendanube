from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs, urlsplit
import logging
import time
from unittest import skipUnless
from unittest.mock import patch

import httpx
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.http import Http404
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audits.models import AuditJob, QueueState
from audits.worker import claim_next, run_job, worker_lock
from searchconsole.models import OAuthAttempt, SearchConnection, SearchImport
from searchconsole.providers import GoogleClient, SCOPE, TOKEN_URL, SearchError, authorization_url, configuration
from searchconsole.security import OAuthQueryFilter
from searchconsole.services import (access_token, begin, complete, consume, disconnect, enqueue,
    normalized_tokens, property_matches, refresh_properties, seal, unseal, validate_dates)
from workspace.models import Membership, Organization, Project, ProjectAccess

KEY = Fernet.generate_key().decode()
OPTIONS = dict(GOOGLE_SEARCH_CLIENT_ID='phase12-client', GOOGLE_SEARCH_CLIENT_SECRET='test-private-client-secret',
    GOOGLE_SEARCH_REDIRECT_URI='http://127.0.0.1:8000/integrations/google/callback/', GOOGLE_SEARCH_ENCRYPTION_KEY=KEY, DEBUG=True)
SITE = 'https://tienda.example/'
SITES = [{'siteUrl': SITE, 'permissionLevel': 'siteOwner'}]
TOKEN = {'access_token': 'test-private-access', 'refresh_token': 'test-private-refresh', 'scope': SCOPE, 'expires_in': 3600, 'token_type': 'Bearer'}


def dates():
    end = datetime.now(ZoneInfo('America/Los_Angeles')).date()-timedelta(days=3)
    return end-timedelta(days=27), end


def row(key=None):
    return {'keys': [key] if key is not None else [], 'clicks': 4, 'impressions': 100, 'ctr': .04, 'position': 3.5}


@override_settings(**OPTIONS)
class GoogleTransportTests(TestCase):
    def test_authorization_uses_readonly_offline_and_fixed_callback(self):
        result = urlsplit(authorization_url('random-state'))
        values = parse_qs(result.query)
        self.assertEqual(result.netloc, 'accounts.google.com')
        self.assertEqual(values['scope'], [SCOPE])
        self.assertEqual(values['access_type'], ['offline'])
        self.assertEqual(values['state'], ['random-state'])
        self.assertEqual(values['redirect_uri'], [OPTIONS['GOOGLE_SEARCH_REDIRECT_URI']])

    def test_redirect_validation_rejects_remote_http_and_bad_path(self):
        for uri in ['http://remote.example/integrations/google/callback/', 'https://good.example/wrong/', 'https://user:pass@good.example/integrations/google/callback/', OPTIONS['GOOGLE_SEARCH_REDIRECT_URI']+'?x=1']:
            with self.settings(GOOGLE_SEARCH_REDIRECT_URI=uri), self.assertRaises(SearchError):
                configuration()
        with self.settings(DEBUG=False), self.assertRaises(SearchError):
            configuration()

    def test_fixed_origins_encoded_property_and_request_contract(self):
        requests=[]
        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={'rows':[row('term')], 'responseAggregationType':'byProperty'})
        start, end = dates()
        result = GoogleClient(transport=httpx.MockTransport(handler)).analytics('secret', SITE, start, end, 'query')
        request = requests[0]
        self.assertEqual(request.url.host, 'www.googleapis.com')
        self.assertIn('https%3A%2F%2Ftienda.example%2F', request.url.raw_path.decode())
        self.assertEqual(request.headers['Authorization'], 'Bearer secret')
        import json
        body=json.loads(request.content)
        self.assertEqual(body['dataState'], 'final')
        self.assertEqual(body['type'], 'web')
        self.assertEqual(body['rowLimit'], 1000)
        self.assertEqual(result['rows'][0]['ctr_percent'], 4)

    def test_sites_excludes_unverified_and_keeps_restricted(self):
        entries = SITES + [{'siteUrl':'sc-domain:tienda.example','permissionLevel':'siteRestrictedUser'}, {'siteUrl':'https://other.example/','permissionLevel':'siteUnverifiedUser'}]
        client=GoogleClient(transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'siteEntry':entries})))
        self.assertEqual(len(client.sites('secret')),2)

    def test_http_failures_do_not_retry_or_expose_upstream(self):
        for status, code in [(400,'authorization'),(401,'authorization'),(403,'forbidden'),(429,'rate_limited'),(302,'unavailable'),(503,'unavailable')]:
            calls=[]
            def handler(request):
                calls.append(request)
                return httpx.Response(status,text='private-upstream-token')
            with self.assertRaises(SearchError) as error:
                GoogleClient(transport=httpx.MockTransport(handler)).exchange('private-code')
            self.assertEqual(error.exception.code,code)
            self.assertNotIn('private',str(error.exception))
            self.assertEqual(len(calls),1)

    def test_invalid_metrics_limits_and_response_aggregation_are_rejected(self):
        start,end=dates()
        samples=[{'rows':[dict(row('term'), ctr=2)]},{'rows':[dict(row('term'),clicks=True)]}, {'rows':[dict(row('term'),position=float('nan'))]}, {'rows':[row('term')]*1001}, {'rows':[row('term')], 'responseAggregationType':'byPage'}]
        for value in samples:
            # The deliberately non-JSON NaN is sent as a raw body for transport validation.
            import json
            raw=json.dumps(value).encode()
            client=GoogleClient(transport=httpx.MockTransport(lambda request:httpx.Response(200,content=raw)))
            with self.assertRaises(SearchError): client.analytics('secret',SITE,start,end,'query')

    def test_scope_refresh_and_client_binding(self):
        for data in [dict(TOKEN,scope='openid'),dict(TOKEN,refresh_token=''),dict(TOKEN,expires_in=True),dict(TOKEN,token_type=None)]:
            with self.assertRaises(SearchError): normalized_tokens(data)
        previous=normalized_tokens(TOKEN)
        result=normalized_tokens({'access_token':'rotated', 'expires_in':1800,'token_type':'Bearer'},previous)
        self.assertEqual(result['refresh_token'], TOKEN['refresh_token'])
        self.assertEqual(result['client_id'],OPTIONS['GOOGLE_SEARCH_CLIENT_ID'])

    def test_property_match_preserves_scope(self):
        for site in [SITE,'http://tienda.example/','sc-domain:tienda.example']:
            self.assertTrue(property_matches(site,'tienda.example'))
        for site in ['https://www.tienda.example/','sc-domain:example','https://tienda.example/blog/','https://tienda.example.evil/','https://tienda.example:443/','https://user@tienda.example/']:
            self.assertFalse(property_matches(site,'tienda.example'))

    def test_dates_bound_range_and_future(self):
        start,end=dates()
        validate_dates(start,end)
        for a,b in [(end,start),(end-timedelta(days=90),end),(start,end+timedelta(days=4)),(end-timedelta(days=600),end)]:
            with self.assertRaises(ValidationError): validate_dates(a,b)

    def test_native_date_inputs_use_iso_values_in_spanish_locale(self):
        from searchconsole.forms import ImportForm
        start,end=dates()
        html=ImportForm().as_p()
        self.assertIn('value="'+start.isoformat()+'"',html)
        self.assertIn('value="'+end.isoformat()+'"',html)

    def test_callback_query_is_redacted_from_access_logs(self):
        record=logging.LogRecord('django.server',logging.INFO,'',1,'"GET %s HTTP/1.1" %s',('/integrations/google/callback/?code=private-code&state=private-state','302'),None)
        OAuthQueryFilter().filter(record)
        self.assertNotIn('private',record.getMessage())
        self.assertIn('[redactado]',record.getMessage())


@override_settings(**OPTIONS)
class SearchConnectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        QueueState.objects.get_or_create(pk=1)
        users=get_user_model()
        cls.admin=users.objects.create_user(username='search-admin')
        cls.reader=users.objects.create_user(username='search-reader')
        cls.editor=users.objects.create_user(username='search-editor')
        cls.other=users.objects.create_user(username='search-other')
        cls.org=Organization.objects.create(name='Search A')
        cls.foreign=Organization.objects.create(name='Search B')
        Membership.objects.create(user=cls.admin,organization=cls.org,role='admin')
        Membership.objects.create(user=cls.other,organization=cls.foreign,role='admin')
        cls.project=Project.objects.create(organization=cls.org,name='Search project',domain='tienda.example')
        cls.foreign_project=Project.objects.create(organization=cls.foreign,name='Foreign',domain='other.example')
        for actor,role in [(cls.reader,'viewer'),(cls.editor,'editor')]:
            membership=Membership.objects.create(user=actor,organization=cls.org)
            ProjectAccess.objects.create(project=cls.project,membership=membership,role=role)

    def connect(self):
        return SearchConnection.objects.create(project=self.project,authorized_by=self.admin,
            sealed_credentials=seal(normalized_tokens(TOKEN)),properties=SITES,selected_property=SITE)

    def attempt(self, session='session'):
        state=parse_qs(urlsplit(begin(self.admin,self.project.pk,session)).query)['state'][0]
        return state

    def test_state_is_hashed_session_bound_single_use_and_expiring(self):
        state=self.attempt()
        saved=OAuthAttempt.objects.get()
        self.assertNotEqual(saved.state_digest,state)
        with self.assertRaises(SearchError): consume(self.admin,state,'other-session')
        attempt=consume(self.admin,state,'session')
        self.assertEqual(attempt.pk,saved.pk)
        with self.assertRaises(SearchError): consume(self.admin,state,'session')
        state=self.attempt()
        OAuthAttempt.objects.filter(state_digest=__import__('hashlib').sha256(state.encode()).hexdigest()).update(expires_at=timezone.now()-timedelta(seconds=1))
        with self.assertRaises(SearchError): consume(self.admin,state,'session')

    def test_only_admin_connects_and_cross_org_rejected_before_external_call(self):
        with patch('searchconsole.services.GoogleClient') as client:
            for actor in [self.reader,self.editor]:
                with self.assertRaises(PermissionDenied): begin(actor,self.project.pk,'session')
            with self.assertRaises(Http404): begin(self.other,self.project.pk,'session')
            client.assert_not_called()

    def test_complete_encrypts_tokens_filters_properties_and_never_exposes_credentials(self):
        attempt=consume(self.admin,self.attempt(),'session')
        with patch('searchconsole.services.GoogleClient') as client:
            client.return_value.exchange.return_value=TOKEN
            client.return_value.sites.return_value=SITES+[{'siteUrl':'https://other.example/','permissionLevel':'siteOwner'}]
            saved=complete(self.admin,attempt,'code')
        self.assertNotIn(TOKEN['access_token'],saved.sealed_credentials)
        self.assertEqual(unseal(saved)['refresh_token'],TOKEN['refresh_token'])
        self.assertEqual(saved.properties,SITES)
        self.client.force_login(self.reader)
        response=self.client.get(reverse('search_console',args=[self.project.pk]))
        self.assertEqual(response.status_code,200)
        for secret in [TOKEN['access_token'],TOKEN['refresh_token'],saved.sealed_credentials,OPTIONS['GOOGLE_SEARCH_CLIENT_SECRET']]:
            self.assertNotContains(response,secret)
        self.assertNotContains(response,'Conectar con Google')

    def test_disconnect_and_new_authorization_fence_inflight_response(self):
        attempt=consume(self.admin,self.attempt(),'session')
        def exchange(code):
            disconnect(self.admin,self.project.pk)
            return TOKEN
        with patch('searchconsole.services.GoogleClient') as client:
            client.return_value.exchange.side_effect=exchange
            client.return_value.sites.return_value=SITES
            with self.assertRaises(SearchError): complete(self.admin,attempt,'code')
        self.assertFalse(SearchConnection.objects.exists())
        attempt=consume(self.admin,self.attempt(),'session')
        self.attempt('second-session')
        with patch('searchconsole.services.GoogleClient') as client:
            client.return_value.exchange.return_value=TOKEN
            client.return_value.sites.return_value=SITES
            with self.assertRaises(SearchError): complete(self.admin,attempt,'code')

    def test_domain_or_permission_change_invalidates_callback(self):
        state=self.attempt()
        self.project.domain='changed.example'
        self.project.save()
        with self.assertRaises(SearchError): consume(self.admin,state,'session')
        self.project.domain='tienda.example'; self.project.save()
        state=self.attempt()
        Membership.objects.filter(user=self.admin).update(role='member')
        with self.assertRaises((Http404,PermissionDenied)): consume(self.admin,state,'session')

    def test_refresh_rotates_and_keeps_offline_credentials(self):
        saved=self.connect()
        values=unseal(saved); values['expires_at']=0
        saved.sealed_credentials=seal(values); saved.save()
        with patch('searchconsole.services.GoogleClient') as client:
            client.return_value.refresh.return_value={'access_token':'new-private-token','expires_in':1800,'token_type':'Bearer'}
            self.assertEqual(access_token(saved.pk),'new-private-token')
            client.return_value.refresh.assert_called_once_with(TOKEN['refresh_token'])
        saved.refresh_from_db()
        self.assertEqual(unseal(saved)['refresh_token'],TOKEN['refresh_token'])
        with self.settings(GOOGLE_SEARCH_CLIENT_ID='changed-client'),self.assertRaises(SearchError): access_token(saved.pk)

    def test_property_selection_rechecks_google_and_rejects_unrelated(self):
        saved=self.connect()
        with patch('searchconsole.services.GoogleClient') as client:
            client.return_value.sites.return_value=SITES
            with self.assertRaises(ValidationError): refresh_properties(self.admin,self.project.pk,'https://other.example/')
            self.assertEqual(refresh_properties(self.admin,self.project.pk,SITE).selected_property,SITE)
            client.return_value.sites.return_value=[]
            self.assertEqual(refresh_properties(self.admin,self.project.pk).selected_property,'')
        self.client.force_login(self.reader)
        response=self.client.post(reverse('search_properties',args=[self.project.pk]),{'action':'select','property':SITE})
        self.assertEqual(response.status_code,403)

    def test_callback_denial_replay_expired_login_and_no_referrer(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('search_connect',args=[self.project.pk]))
        state=OAuthAttempt.objects.get().state_digest
        # Actual state comes only from redirect, never from the stored digest.
        response=self.client.post(reverse('search_connect',args=[self.project.pk]))
        state=parse_qs(urlsplit(response['Location']).query)['state'][0]
        response=self.client.get(reverse('search_callback'),{'state':state,'error':'private-error'})
        self.assertEqual(response.status_code,302)
        self.assertNotIn('private',response['Location'])
        self.assertEqual(response['Referrer-Policy'],'no-referrer')
        self.assertEqual(self.client.get(reverse('search_callback'),{'state':state,'code':'private-code'}).status_code,400)
        self.client.logout()
        response=self.client.get(reverse('search_callback'),{'code':'private-code'})
        self.assertEqual(response['Location'],reverse('login'))
        self.assertIn('no-store',response['Cache-Control'])

    def test_callback_unexpected_errors_do_not_render_debug_page_or_code(self):
        self.client.force_login(self.admin)
        response=self.client.post(reverse('search_connect',args=[self.project.pk]))
        state=parse_qs(urlsplit(response['Location']).query)['state'][0]
        with patch('searchconsole.services.complete',side_effect=RuntimeError('private-upstream-token')):
            response=self.client.get(reverse('search_callback'),{'state':state,'code':'private-code'},follow=True)
        self.assertNotContains(response,'private-upstream-token')
        self.assertNotContains(response,'private-code')

    def test_all_mutations_require_csrf_and_no_get_side_effects(self):
        from django.test import Client
        client=Client(enforce_csrf_checks=True); client.force_login(self.admin)
        for name in ['search_connect','search_properties','search_disconnect']:
            url=reverse(name,args=[self.project.pk])
            self.assertEqual(client.post(url).status_code,403)
            self.assertEqual(self.client.get(url).status_code,302) # logged out -> login
        self.assertEqual(client.post(reverse('search_console',args=[self.project.pk])).status_code,403)

    def test_queue_uses_google_connection_without_tiendanube_and_viewers_cannot_import(self):
        saved=self.connect()
        job,created=enqueue(self.editor,self.project.pk,*dates())
        self.assertTrue(created)
        self.assertEqual(job.kind,'search')
        self.assertIsNone(job.source_connection)
        self.assertEqual(job.source_search_connection,saved)
        self.assertEqual(enqueue(self.admin,self.project.pk,*dates())[0].pk,job.pk)
        with self.assertRaises(PermissionDenied): enqueue(self.reader,self.project.pk,*dates())
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('search_report',args=[self.project.pk,job.pk])).status_code,404)

    def test_history_remains_after_disconnect_and_escapes_untrusted_query(self):
        self.connect()
        job,_=enqueue(self.admin,self.project.pk,*dates())
        snapshot=job.search_import
        snapshot.datasets={'queries':{'rows':[dict(row('<script>alert(1)</script>'),ctr_percent=4)],'row_limit':1000,'at_limit':False}}
        snapshot.save()
        disconnect(self.admin,self.project.pk)
        job.refresh_from_db(); self.assertIsNone(job.source_search_connection)
        self.client.force_login(self.reader)
        response=self.client.get(reverse('search_report',args=[self.project.pk,job.pk]))
        self.assertContains(response,'&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response,'<script>alert(1)</script>')
        self.assertContains(response,'todavía no terminó')
        self.assertNotContains(self.client.get(reverse('audit_job',args=[self.project.pk,job.pk])),'Ver diagnóstico SEO')

    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_worker_saves_four_datasets_and_summary_is_not_sum_of_query_rows(self):
        self.connect()
        job,_=enqueue(self.admin,self.project.pk,*dates())
        def handler(request):
            import json
            if request.method=='GET': return httpx.Response(200,json={'siteEntry':SITES})
            body=json.loads(request.content)
            dimension=body['dimensions']
            key=job.search_import.start_date.isoformat() if dimension==['date'] else 'term' if dimension else None
            return httpx.Response(200,json={'rows':[row(key)],'responseAggregationType':body['aggregationType']})
        real_client=GoogleClient(transport=httpx.MockTransport(handler))
        with patch('searchconsole.worker.GoogleClient',return_value=real_client),worker_lock() as guard:
            claimed=claim_next(guard); run_job(guard,claimed)
        job.refresh_from_db()
        self.assertEqual(job.status,'succeeded')
        self.assertEqual(job.pages_processed,4)
        self.assertEqual(job.search_import.datasets['totals']['rows'][0]['clicks'],4)
        self.assertEqual(set(job.search_import.datasets),{'totals','daily','queries','pages'})
        self.assertFalse(job.pages.exists())

    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_worker_discards_inflight_response_after_disconnect_and_revoked_access(self):
        for scenario in ['disconnect','cancel','role','domain','provider']:
            with self.subTest(scenario=scenario):
                self.project.domain='tienda.example'; self.project.save()
                Membership.objects.filter(user=self.admin).update(role='admin')
                self.connect()
                job,_=enqueue(self.admin,self.project.pk,*dates())
                def change(*args):
                    if scenario=='disconnect': disconnect(self.admin,self.project.pk)
                    if scenario=='cancel': AuditJob.objects.filter(pk=job.pk).update(cancel_requested=True)
                    if scenario=='role': Membership.objects.filter(user=self.admin).update(role='member')
                    if scenario=='domain': Project.objects.filter(pk=self.project.pk).update(domain='changed.example')
                    if scenario=='provider': raise SearchError('rate_limited')
                    return {'rows':[dict(row(),ctr_percent=4)],'at_limit':False,'row_limit':1}
                with patch('searchconsole.worker.GoogleClient') as client,worker_lock() as guard:
                    client.return_value.sites.return_value=SITES
                    client.return_value.analytics.side_effect=change
                    run_job(guard,claim_next(guard))
                job.refresh_from_db()
                self.assertIn(job.status,['failed','cancelled'])
                self.assertEqual(job.pages_processed,0)
                self.assertEqual(job.search_import.datasets,{})
                SearchConnection.objects.filter(project=self.project).delete()

    def test_csv_escapes_spreadsheet_formulas_and_checks_project_access(self):
        self.connect()
        job,_=enqueue(self.admin,self.project.pk,*dates())
        snapshot=job.search_import
        snapshot.datasets={'queries':{'rows':[dict(row('=HYPERLINK("https://evil.example/")'),ctr_percent=4)],'row_limit':1000,'at_limit':False}}
        snapshot.save()
        self.client.force_login(self.reader)
        response=self.client.get(reverse('search_export',args=[self.project.pk,job.pk]))
        self.assertEqual(response.status_code,200)
        import csv,io
        rows=list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertTrue(rows[1][7].startswith("'="))
        self.assertEqual(rows[1][0],SITE)
        self.assertEqual(rows[1][5],'queued')
        self.assertEqual(rows[1][10],'0.04')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('search_export',args=[self.project.pk,job.pk])).status_code,404)

    def snapshots(self):
        self.connect()
        start,end=dates()
        jobs=[]
        for a,b,clicks,ctr in [(start-timedelta(days=28),end-timedelta(days=28),0,.02),(start,end,8,.03)]:
            job,_=enqueue(self.admin,self.project.pk,a,b)
            job.status='succeeded';job.finished_at=timezone.now();job.save()
            snapshot=job.search_import
            snapshot.datasets={'totals':{'rows':[dict(row(),clicks=clicks,ctr=ctr,ctr_percent=ctr*100)]}}
            snapshot.save();jobs.append(job)
        return jobs

    def test_compare_uses_saved_property_totals_without_google_calls(self):
        left,right=self.snapshots()
        self.client.force_login(self.reader)
        with patch('searchconsole.services.GoogleClient') as client:
            response=self.client.get(reverse('search_compare',args=[self.project.pk]),{'left':left.pk,'right':right.pk})
            client.assert_not_called()
        self.assertEqual(response.status_code,200)
        metrics=response.context['metrics']
        self.assertEqual(metrics[0]['delta'],8)
        self.assertIsNone(metrics[0]['relative'])
        self.assertAlmostEqual(metrics[2]['delta'],1)
        self.assertContains(response,'puntos porcentuales')

    def test_compare_rejects_overlap_property_mismatch_missing_totals_and_other_project(self):
        left,right=self.snapshots()
        self.client.force_login(self.reader)
        url=reverse('search_compare',args=[self.project.pk])
        response=self.client.get(url,{'left':left.pk,'right':left.pk})
        self.assertContains(response,'sin solapamiento')
        snapshot=right.search_import
        snapshot.property_url='http://tienda.example/';snapshot.save()
        response=self.client.get(url,{'left':left.pk,'right':right.pk})
        self.assertEqual(response.context['metrics'],[])
        snapshot.property_url=SITE;snapshot.datasets={};snapshot.save()
        response=self.client.get(url,{'left':left.pk,'right':right.pk})
        self.assertContains(response,'ausencia de filas')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url,{'left':left.pk,'right':right.pk}).status_code,404)

    def test_inspection_rejects_urls_outside_selected_property(self):
        saved=self.connect()
        for url in ['https://other.example/p','http://tienda.example/p','https://user@tienda.example/p','https://tienda.example/p#section']:
            with self.assertRaises(ValidationError): enqueue(self.admin,self.project.pk,inspection_url=url)
        saved.selected_property='sc-domain:tienda.example';saved.save()
        job,_=enqueue(self.editor,self.project.pk,inspection_url='http://tienda.example/p')
        self.assertEqual(job.kind,'inspect')
        self.assertEqual(job.search_snapshot.inspection_url,'http://tienda.example/p')
        self.client.force_login(self.reader)
        response=self.client.post(reverse('search_inspect',args=[self.project.pk]),{'inspection_url':SITE+'p'})
        self.assertEqual(response.status_code,403)

    def test_inspection_transport_keeps_only_documented_index_fields(self):
        calls=[]
        def handler(request):
            calls.append(request)
            return httpx.Response(200,json={'inspectionResult':{'indexStatusResult':{'verdict':'PASS','coverageState':'Indexed','googleCanonical':SITE+'p','privateUnexpected':'not-stored'},'richResultsResult':{'verdict':'PASS'}}})
        result=GoogleClient(transport=httpx.MockTransport(handler)).inspect_url('secret',SITE,SITE+'p')
        import json
        self.assertEqual(calls[0].url.host,'searchconsole.googleapis.com')
        self.assertEqual(json.loads(calls[0].content)['siteUrl'],SITE)
        self.assertEqual(result['verdict'],'PASS')
        self.assertNotIn('privateUnexpected',result)
        self.assertNotIn('richResultsResult',result)

    def test_empty_rows_do_not_fabricate_zeros_and_row_limit_is_explicit(self):
        start,end=dates()
        client=GoogleClient(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={})))
        result=client.analytics('secret',SITE,start,end,'date')
        self.assertEqual(result['rows'],[])
        self.assertFalse(result['at_limit'])
        client=GoogleClient(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'rows':[row('term')]*1000})))
        self.assertTrue(client.analytics('secret',SITE,start,end,'query')['at_limit'])

    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_worker_inspection_persists_index_state_and_never_calls_analytics(self):
        self.connect()
        job,_=enqueue(self.admin,self.project.pk,inspection_url=SITE+'p')
        with patch('searchconsole.worker.GoogleClient') as client,worker_lock() as guard:
            client.return_value.sites.return_value=SITES
            client.return_value.inspect_url.return_value={'verdict':'PASS','coverageState':'Indexed'}
            run_job(guard,claim_next(guard))
            client.return_value.analytics.assert_not_called()
            client.return_value.inspect_url.assert_called_once_with(TOKEN['access_token'],SITE,SITE+'p')
        job.refresh_from_db()
        self.assertEqual(job.status,'succeeded')
        self.assertEqual(job.search_inspection.result['verdict'],'PASS')
        self.assertEqual(job.summary['inspection']['scope'],'google_indexed_version')
        self.client.force_login(self.reader)
        response=self.client.get(reverse('search_inspection_report',args=[self.project.pk,job.pk]))
        self.assertContains(response,'no solicita su indexación')
        self.assertContains(response,'PASS')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('search_inspection_report',args=[self.project.pk,job.pk])).status_code,404)

    @skipUnless(connection.vendor=='postgresql','El trabajador requiere PostgreSQL')
    def test_worker_permission_loss_and_partial_provider_failure_keep_only_saved_data(self):
        self.connect()
        job,_=enqueue(self.admin,self.project.pk,*dates())
        with patch('searchconsole.worker.GoogleClient') as client,worker_lock() as guard:
            client.return_value.sites.return_value=[]
            run_job(guard,claim_next(guard))
            client.return_value.analytics.assert_not_called()
        job.refresh_from_db();self.assertEqual(job.status,'failed')
        job,_=enqueue(self.admin,self.project.pk,*dates())
        with patch('searchconsole.worker.GoogleClient') as client,worker_lock() as guard:
            client.return_value.sites.return_value=SITES
            client.return_value.analytics.side_effect=[{'rows':[dict(row(),ctr_percent=4)],'at_limit':False,'row_limit':1},SearchError('rate_limited')]
            run_job(guard,claim_next(guard))
            self.assertEqual(client.return_value.analytics.call_count,2)
        job.refresh_from_db()
        self.assertEqual(job.status,'failed')
        self.assertEqual(job.pages_processed,1)
        self.assertEqual(set(job.search_import.datasets),{'totals'})
