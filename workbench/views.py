import csv,json
from urllib.parse import urlencode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404,HttpResponse
from django.shortcuts import render,redirect,get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from audits.services import writable_project,can_run
from reporting.models import Report
from reporting.views import CSP
from reporting.documents import render as render_document
from reporting.services import snapshot_hash
from searchconsole.models import SearchImport
from workspace.access import project_for,can_manage
from .models import ProjectContext,Keyword,Evidence,Conversation,AccessGrant,PublicShare,IndexNowPreparation
from .forms import ContextForm,KeywordForm,BacklinkForm,LocalForm,AISampleForm,GrantForm,ShareForm,MessageForm
from . import services


def failure(error): return ' '.join(error.messages) if isinstance(error,ValidationError) else str(error)

def cell(value):
    value=str(value)
    return "'"+value if value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')) else value

@login_required
@require_GET
def index(request,project_id):
    project=project_for(request.user,project_id)
    return render(request,'workbench/index.html',{'project':project,'opportunities':services.opportunities(project),'manage':can_manage(request.user,project.organization),'evidence_links':[('backlink','Backlinks propios'),('local','SEO local'),('ai','Visibilidad en IA')]})

@login_required
@require_http_methods(['GET','POST'])
def context(request,project_id):
    project=project_for(request.user,project_id)
    stored=ProjectContext.objects.filter(project=project).first()
    initial={key:getattr(stored,key) for key in ('brand','audience','notes')}|{'competitors':'\n'.join(stored.competitors)} if stored else {}
    form=ContextForm(request.POST if request.method=='POST' else None,initial=initial)
    if request.method=='POST':
        writable_project(request.user,project_id)
        if form.is_valid():
            try: services.save_context(request.user,project_id,form.cleaned_data);messages.success(request,'Contexto guardado. No se consultaron los dominios de referencia.');return redirect('seo_context',project_id=project_id)
            except ValidationError as error: form.add_error(None,error)
    return render(request,'workbench/form.html',{'project':project,'title':'Contexto del proyecto','form':form,'can_edit':can_run(request.user,project),'note':'Guarda información del negocio. Las notas y dominios son datos aportados; no instrucciones para ejecutar operaciones.'})

@login_required
@require_http_methods(['GET','POST'])
def keywords(request,project_id):
    project=project_for(request.user,project_id);form=KeywordForm(request.POST if request.method=='POST' else None)
    if request.method=='POST':
        writable_project(request.user,project_id)
        if form.is_valid():
            try: _,created=services.save_keyword(request.user,project_id,form.cleaned_data);messages.success(request,'Palabra guardada.' if created else 'Etiquetas y seguimiento actualizados sin duplicar la palabra y su mercado.');return redirect('keywords',project_id=project_id)
            except ValidationError as error: form.add_error(None,error)
    query=services.keyword_query(project,request.GET)
    return render(request,'workbench/keywords.html',{'project':project,'form':form,'words':Paginator(query,25).get_page(request.GET.get('page')),
        'filters':request.GET,'query':urlencode({key:request.GET[key] for key in ('q','tag','country','language','device','favorite') if request.GET.get(key)}),
        'can_edit':can_run(request.user,project),'sources':SearchImport.objects.filter(job__project=project,job__status='succeeded',job__domain=project.domain).select_related('job').defer('datasets').order_by('-job__finished_at')[:100]})

@login_required
@require_POST
def import_search(request,project_id):
    project_for(request.user,project_id);writable_project(request.user,project_id)
    try:
        added,skipped=services.import_search(request.user,project_id,request.POST.get('source'))
        messages.success(request,f'{added} observaciones nuevas; {skipped} consultas omitidas por longitud, cupo o normalización ambigua. Repetir la misma fuente no duplica observaciones. Los mercados importados permanecen sin segmentar.')
    except ValidationError as error: messages.error(request,failure(error))
    return redirect('keywords',project_id=project_id)

@login_required
@require_GET
def keyword_export(request,project_id):
    project=project_for(request.user,project_id);rows=services.keyword_query(project,request.GET)
    if rows.count()>5000: return HttpResponse('Selecciona un filtro de hasta 5,000 palabras para exportar.',status=400)
    response=HttpResponse(content_type='text/csv; charset=utf-8');response['Content-Disposition']='attachment; filename="palabras-proyecto.csv"';response.write('\ufeff')
    writer=csv.writer(response);writer.writerow(['Palabra','País','Idioma','Dispositivo','Etiquetas','Seguimiento','Fuente','Estado','Desde','Hasta','Clics','Impresiones','CTR (fracción)','Posición media GSC'])
    for word in rows:
        latest=word.observations.first()
        writer.writerow([cell(word.phrase),word.country,word.language,word.device,cell(','.join(word.tags)),word.favorite,
            latest.source if latest else '',latest.status if latest else 'sin_datos',latest.start_date if latest else '',latest.end_date if latest else '',
            *[getattr(latest,key) if latest and getattr(latest,key) is not None else '' for key in ('clicks','impressions','ctr','position')]])
    return response

@login_required
@require_GET
def keyword_history(request,project_id,keyword_id):
    project=project_for(request.user,project_id);word=get_object_or_404(Keyword,pk=keyword_id,project=project)
    return render(request,'workbench/history.html',{'project':project,'word':word,'observations':Paginator(word.observations.select_related('source_job'),25).get_page(request.GET.get('page'))})


def evidence_query(project,kind,params):
    query=Evidence.objects.filter(project=project,kind=kind)
    if params.get('source'): query=query.filter(source__icontains=params['source'][:120])
    if params.get('country'): query=query.filter(country=params['country'][:2])
    for key in ('business','phrase','link_type'):
        if params.get(key): query=query.filter(**{'payload__'+key:params[key][:200]})
    return query

@login_required
@require_http_methods(['GET','POST'])
def evidence(request,project_id,kind):
    project=project_for(request.user,project_id)
    forms={'backlink':BacklinkForm,'local':LocalForm,'ai':AISampleForm}
    if kind not in forms: raise Http404
    form=forms[kind](request.POST if request.method=='POST' else None)
    if request.method=='POST':
        writable_project(request.user,project_id)
        if form.is_valid():
            try: _,created=services.save_evidence(request.user,project_id,kind,form.cleaned_data);messages.success(request,'Muestra guardada con su fuente y fecha.' if created else 'La misma muestra ya estaba guardada.');return redirect('research_evidence',project_id=project_id,kind=kind)
            except ValidationError as error: form.add_error(None,error)
    query=evidence_query(project,kind,request.GET)
    page=Paginator(query,25).get_page(request.GET.get('page'))
    labels={'source_url':'Página que enlaza','target_url':'Página de destino','anchor':'Texto del enlace','link_type':'Relación declarada',
        'business':'Negocio','phrase':'Palabra local','latitude':'Latitud','longitude':'Longitud','radius_km':'Radio del área (km)',
        'status':'Estado de la muestra','position':'Posición aportada','model':'Modelo declarado','prompt':'Consulta realizada','response':'Respuesta aportada',
        'citations':'Fuentes citadas','mentions_brand':'Coincidencia textual de marca','mentions_domain':'Coincidencia textual de dominio',
        'brand_checked':'Marca de referencia','domain_checked':'Dominio de referencia','interpretation':'Alcance de la muestra'}
    for record in page:
        record.display_fields=[]
        for key,value in record.payload.items():
            if key not in labels: continue
            if isinstance(value,bool): value='Sí' if value else 'No'
            elif isinstance(value,list): value='\n'.join(str(item) for item in value)
            elif value is None: value='Sin dato; no se sustituye por cero'
            if key in {'status','link_type'}:
                value={'observed':'Posición observada y declarada','not_observed':'No observado en la muestra','error':'La consulta aportada falló','unknown':'Sin comprobar'}.get(value,value)
            record.display_fields.append((labels[key],value))
    points=[]
    if kind=='local' and request.GET.get('business') and request.GET.get('phrase') and request.GET.get('country'):
        rows=list(query[:25]);xs=[float(row.payload['longitude']) for row in rows];ys=[float(row.payload['latitude']) for row in rows]
        for row,x,y in zip(rows,xs,ys):
            points.append({'x':25+250*(x-min(xs))/(max(xs)-min(xs)) if max(xs)!=min(xs) else 150,'y':275-250*(y-min(ys))/(max(ys)-min(ys)) if max(ys)!=min(ys) else 150,
                'label':str(row.payload.get('position') or row.payload['status']),'source':row.source})
    return render(request,'workbench/evidence.html',{'project':project,'kind':kind,'form':form,'can_edit':can_run(request.user,project),'records':page,
        'filters':request.GET,'query':urlencode({key:request.GET[key] for key in ('source','country','business','phrase','link_type') if request.GET.get(key)}),
        'points':points,'title':{'backlink':'Backlinks aportados','local':'Observaciones locales','ai':'Muestras de visibilidad en IA'}[kind]})

@login_required
@require_GET
def evidence_export(request,project_id,kind):
    project=project_for(request.user,project_id)
    if kind not in {'backlink','local','ai'}: raise Http404
    rows=evidence_query(project,kind,request.GET)
    if rows.count()>5000: return HttpResponse('Selecciona un filtro de hasta 5,000 muestras.',status=400)
    response=HttpResponse(content_type='text/csv; charset=utf-8');response['Content-Disposition']='attachment; filename="muestras-proyecto.csv"';response.write('\ufeff')
    writer=csv.writer(response);writer.writerow(['Tipo','Fuente declarada','Fecha de la muestra','País','Idioma','Datos aportados (JSON)'])
    for row in rows: writer.writerow([kind,cell(row.source),row.observed_on,row.country,row.language,cell(json.dumps(row.payload,ensure_ascii=False,sort_keys=True))])
    return response

@login_required
@require_http_methods(['GET','POST'])
def assistant(request,project_id):
    project=project_for(request.user,project_id);form=MessageForm(request.POST if request.method=='POST' else None)
    selected=request.GET.get('conversation') or request.POST.get('conversation')
    if selected:
        try: selected=int(selected)
        except (ValueError,TypeError): raise Http404
    conversation=get_object_or_404(Conversation,pk=selected,user=request.user,project=project) if selected else None
    if request.method=='POST' and form.is_valid():
        try:
            conversation=services.ask(request.user,project_id,conversation.pk if conversation else None,form.cleaned_data['message'])
            return redirect(reverse('local_assistant',args=[project_id])+'?'+urlencode({'conversation':conversation.pk}))
        except ValidationError as error: form.add_error(None,error)
    return render(request,'workbench/assistant.html',{'project':project,'form':form,'conversation':conversation,'history':Conversation.objects.filter(project=project,user=request.user).only('id','created_at').order_by('-created_at')[:50]})

@login_required
@require_http_methods(['GET','POST'])
def access(request,project_id):
    actor,project=services.manager(request.user,project_id);form=GrantForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        grant,token=services.issue_grant(actor,project_id,form.cleaned_data)
        return render(request,'workbench/secret.html',{'project':project,'title':'Conexión MCP creada','value':token,'note':'Copia esta clave ahora en SEO_MCP_TOKEN del servidor MCP. No se volverá a mostrar. Da acceso solo a las lecturas seleccionadas y vence en '+grant.expires_at.isoformat()+'.'})
    return render(request,'workbench/access.html',{'project':project,'form':form,'grants':AccessGrant.objects.filter(project=project).order_by('-created_at')[:100]})

@login_required
@require_POST
def revoke_grant(request,project_id,grant_id):
    _,project=services.manager(request.user,project_id);grant=get_object_or_404(AccessGrant,pk=grant_id,project=project)
    grant.revoked=True;grant.save(update_fields=['revoked']);messages.success(request,'Acceso MCP revocado.')
    return redirect('agent_access',project_id=project_id)

@login_required
@require_http_methods(['GET','POST'])
def shares(request,project_id,report_id):
    _,project=services.manager(request.user,project_id);report=get_object_or_404(Report,pk=report_id,job__project=project)
    form=ShareForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try:
            share,token=services.issue_share(request.user,project_id,report.pk,form.cleaned_data)
            url=request.build_absolute_uri(reverse('shared_report',args=[token]))
            embed=f'<iframe src="{url}" title="Reporte Codefy" loading="lazy" referrerpolicy="no-referrer" width="100%" height="700"></iframe>' if share.allow_embed else ''
            return render(request,'workbench/secret.html',{'project':project,'title':'Enlace compartido creado','value':url,'is_url':True,'embed_code':embed,'note':'Copia el enlace ahora. Es accesible sin iniciar sesión y solo contiene la selección autorizada. Vence en '+share.expires_at.isoformat()+'. Puedes revocarlo desde este reporte.'})
        except ValidationError as error: form.add_error(None,error)
    return render(request,'workbench/shares.html',{'project':project,'report':report,'form':form,'shares':PublicShare.objects.filter(report=report).order_by('-consent_at')[:100]})

@login_required
@require_GET
def share_preview(request,project_id,report_id,scope):
    _,project=services.manager(request.user,project_id);report=get_object_or_404(Report,pk=report_id,job__project=project)
    try: snapshot=services.share_projection(report,scope)
    except ValidationError: raise Http404
    from django.utils import timezone
    response=HttpResponse(render_document(snapshot,snapshot_hash(snapshot),timezone.now()),content_type='text/html; charset=utf-8');response['Content-Security-Policy']=CSP
    return response

@login_required
@require_POST
def revoke_share(request,project_id,share_id):
    _,project=services.manager(request.user,project_id);share=get_object_or_404(PublicShare,pk=share_id,report__job__project=project)
    share.revoked=True;share.save(update_fields=['revoked']);messages.success(request,'Enlace revocado.')
    return redirect('report_shares',project_id=project_id,report_id=share.report_id)

@require_GET
def shared(request,token):
    share=services.public_share(token)
    response=HttpResponse(bytes(share.html),content_type='text/html; charset=utf-8')
    response['Content-Security-Policy']=CSP.replace("frame-ancestors 'self'","frame-ancestors *" if share.allow_embed else "frame-ancestors 'none'")
    response['Cache-Control']='private, no-store';response['Referrer-Policy']='no-referrer';response['X-Content-Type-Options']='nosniff';response['X-Robots-Tag']='noindex, nofollow'
    if share.allow_embed: response.xframe_options_exempt=True
    else: response['X-Frame-Options']='DENY'
    return response

@login_required
@require_http_methods(['GET','POST'])
def indexnow(request,project_id):
    _,project=services.manager(request.user,project_id)
    if request.method=='POST':
        try:
            services.prepare_indexnow(request.user,project_id);messages.success(request,'Archivo preparado. No se publicó ni verificó en la tienda y no se envió ninguna URL.')
        except ValidationError as error: messages.error(request,failure(error))
        return redirect('indexnow_preparation',project_id=project_id)
    return render(request,'workbench/indexnow.html',{'project':project,'preparation':IndexNowPreparation.objects.filter(project=project,domain=project.domain).first()})

@login_required
@require_GET
def indexnow_download(request,project_id):
    _,project=services.manager(request.user,project_id);row=get_object_or_404(IndexNowPreparation,project=project,domain=project.domain)
    response=HttpResponse(row.key,content_type='text/plain; charset=utf-8');response['Content-Disposition']=f'attachment; filename="{row.key}.txt"';return response
