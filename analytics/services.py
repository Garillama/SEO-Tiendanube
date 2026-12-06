import json,secrets
from datetime import timedelta
from cryptography.fernet import Fernet,InvalidToken
from django.conf import settings
from django.core.exceptions import ValidationError,PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from audits.models import AuditJob,QueueState,ACTIVE
from audits.services import writable_project
from workspace.access import can_manage
from workspace.models import Project
from workbench.services import manager,digest
from searchconsole.services import validate_dates
from .models import AnalyticsConnection,AnalyticsAttempt,AnalyticsImport
from .providers import AnalyticsClient,AnalyticsError as SearchError,SCOPE,configuration,authorization_url


def cipher():
    try: return Fernet(settings.GOOGLE_ANALYTICS_ENCRYPTION_KEY.encode())
    except (ValueError,TypeError): raise SearchError('configuration') from None


def tokens(data,old=None):
    old=old or {}
    access,refresh=data.get('access_token'),data.get('refresh_token',old.get('refresh_token'))
    scope=data.get('scope',old.get('scope',''))
    if not isinstance(scope,str) or SCOPE not in scope.split(): raise SearchError('scope')
    if any(not isinstance(value,str) or not 1<=len(value)<=8192 or any(char.isspace() for char in value) for value in (access,refresh)): raise SearchError('authorization')
    seconds=data.get('expires_in')
    if type(seconds) is not int or not 60<=seconds<=86400 or data.get('token_type')!='Bearer': raise SearchError('unavailable')
    expiry=old.get('refresh_expires_at')
    if 'refresh_token_expires_in' in data:
        lifetime=data['refresh_token_expires_in']
        if type(lifetime) is not int or not 0<lifetime<=10*366*86400: raise SearchError('unavailable')
        expiry=timezone.now().timestamp()+lifetime
    return {'access_token':access,'refresh_token':refresh,'scope':scope,'expires_at':timezone.now().timestamp()+seconds,'refresh_expires_at':expiry,'client_id':settings.GOOGLE_ANALYTICS_CLIENT_ID}


def seal(data): return cipher().encrypt(json.dumps(data).encode()).decode()

def unseal(row):
    try: return json.loads(cipher().decrypt(row.sealed_credentials.encode()))
    except (InvalidToken,ValueError): raise SearchError('configuration') from None

@transaction.atomic
def begin(actor,project_id,session):
    configuration();cipher()
    actor,project=manager(actor,project_id)
    if not project.domain: raise ValidationError('Configura el dominio del proyecto.')
    Project.objects.select_for_update().get(pk=project.pk)
    AnalyticsAttempt.objects.filter(project=project,used_at=None).update(used_at=timezone.now())
    state=secrets.token_hex(32)
    AnalyticsAttempt.objects.create(project=project,actor=actor,state_digest=digest(state),session_digest=digest(session),domain=project.domain,expires_at=timezone.now()+timedelta(minutes=10))
    return authorization_url(state)


def consume(actor,state,session):
    if not isinstance(state,str) or len(state)!=64 or not session: raise SearchError('state')
    with transaction.atomic():
        row=AnalyticsAttempt.objects.select_for_update().filter(actor=actor,state_digest=digest(state),session_digest=digest(session),used_at=None,expires_at__gt=timezone.now()).first()
        if not row: raise SearchError('state')
        row.used_at=timezone.now();row.save(update_fields=['used_at'])
    _,project=manager(actor,row.project_id)
    if project.domain!=row.domain: raise SearchError('state')
    return row


def complete(actor,attempt,code):
    if not isinstance(code,str) or not 1<=len(code)<=4096: raise SearchError('authorization')
    client=AnalyticsClient();credentials=tokens(client.exchange(code));properties=client.properties(credentials['access_token'])
    with transaction.atomic():
        Project.objects.select_for_update().get(pk=attempt.project_id)
        actor,project=manager(actor,attempt.project_id)
        if project.domain!=attempt.domain or not AnalyticsAttempt.objects.filter(pk=attempt.pk,used_at=attempt.used_at).exists() or AnalyticsAttempt.objects.filter(project=project,pk__gt=attempt.pk).exists(): raise SearchError('state')
        AnalyticsConnection.objects.filter(project=project).delete()
        return AnalyticsConnection.objects.create(project=project,authorized_by=actor,sealed_credentials=seal(credentials),properties={'items':[],'partial':properties['partial']},checked_domain=project.domain)


def authorized(project,identifier=None):
    row=get_object_or_404(AnalyticsConnection,project=project,**({'pk':identifier} if identifier else {}))
    if row.checked_domain!=project.domain or not row.authorized_by or not row.authorized_by.is_active or not can_manage(row.authorized_by,project.organization): raise SearchError('authorization')
    return row

@transaction.atomic
def access_token(identifier):
    row=AnalyticsConnection.objects.select_for_update().get(pk=identifier)
    data=unseal(row)
    if data.get('client_id')!=settings.GOOGLE_ANALYTICS_CLIENT_ID or (data.get('refresh_expires_at') and data['refresh_expires_at']<=timezone.now().timestamp()): raise SearchError('authorization')
    if data['expires_at']<=timezone.now().timestamp()+60:
        data=tokens(AnalyticsClient().refresh(data['refresh_token']),data)
        row.sealed_credentials=seal(data);row.save(update_fields=['sealed_credentials'])
    return data['access_token']


def select(actor,project_id,property_id):
    if property_id.isdigit(): property_id='properties/'+property_id
    _,project=manager(actor,project_id);row=authorized(project)
    client=AnalyticsClient();token=access_token(row.pk)
    properties=client.properties(token)
    if property_id not in {item['id'] for item in properties['items']}: raise SearchError('forbidden')
    client.verify_property(token,property_id,project.domain)
    with transaction.atomic():
        Project.objects.select_for_update().get(pk=project_id)
        _,current=manager(actor,project_id)
        row=authorized(current,row.pk)
        row.properties={'items':[item for item in properties['items'] if item['id']==property_id],'partial':properties['partial']}
        row.selected_property=property_id;row.save(update_fields=['properties','selected_property'])
    return row

@transaction.atomic
def disconnect(actor,project_id):
    _,project=manager(actor,project_id)
    Project.objects.select_for_update().get(pk=project.pk)
    AnalyticsAttempt.objects.filter(project=project).delete();AnalyticsConnection.objects.filter(project=project).delete()

@transaction.atomic
def enqueue(actor,project_id,start,end):
    validate_dates(start,end)
    QueueState.objects.select_for_update().get(pk=1)
    actor,project=writable_project(actor,project_id);row=authorized(project)
    if not row.selected_property: raise ValidationError('Selecciona una propiedad de Analytics.')
    current=AuditJob.objects.filter(project=project,status__in=ACTIVE).first()
    if current: return current,False
    active=AuditJob.objects.filter(status__in=ACTIVE)
    if active.count()>=100 or active.filter(project__organization=project.organization).count()>=20: raise ValidationError('La cola está llena.')
    job=AuditJob.objects.create(project=project,created_by=actor,kind='analytics',source_connected_at=row.connected_at,domain=project.domain,max_pages=4)
    AnalyticsImport.objects.create(job=job,connection=row,property_id=row.selected_property,start_date=start,end_date=end)
    return job,True


def check(job):
    snapshot=job.analytics_import
    if not snapshot.connection_id: raise SearchError('authorization')
    row=authorized(job.project,snapshot.connection_id)
    if row.connected_at!=job.source_connected_at or row.selected_property!=snapshot.property_id or job.project.domain!=job.domain: raise SearchError('authorization')
    return row


def run(guard,job,deadline,stop):
    from audits.worker import check_job,finish
    def checkpoint():
        guard.check();current=AuditJob.objects.get(pk=job.pk);check_job(current,deadline,stop);return current
    current=checkpoint();row=check(current);token=access_token(row.pk);client=AnalyticsClient()
    if current.analytics_import.property_id not in {item['id'] for item in client.properties(token)['items']}: raise SearchError('forbidden')
    client.verify_property(token,current.analytics_import.property_id,current.domain)
    for name in ('summary','landing','events','commerce'):
        current=checkpoint();snapshot=current.analytics_import
        data=client.report(token,snapshot.property_id,current.domain,snapshot.start_date,snapshot.end_date,name)
        data['collected_at']=timezone.now().isoformat()
        checkpoint()
        with transaction.atomic():
            current=AuditJob.objects.select_for_update().get(pk=job.pk);checkpoint();snapshot=current.analytics_import
            snapshot.datasets[name]=data;snapshot.save(update_fields=['datasets'])
            current.pages_processed+=1;current.items_processed+=len(data['rows']);current.heartbeat_at=timezone.now()
            current.summary={'analytics':{'property':snapshot.property_id,'sets':list(snapshot.datasets),'domain':current.domain,'channel':'Organic Search'}}
            current.save(update_fields=['pages_processed','items_processed','heartbeat_at','summary'])
    finish(guard,job.pk,AuditJob.Status.SUCCEEDED,'Datos orgánicos de Analytics guardados con propiedad, filtros, moneda, zona horaria y límites devueltos por Google.')
