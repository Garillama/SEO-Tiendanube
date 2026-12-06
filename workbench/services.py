import csv
import hashlib
import json
import re
import secrets
import unicodedata
from datetime import timedelta
from urllib.parse import urlsplit
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.http import Http404
from django.utils import timezone
from audits.models import AuditJob,Finding
from audits.services import writable_project
from crawler.policy import domain_name,UnsafeURL
from reporting.models import Report
from reporting.documents import render
from reporting.services import snapshot_hash
from searchconsole.models import SearchImport
from workspace.access import can_manage,project_for
from workspace.models import Activity,Project
from .forms import TOPICS
from .models import ProjectContext,Keyword,KeywordObservation,Evidence,Conversation,AccessGrant,PublicShare,IndexNowPreparation


def digest(value): return hashlib.sha256(value.encode()).hexdigest()


def manager(actor,project_id):
    current=get_object_or_404(get_user_model(),pk=actor.pk,is_active=True)
    return current,project_for(current,project_id,manage=True)


def normalized(value):
    return unicodedata.normalize('NFKC',value).strip().casefold()


def safe_url(value):
    try:
        parsed=urlsplit(value)
        if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username or parsed.password or parsed.fragment or len(value)>2048 or re.search(r'[\x00-\x20\x7f\\]',value): raise ValueError
        domain_name(parsed.hostname)
        if parsed.port is not None: raise ValueError
        return value
    except (ValueError,TypeError,UnsafeURL): raise ValidationError('Indica una URL pública HTTP/HTTPS sin credenciales, puertos o fragmentos.') from None


@transaction.atomic
def save_context(actor,project_id,data):
    actor,project=writable_project(actor,project_id)
    competitors=[]
    try:
        for line in data['competitors'].splitlines():
            if line.strip(): competitors.append(domain_name(line.strip()))
    except UnsafeURL: raise ValidationError('Los competidores deben ser dominios, sin rutas ni protocolos.') from None
    if len(competitors)>10: raise ValidationError('Guarda hasta 10 dominios de referencia.')
    result,_=ProjectContext.objects.update_or_create(project=project,defaults={key:data[key] for key in ('brand','audience','notes')}|{'competitors':list(dict.fromkeys(competitors))})
    Activity.objects.create(organization=project.organization,actor=actor,action='context.saved')
    return result


@transaction.atomic
def save_keyword(actor,project_id,data):
    _,project=writable_project(actor,project_id)
    Project.objects.select_for_update().get(pk=project.pk)
    phrase=data['phrase'].strip()
    key=normalized(phrase)
    tags=list(dict.fromkeys(tag.strip().casefold() for tag in data.get('tags','').split(',') if tag.strip()))
    if not key or len(key)>400 or len(phrase)>200 or len(tags)>10 or any(len(tag)>50 for tag in tags): raise ValidationError('Revisa la palabra y sus etiquetas; hasta 10 etiquetas de 50 caracteres.')
    existing=Keyword.objects.filter(project=project,normalized=key,country=data['country'],language=data['language'],device=data['device']).first()
    if not existing and Keyword.objects.filter(project=project).count()>=5000: raise ValidationError('Se alcanzó el límite de 5,000 palabras de este proyecto.')
    if data.get('favorite') and Keyword.objects.filter(project=project,favorite=True).exclude(pk=existing.pk if existing else None).count()>=500: raise ValidationError('El seguimiento admite hasta 500 palabras favoritas.')
    keyword,created=Keyword.objects.get_or_create(project=project,normalized=key,country=data['country'],language=data['language'],device=data['device'],defaults={'phrase':phrase})
    keyword.tags,keyword.favorite=tags,data.get('favorite',False)
    keyword.save(update_fields=['tags','favorite'])
    return keyword,created


def keyword_query(project,params):
    query=Keyword.objects.filter(project=project).prefetch_related('observations')
    q=params.get('q','')[:200].strip()
    if q: query=query.filter(phrase__icontains=q)
    for field in ('country','language','device'):
        if params.get(field): query=query.filter(**{field:params[field][:10]})
    if params.get('favorite')=='1': query=query.filter(favorite=True)
    # JSON containment differs between backends; bounded tags are filtered without backend-specific SQL.
    tag=params.get('tag','')[:50].strip().casefold()
    if tag:
        ids=[row.pk for row in query.prefetch_related(None).only('id','tags') if tag in row.tags]
        query=query.filter(pk__in=ids)
    return query


@transaction.atomic
def import_search(actor,project_id,job_id):
    _,project=writable_project(actor,project_id)
    Project.objects.select_for_update().get(pk=project.pk)
    snapshot=get_object_or_404(SearchImport.objects.select_related('job'),job_id=job_id,job__project=project,job__status='succeeded',job__domain=project.domain)
    rows=snapshot.datasets.get('queries',{}).get('rows')
    if rows is None: raise ValidationError('Esta importación no contiene la tabla de consultas.')
    groups={};skipped=0
    for row in rows[:1000]:
        phrase=row['keys'][0].strip();key=normalized(phrase)
        if not phrase or len(phrase)>200 or len(key)>400:
            skipped+=1;continue
        groups.setdefault(key,[]).append(row)
    ambiguous={key for key,values in groups.items() if len(values)>1}
    skipped+=sum(len(groups[key]) for key in ambiguous)
    accepted={key:values[0] for key,values in groups.items() if key not in ambiguous}
    existing={row.normalized:row for row in Keyword.objects.filter(project=project,country='',language='und',device='all')}
    remaining=5000-Keyword.objects.filter(project=project).count()
    pending=[]
    for key,row in accepted.items():
        if key in existing: continue
        if remaining<=0: skipped+=1;continue
        pending.append(Keyword(project=project,normalized=key,phrase=row['keys'][0].strip(),country='',language='und',device='all'))
        remaining-=1
    Keyword.objects.bulk_create(pending,batch_size=200)
    existing={row.normalized:row for row in Keyword.objects.filter(project=project,country='',language='und',device='all')}
    previous=set(KeywordObservation.objects.filter(keyword__project=project,source_job=snapshot.job).values_list('keyword_id',flat=True))
    observed=[];found=set()
    provenance={'source_job':snapshot.job,'property_url':snapshot.property_url,'start_date':snapshot.start_date,'end_date':snapshot.end_date}
    for key,row in accepted.items():
        keyword=existing.get(key)
        if keyword is None: continue
        found.add(keyword.pk)
        if keyword.pk not in previous:
            observed.append(KeywordObservation(keyword=keyword,status='observed',**provenance,**{name:row[name] for name in ('clicks','impressions','ctr','position')}))
    added=len(observed)
    for key,keyword in existing.items():
        if keyword.favorite and keyword.pk not in found and keyword.pk not in previous:
            observed.append(KeywordObservation(keyword=keyword,status='ambiguous_query' if key in ambiguous else 'not_observed_in_sample',**provenance))
    KeywordObservation.objects.bulk_create(observed,batch_size=200)
    return added,skipped


def opportunities(project):
    source=SearchImport.objects.filter(job__project=project,job__domain=project.domain,job__status='succeeded').select_related('job').order_by('-job__finished_at').first()
    if not source: return {'source':None,'rows':[],'note':'No hay una importación completada de Search Console para este dominio.'}
    candidates=[]
    for row in source.datasets.get('queries',{}).get('rows',[])[:1000]:
        if row['impressions']>=50 and 4<=row['position']<=20:
            candidates.append(row)
    candidates.sort(key=lambda row:(-row['impressions'],row['ctr']))
    return {'source':str(source.job_id),'property':source.property_url,'start_date':source.start_date.isoformat(),'end_date':source.end_date.isoformat(),
        'rows':candidates[:25],'note':'Criterio local: al menos 50 impresiones y posición media entre 4 y 20, ordenadas por impresiones. Es una selección para revisar, no una predicción de tráfico ni una posición SERP fija. La API puede omitir consultas.'}


@transaction.atomic
def save_evidence(actor,project_id,kind,data):
    actor,project=writable_project(actor,project_id)
    Project.objects.select_for_update().get(pk=project.pk)
    if kind not in {'backlink','local','ai'}: raise ValidationError('Tipo no admitido.')
    payload={key:(str(value) if key in {'latitude','longitude'} else value) for key,value in data.items() if key not in {'source','observed_on','country','language'}}
    if kind=='backlink':
        payload['source_url']=safe_url(payload['source_url']);payload['target_url']=safe_url(payload['target_url'])
        if urlsplit(payload['target_url']).hostname!=project.domain: raise ValidationError('El destino debe pertenecer al dominio exacto del proyecto.')
    if kind=='ai':
        citations=[safe_url(line.strip()) for line in payload['citations'].splitlines() if line.strip()]
        if len(citations)>10: raise ValidationError('Guarda hasta 10 fuentes citadas.')
        payload['citations']=citations
        context=ProjectContext.objects.filter(project=project).first()
        brand=context.brand if context else ''
        payload['mentions_brand']=bool(brand and normalized(brand) in normalized(payload['response']))
        payload['brand_checked']=brand
        payload['domain_checked']=project.domain
        payload['mentions_domain']=project.domain.casefold() in payload['response'].casefold() if project.domain else False
        payload['interpretation']='Coincidencia textual en una respuesta aportada; no prueba recomendación, exactitud o cuota de mercado.'
    identity={'payload':payload,'source':data['source'],'date':data['observed_on'].isoformat(),'country':data['country'],'language':data['language']}
    fingerprint=digest(json.dumps(identity,sort_keys=True,ensure_ascii=False))
    if Evidence.objects.filter(project=project).count()>=5000 and not Evidence.objects.filter(project=project,kind=kind,fingerprint=fingerprint).exists(): raise ValidationError('Se alcanzó el límite de 5,000 muestras del proyecto.')
    return Evidence.objects.get_or_create(project=project,kind=kind,fingerprint=fingerprint,defaults={'payload':payload,
        **{key:data[key] for key in ('source','observed_on','country','language')},'created_by':actor})


@transaction.atomic
def issue_grant(actor,project_id,data):
    actor,project=manager(actor,project_id)
    Project.objects.select_for_update().get(pk=project.pk)
    if AccessGrant.objects.filter(project=project,revoked=False,expires_at__gt=timezone.now()).count()>=100: raise ValidationError('Revoca una conexión antes de superar las 100 vigentes del proyecto.')
    allowed={item[0] for item in TOPICS}
    if not data['topics'] or not set(data['topics'])<=allowed or not 1<=data['days']<=90: raise ValidationError('Selecciona lecturas y vigencia válidas.')
    token=secrets.token_hex(32)
    grant=AccessGrant.objects.create(project=project,creator=actor,label=data['label'],topics=data['topics'],token_digest=digest(token),expires_at=timezone.now()+timedelta(days=data['days']))
    return grant,token


def grant_project(token,topic):
    if not isinstance(token,str) or not re.fullmatch(r'[0-9a-f]{64}',token): raise PermissionDenied
    grant=get_object_or_404(AccessGrant.objects.select_related('creator','project__organization'),token_digest=digest(token),revoked=False,expires_at__gt=timezone.now(),project__archived=False,creator__is_active=True)
    if topic not in grant.topics or not can_manage(grant.creator,grant.project.organization): raise PermissionDenied
    return grant.project


def read_data(project,topic,limit=20):
    if type(limit) is not int or not 1<=limit<=50: raise ValidationError('El límite debe estar entre 1 y 50.')
    if topic=='context':
        row=ProjectContext.objects.filter(project=project).first()
        return {'domain':project.domain,'context':{key:getattr(row,key) for key in ('brand','audience','notes','competitors')} if row else {},'untrusted_content':True}
    if topic=='keywords':
        return {'items':list(Keyword.objects.filter(project=project).values('id','phrase','country','language','device','tags','favorite')[:limit]),'untrusted_content':True}
    if topic=='diagnostics':
        latest=AuditJob.objects.filter(project=project,domain=project.domain,kind__in=['crawl','diagnosis']).exclude(status__in=['queued','running']).order_by('-finished_at').first()
        return {'source':str(latest.pk) if latest else None,'status':latest.status_label if latest else None,'complete':latest.summary.get('diagnostic',{}).get('complete',False) if latest else False,'items':list(Finding.objects.filter(diagnostic__job=latest,diagnostic__record__job__project=project).values('code','title','priority','certainty','recommendation','diagnostic__record__url')[:limit]) if latest else [],'untrusted_content':True}
    if topic=='reports': return {'items':[{'job':str(row.job_id),'version':row.template_version,'generated_at':row.generated_at.isoformat() if row.generated_at else None,'html_ready':bool(row.html_hash),'pdf_ready':bool(row.pdf_hash)} for row in Report.objects.filter(job__project=project).only('job_id','template_version','generated_at','html_hash','pdf_hash').order_by('-generated_at')[:limit]]}
    if topic=='opportunities': return opportunities(project)
    if topic=='evidence': return {'items':list(Evidence.objects.filter(project=project).values('kind','source','country','language','payload')[:limit]),'untrusted_content':True}
    raise ValidationError('Lectura no admitida.')


def share_projection(report,scope):
    if scope not in {'summary','findings'} or not report.html_hash: raise ValidationError('Selecciona un reporte generado y un contenido válido.')
    original=report.snapshot
    result={key:original.get(key,default) for key,default in {'version':'codefy-report-1.0','project':'','domain':'','cards':[],'summary':'','limits':[],'review_status':''}.items()}
    result.update(source={key:original.get('source',{}).get(key) for key in ('kind','status','finished_at')},baseline=None,comparison=None,findings=[],pages=[],tables=[],sources=[])
    if scope=='findings':
        result['findings']=[{key:item.get(key,'') for key in ('url','href','code','priority','category','certainty','title','recommendation')} for item in original.get('findings',[])[:120]]
    result['limits']=list(result['limits'])+['Vista compartida: '+('solo resumen y alcance.' if scope=='summary' else 'resumen y hallazgos, sin evidencia detallada ni datos de catálogo o consultas.')]
    return result


@transaction.atomic
def issue_share(actor,project_id,report_id,data):
    actor,project=manager(actor,project_id)
    Project.objects.select_for_update().get(pk=project.pk)
    if PublicShare.objects.filter(report__job__project=project,revoked=False,expires_at__gt=timezone.now()).count()>=100: raise ValidationError('Revoca un enlace antes de superar los 100 vigentes del proyecto.')
    if not data.get('consent') or not 1<=data['days']<=30: raise ValidationError('La publicación necesita autorización y vigencia explícitas.')
    report=get_object_or_404(Report,pk=report_id,job__project=project)
    snapshot=share_projection(report,data['scope'])
    token=secrets.token_hex(32)
    share=PublicShare.objects.create(report=report,creator=actor,token_digest=digest(token),scope=data['scope'],snapshot=snapshot,
        html=render(snapshot,snapshot_hash(snapshot),timezone.now()),expires_at=timezone.now()+timedelta(days=data['days']),allow_embed=data.get('allow_embed',False))
    Activity.objects.create(organization=project.organization,actor=actor,action='report.shared')
    return share,token


def public_share(token):
    if not re.fullmatch(r'[0-9a-f]{64}',token): raise Http404
    share=get_object_or_404(PublicShare.objects.select_related('creator','report__job__project__organization'),token_digest=digest(token),revoked=False,expires_at__gt=timezone.now(),report__job__project__archived=False,creator__is_active=True)
    if not can_manage(share.creator,share.report.job.project.organization): raise Http404
    return share


@transaction.atomic
def prepare_indexnow(actor,project_id):
    _,project=manager(actor,project_id)
    try: domain_name(project.domain)
    except UnsafeURL: raise ValidationError('Configura un dominio público válido antes de preparar el archivo.') from None
    row,_=IndexNowPreparation.objects.get_or_create(project=project,defaults={'domain':project.domain,'key':secrets.token_hex(16)})
    if row.domain!=project.domain:
        row.domain,row.key=project.domain,secrets.token_hex(16);row.save(update_fields=['domain','key'])
    return row


def paid_operation(*args,**kwargs):
    raise ValidationError('Las consultas de pago están desactivadas en el alcance sin gasto. No se envió ninguna solicitud.')


@transaction.atomic
def ask(actor,project_id,conversation_id,message):
    actor=get_object_or_404(get_user_model(),pk=actor.pk,is_active=True)
    project=project_for(actor,project_id)
    if not message.strip() or len(message)>1000: raise ValidationError('La pregunta debe contener entre 1 y 1,000 caracteres.')
    if conversation_id:
        conversation=get_object_or_404(Conversation.objects.select_for_update(),pk=conversation_id,project=project,user=actor)
    else:
        if Conversation.objects.filter(project=project,user=actor).count()>=50: raise ValidationError('Se alcanzó el límite de conversaciones de esta cuenta en el proyecto.')
        conversation=Conversation.objects.create(project=project,user=actor)
    if len(conversation.messages)>=40: raise ValidationError('Abre otra conversación; esta llegó a 20 intercambios.')
    prompt=normalized(message)
    topic='opportunities' if any(word in prompt for word in ('oportunidad','clic','impresi','posici')) else 'keywords' if any(word in prompt for word in ('palabra','keyword','etiqueta')) else 'reports' if any(word in prompt for word in ('reporte','informe','pdf')) else 'diagnostics' if any(word in prompt for word in ('error','problema','hallazgo','seo')) else 'context'
    data=read_data(project,topic,10)
    if topic=='context':
        context=data.get('context',{})
        response='El contexto guardado del proyecto indica: '+(context.get('brand') or project.name)+'. '+(context.get('audience') or 'Todavía no se definió el público.')
    elif topic=='opportunities':
        response=data['note']+'\n'+ '\n'.join(f'{row["keys"][0]}: {row["impressions"]} impresiones, CTR {row["ctr"]*100:.2f} %, posición media {row["position"]:.2f}.' for row in data['rows'][:10])
    elif topic=='keywords':
        response='Estas son hasta diez palabras guardadas, con su mercado y dispositivo:\n'+'\n'.join(f'{row["phrase"]} · {row["country"] or "sin país segmentado"} · {row["device"]}' for row in data['items'])
    elif topic=='reports':
        response='Estos son los reportes guardados más recientes:\n'+'\n'.join(f'{row["generated_at"] or "Sin generar"}: HTML {"disponible" if row["html_ready"] else "no generado"}, PDF {"disponible" if row["pdf_ready"] else "no generado"}.' for row in data['items'])
    else:
        response='Estas son hasta diez observaciones de la lectura más reciente:\n'+'\n'.join(f'{row["priority"]}: {row["title"]}. {row["diagnostic__record__url"]}' for row in data['items'])
    if topic not in {'context','opportunities'} and not data.get('items'): response+='\nNo hay datos guardados para esta lectura.'
    response+='\nFuente: '+dict(TOPICS)[topic]+'. Consulta local sin gasto; no se llamó a un modelo externo ni se ejecutaron cambios.'
    conversation.messages += [{'role':'user','text':message,'at':timezone.now().isoformat()},{'role':'assistant','text':response[:16000],'at':timezone.now().isoformat(),'source':topic,'provider':'local_rules','cost_usd':'0'}]
    conversation.save(update_fields=['messages'])
    return conversation
