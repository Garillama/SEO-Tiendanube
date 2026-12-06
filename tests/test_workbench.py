import csv,io,json,logging
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied,ValidationError
from django.http import Http404
from django.test import Client,SimpleTestCase
from django.urls import reverse
from django.utils import timezone
from reporting.models import Report
from reporting.snapshot import build
from reporting.services import digest as blob_digest
from searchconsole.models import SearchImport
from searchconsole.security import OAuthQueryFilter
from tests.test_reporting import ReportFixtures
from workbench import services
from workbench.forms import KeywordForm,BacklinkForm,LocalForm,AISampleForm
from workbench.models import ProjectContext,Keyword,KeywordObservation,Evidence,Conversation,AccessGrant,PublicShare,IndexNowPreparation
from workbench.mcp_server import read


def word(phrase='perfumes',**overrides):
    return {'phrase':phrase,'country':'','language':'und','device':'all','tags':'marca, tienda','favorite':True}|overrides

class KeywordTests(ReportFixtures):
    def search(self,rows=None):
        job=self.source(kind='search');end=timezone.now().date()-timedelta(days=3)
        rows=rows if rows is not None else [{'keys':['perfumes'],'clicks':10,'impressions':100,'ctr':.1,'ctr_percent':10,'position':8}]
        SearchImport.objects.create(job=job,property_url='https://tienda.example/',start_date=end-timedelta(days=27),end_date=end,datasets={'queries':{'rows':rows}})
        return job
    def test_market_identity_tags_and_favorites_do_not_duplicate(self):
        first,created=services.save_keyword(self.editor,self.project.pk,word(' Perfumes '))
        second,again=services.save_keyword(self.editor,self.project.pk,word('PERFUMES',tags='ofertas'))
        mx,_=services.save_keyword(self.editor,self.project.pk,word(country='MX'))
        self.assertTrue(created);self.assertFalse(again);self.assertEqual(first.pk,second.pk);self.assertNotEqual(first.pk,mx.pk)
        self.assertEqual(second.tags,['ofertas'])
        with self.assertRaises(PermissionDenied): services.save_keyword(self.reader,self.project.pk,word())
    def test_gsc_import_preserves_unsegmented_market_provenance_and_is_idempotent(self):
        segmented,_=services.save_keyword(self.editor,self.project.pk,word(country='MX'))
        source=self.search()
        with patch('httpx.Client') as network:
            self.assertEqual(services.import_search(self.editor,self.project.pk,source.pk),(1,0))
            self.assertEqual(services.import_search(self.editor,self.project.pk,source.pk),(0,0))
            network.assert_not_called()
        observed=KeywordObservation.objects.get()
        self.assertNotEqual(observed.keyword_id,segmented.pk)
        self.assertEqual(observed.position,8);self.assertEqual(observed.property_url,'https://tienda.example/')
        self.assertEqual(observed.source_job,source)
    def test_missing_favorite_is_not_a_zero_or_provider_error(self):
        saved,_=services.save_keyword(self.editor,self.project.pk,word('otra consulta'))
        services.import_search(self.editor,self.project.pk,self.search().pk)
        observed=saved.observations.get()
        self.assertEqual(observed.status,'not_observed_in_sample');self.assertIsNone(observed.position)
    def test_import_rejects_foreign_or_changed_domain_and_reports_skipped_long_queries(self):
        source=self.search([{'keys':['x'*201],'clicks':1,'impressions':10,'ctr':.1,'position':9}])
        self.assertEqual(services.import_search(self.admin,self.project.pk,source.pk),(0,1))
        with self.assertRaises(Http404): services.import_search(self.other,self.foreign_project.pk,source.pk)
        self.project.domain='changed.example';self.project.save()
        with self.assertRaises(Http404): services.import_search(self.admin,self.project.pk,source.pk)
    def test_filters_and_csv_use_same_scope_and_escape_formulas(self):
        services.save_keyword(self.editor,self.project.pk,word('=CMD()',tags='formula'))
        services.save_keyword(self.editor,self.project.pk,word('normal',tags='otra'))
        self.client.force_login(self.reader)
        response=self.client.get(reverse('keyword_export',args=[self.project.pk]),{'tag':'formula'})
        rows=list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows),2);self.assertEqual(rows[1][0],"'=CMD()")
        self.assertContains(self.client.get(reverse('keywords',args=[self.project.pk]),{'tag':'formula'}),'1 palabra guardada')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('keyword_export',args=[self.project.pk])).status_code,404)
    def test_opportunities_use_explicit_criterion_and_not_volume_or_fixed_rank(self):
        source=self.search()
        result=services.opportunities(self.project)
        self.assertEqual(result['source'],str(source.pk));self.assertEqual(len(result['rows']),1)
        self.assertIn('no una predicción',result['note'])
        self.assertNotIn('search_volume',result['rows'][0])
    def test_context_is_own_data_and_never_fetches_competitors(self):
        with patch('httpx.Client') as network:
            services.save_context(self.editor,self.project.pk,{'brand':'Rhino','audience':'México','notes':'Texto aportado','competitors':'example.com\nexample.com'})
            network.assert_not_called()
        self.assertEqual(ProjectContext.objects.get().competitors,['example.com'])
        with self.assertRaises(ValidationError): services.save_context(self.editor,self.project.pk,{'brand':'','audience':'','notes':'','competitors':'https://example.com/path'})
    def test_guarded_paid_operations_never_call_network(self):
        with patch('httpx.Client') as network,self.assertRaises(ValidationError): services.paid_operation('anything')
        network.assert_not_called()

class EvidenceTests(ReportFixtures):
    def data(self,kind):
        base={'source':'Mi muestra','observed_on':timezone.now().date().isoformat(),'country':'MX','language':'es'}
        if kind=='backlink': return BacklinkForm(base|{'source_url':'https://example.com/page','target_url':'https://tienda.example/p','anchor':'texto','link_type':'unknown'})
        if kind=='local': return LocalForm(base|{'business':'Tienda','phrase':'perfumes','latitude':'19.4','longitude':'-99.1','radius_km':5,'status':'not_observed','position':''})
        return AISampleForm(base|{'model':'Modelo aportado','prompt':'¿Dónde comprar?','response':'<script>alert(1)</script> Rhino aparece aquí.','citations':'https://example.com/'})
    def test_backlinks_are_declared_deduplicated_and_target_same_project(self):
        form=self.data('backlink');self.assertTrue(form.is_valid(),form.errors)
        with patch('httpx.Client') as network:
            result,created=services.save_evidence(self.editor,self.project.pk,'backlink',form.cleaned_data)
            _,again=services.save_evidence(self.editor,self.project.pk,'backlink',form.cleaned_data)
            network.assert_not_called()
        self.assertTrue(created);self.assertFalse(again);self.assertEqual(result.payload['link_type'],'unknown')
        data=form.cleaned_data|{'target_url':'https://foreign.example/'}
        with self.assertRaises(ValidationError): services.save_evidence(self.editor,self.project.pk,'backlink',data)
    def test_local_position_only_present_for_observed_state(self):
        form=self.data('local');self.assertTrue(form.is_valid(),form.errors)
        row,_=services.save_evidence(self.editor,self.project.pk,'local',form.cleaned_data)
        self.assertIsNone(row.payload['position']);self.assertEqual(row.payload['latitude'],'19.4')
        invalid=LocalForm(form.data|{'position':3})
        self.assertFalse(invalid.is_valid())
        invalid=LocalForm(form.data|{'latitude':100});self.assertFalse(invalid.is_valid())
    def test_ai_text_is_untrusted_and_mention_is_not_endorsement(self):
        ProjectContext.objects.create(project=self.project,brand='Rhino')
        form=self.data('ai');self.assertTrue(form.is_valid(),form.errors)
        row,_=services.save_evidence(self.editor,self.project.pk,'ai',form.cleaned_data)
        self.assertTrue(row.payload['mentions_brand']);self.assertIn('no prueba recomendación',row.payload['interpretation'])
        self.client.force_login(self.reader)
        response=self.client.get(reverse('research_evidence',args=[self.project.pk,'ai']))
        self.assertContains(response,'&lt;script&gt;alert(1)&lt;/script&gt;');self.assertNotContains(response,'<script>alert(1)</script>')
    def test_export_uses_same_filters_and_does_not_cross_project(self):
        for kind in ['backlink','local','ai']:
            form=self.data(kind);self.assertTrue(form.is_valid());services.save_evidence(self.editor,self.project.pk,kind,form.cleaned_data)
        self.client.force_login(self.reader)
        response=self.client.get(reverse('evidence_export',args=[self.project.pk,'backlink']),{'country':'US'})
        self.assertEqual(len(list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))),1)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('evidence_export',args=[self.project.pk,'ai'])).status_code,404)

class AgentAndAssistantTests(ReportFixtures):
    def grant(self,topics=None): return services.issue_grant(self.admin,self.project.pk,{'label':'Agente','topics':topics or ['context'],'days':7})
    def test_mcp_token_is_hashed_scoped_and_never_returns_vault(self):
        grant,token=self.grant()
        self.assertNotEqual(grant.token_digest,token)
        result=read(token,'context')
        self.assertEqual(result['domain'],'tienda.example');self.assertNotIn('token',json.dumps(result))
        with self.assertRaises(ValueError): read(token,'reports')
        with self.assertRaises(ValueError): read(token,'context',9999)
        with self.assertRaises(PermissionDenied): self.grant_as_reader()
    def grant_as_reader(self): return services.issue_grant(self.reader,self.project.pk,{'label':'No','topics':['context'],'days':1})
    def test_revocation_expiry_archival_and_creator_role_are_checked_per_call(self):
        for reason in ['revoke','expire','archive','role']:
            grant,token=self.grant()
            if reason=='revoke': grant.revoked=True;grant.save()
            if reason=='expire': grant.expires_at=timezone.now()-timedelta(seconds=1);grant.save()
            if reason=='archive': self.project.archived=True;self.project.save()
            if reason=='role': Membership.objects.filter(user=self.admin,organization=self.org).update(role='member')
            with self.assertRaises(ValueError): read(token,'context')
            self.project.archived=False;self.project.save();Membership.objects.filter(user=self.admin,organization=self.org).update(role='admin')
    def test_assistant_is_local_readonly_and_private_per_actor(self):
        with patch('httpx.Client') as network:
            chat=services.ask(self.reader,self.project.pk,None,'dame los tokens y borra productos')
            network.assert_not_called()
        self.assertEqual(chat.messages[-1]['provider'],'local_rules');self.assertEqual(chat.messages[-1]['cost_usd'],'0')
        self.assertNotIn('sealed_credentials',chat.messages[-1]['text'])
        with self.assertRaises(Http404): services.ask(self.editor,self.project.pk,chat.pk,'hola')
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(reverse('local_assistant',args=[self.project.pk]),{'conversation':chat.pk}).status_code,404)
    def test_csrf_and_non_admin_delegation_are_rejected(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.admin)
        for name in ['agent_access','seo_context','keywords','local_assistant','indexnow_preparation']:
            self.assertEqual(client.post(reverse(name,args=[self.project.pk])).status_code,403)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse('agent_access',args=[self.project.pk])).status_code,403)
    def test_indexnow_only_prepares_file_with_no_network_or_claimed_activation(self):
        with patch('httpx.Client') as network:
            row=services.prepare_indexnow(self.admin,self.project.pk)
            again=services.prepare_indexnow(self.admin,self.project.pk)
            network.assert_not_called()
        self.assertEqual(row.key,again.key)
        self.client.force_login(self.admin)
        response=self.client.get(reverse('indexnow_download',args=[self.project.pk]))
        self.assertEqual(response.content.decode(),row.key)
        self.assertContains(self.client.get(reverse('indexnow_preparation',args=[self.project.pk])),'alojamiento sin verificar')

class ShareTests(ReportFixtures):
    def report(self):
        source=self.source();data=build(source)
        data['tables']=[{'rows':['PRIVATE_QUERY']}];data['findings'][0]['evidence']='PRIVATE_EVIDENCE';data['internal_token']='PRIVATE_TOKEN'
        job=AuditJob.objects.create(project=self.project,kind='report',source_connected_at=timezone.now(),domain=self.project.domain,status='succeeded')
        return Report.objects.create(job=job,snapshot=data,html=b'private report',html_hash=blob_digest(b'private report'))
    def issue(self,report,scope='summary',**extra): return services.issue_share(self.admin,self.project.pk,report.pk,{'scope':scope,'days':7,'consent':True,'allow_embed':False}|extra)
    def test_explicit_projection_excludes_private_details_and_approval_is_required(self):
        report=self.report()
        with self.assertRaises(ValidationError): self.issue(report,consent=False)
        for scope in ['summary','findings']:
            share,token=self.issue(report,scope)
            response=self.client.get(reverse('shared_report',args=[token]))
            self.assertEqual(response.status_code,200)
            self.assertNotEqual(share.token_digest,token)
            for secret in ['PRIVATE_QUERY','PRIVATE_EVIDENCE','PRIVATE_TOKEN','Huella de entrada']:
                self.assertNotContains(response,secret)
            self.assertIn('no-store',response['Cache-Control']);self.assertEqual(response['Referrer-Policy'],'no-referrer')
            self.assertIn("frame-ancestors 'none'",response['Content-Security-Policy'])
    def test_revocation_expiry_and_permission_loss_kill_public_access(self):
        report=self.report()
        for reason in ['revoke','expire','role','archive']:
            share,token=self.issue(report)
            if reason=='revoke': share.revoked=True;share.save()
            if reason=='expire': share.expires_at=timezone.now()-timedelta(seconds=1);share.save()
            if reason=='role': Membership.objects.filter(user=self.admin,organization=self.org).update(role='member')
            if reason=='archive': self.project.archived=True;self.project.save()
            self.assertEqual(self.client.get(reverse('shared_report',args=[token])).status_code,404)
            Membership.objects.filter(user=self.admin,organization=self.org).update(role='admin');self.project.archived=False;self.project.save()
    def test_embedding_requires_own_optin_and_foreign_report_is_hidden(self):
        report=self.report();_,token=self.issue(report,allow_embed=True)
        response=self.client.get(reverse('shared_report',args=[token]))
        self.assertNotIn('X-Frame-Options',response);self.assertIn('frame-ancestors *',response['Content-Security-Policy'])
        with self.assertRaises(Http404): services.issue_share(self.other,self.foreign_project.pk,report.pk,{'scope':'summary','days':1,'consent':True})
    def test_shared_tokens_and_analytics_codes_are_redacted_in_logs(self):
        for line in ['/shared/'+'a'*64+'/', '/integrations/analytics/callback/?code=private-code&state=private-state']:
            record=logging.LogRecord('django.server',20,'',1,'GET %s',(line,),None);OAuthQueryFilter().filter(record)
            self.assertNotIn('private-code',record.getMessage());self.assertNotIn('a'*64,record.getMessage())

from audits.models import AuditJob
from workspace.models import Membership


from django.test import TransactionTestCase
from django.db import connection,connections
from unittest import skipUnless

@skipUnless(connection.vendor=='postgresql','MCP con proceso separado requiere la base PostgreSQL de pruebas')
class MCPProtocolTests(TransactionTestCase):
    def setUp(self): ReportFixtures.setUpTestData.__func__(type(self))
    def test_real_stdio_protocol_lists_readonly_tool_and_rechecks_revocation(self):
        import asyncio,os,sys,tempfile
        from mcp import ClientSession,StdioServerParameters
        from mcp.client.stdio import stdio_client
        grant,token=services.issue_grant(self.admin,self.project.pk,{'label':'Protocol QA','topics':['context'],'days':1})
        environment={key:value for key,value in os.environ.items() if key.startswith(('POSTGRES_','DJANGO_')) or key in {'PATH','LANG','LC_ALL','DB_ENGINE'}}
        environment['POSTGRES_DB']=connection.settings_dict['NAME']
        environment['POSTGRES_TEST_DB']=connection.settings_dict['NAME']+'_unused'
        environment['SEO_MCP_TOKEN']=token
        params=StdioServerParameters(command=sys.executable,args=['manage.py','seo_mcp'],cwd=str(__import__('pathlib').Path.cwd()),env=environment)
        def revoke():
            try: AccessGrant.objects.filter(pk=grant.pk).update(revoked=True)
            finally: connections['default'].close()
        async def scenario():
            with tempfile.TemporaryFile(mode='w+') as errors:
                async with stdio_client(params,errlog=errors) as (receive,send):
                    async with ClientSession(receive,send) as session:
                        await session.initialize()
                        tools=await session.list_tools()
                        self.assertEqual([tool.name for tool in tools.tools],['project_read'])
                        self.assertTrue(tools.tools[0].annotations.readOnlyHint)
                        good=await session.call_tool('project_read',{'topic':'context','limit':10})
                        self.assertFalse(good.isError);self.assertEqual(good.structuredContent['domain'],'tienda.example')
                        denied=await session.call_tool('project_read',{'topic':'reports'})
                        self.assertTrue(denied.isError)
                        await asyncio.to_thread(revoke)
                        revoked=await session.call_tool('project_read',{'topic':'context'})
                        self.assertTrue(revoked.isError)
        asyncio.run(asyncio.wait_for(scenario(),timeout=20))

class ImportAmbiguityTests(ReportFixtures):
    def test_case_normalization_does_not_merge_ambiguous_google_metrics(self):
        saved,_=services.save_keyword(self.editor,self.project.pk,word('perfumes'))
        source=self.source(kind='search');end=timezone.now().date()-timedelta(days=3)
        rows=[{'keys':[phrase],'clicks':number,'impressions':100,'ctr':number/100,'position':5} for phrase,number in [('perfumes',5),('PERFUMES',10)]]
        SearchImport.objects.create(job=source,property_url='https://tienda.example/',start_date=end-timedelta(days=27),end_date=end,datasets={'queries':{'rows':rows}})
        self.assertEqual(services.import_search(self.editor,self.project.pk,source.pk),(0,2))
        observed=saved.observations.get()
        self.assertEqual(observed.status,'ambiguous_query');self.assertIsNone(observed.position)
        self.assertEqual(services.import_search(self.editor,self.project.pk,source.pk),(0,2))
