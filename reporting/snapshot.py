"""Explicit report projection; no credentials, raw HTML, or unreviewed fix claims."""
from collections import Counter
import json
from urllib.parse import urlsplit
from audits.models import AuditJob, Finding

MAX_FINDINGS = 120
MAX_ROWS = 30


def text(value, limit=1200):
    return str(value or '')[:limit]


def link(value):
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme in {'http', 'https'} and parsed.hostname and not (parsed.username or parsed.password) else ''
    except (ValueError, TypeError):
        return ''


def source(job):
    return {'id': str(job.pk), 'kind': job.get_kind_display(), 'status': job.status_label, 'domain': job.domain,
        'requested_at': job.created_at.isoformat(), 'finished_at': job.finished_at.isoformat() if job.finished_at else None}


def audit_rows(job):
    return list(job.diagnostics.filter(record__job__project_id=job.project_id).select_related('record').defer('record__body'))


def compare(before, after):
    result = {'available': False, 'message': '', 'changed': [], 'new': [], 'persistent': [], 'no_longer_observed': []}
    if before.domain != after.domain or before.created_at >= after.created_at:
        result['message'] = 'Las fuentes no tienen el mismo dominio o no siguen el orden temporal de antes y después.'
        return result
    if before.kind in {'crawl', 'diagnosis'} and after.kind in {'crawl', 'diagnosis'}:
        left, right = audit_rows(before), audit_rows(after)
        a, b = {row.record.url: row for row in left}, {row.record.url: row for row in right}
        complete = all(job.summary.get('diagnostic', {}).get('complete') for job in (before, after))
        compatible = complete and a and a.keys() == b.keys() and all(
            a[url].engine_version == b[url].engine_version
            and not a[url].facts.get('extraction_partial') and not b[url].facts.get('extraction_partial')
            and a[url].facts.get('html_analyzed') == b[url].facts.get('html_analyzed')
            and a[url].facts.get('structured_data', {}).get('vocabulary') == b[url].facts.get('structured_data', {}).get('vocabulary')
            for url in a)
        if not compatible:
            result['message'] = 'La cobertura, las reglas, el vocabulario o la extracción de las dos muestras no son comparables. No se calculan mejoras.'
            return result
        if any(b[url].record.collected_at <= a[url].record.collected_at for url in a):
            result['message'] = 'No hay una captura posterior independiente para cada URL. Reanalizar la misma evidencia no demuestra un cambio del sitio.'
            return result
        def indexed(job):
            return {(item.diagnostic.record.url, item.code): item for item in Finding.objects.filter(diagnostic__job=job, diagnostic__record__job__project_id=job.project_id).select_related('diagnostic__record')}
        old, new = indexed(before), indexed(after)
        def entries(keys, lookup):
            return [{'url': url, 'code': code, 'title': lookup[(url, code)].title} for url, code in sorted(keys)][:MAX_FINDINGS]
        result.update(available=True, method='Mismas URLs, reglas y vocabulario; capturas posteriores independientes.',
            new=entries(new.keys()-old.keys(), new), persistent=entries(new.keys() & old.keys(), new),
            no_longer_observed=entries(old.keys()-new.keys(), old),
            counts={'new':len(new.keys()-old.keys()), 'persistent':len(new.keys() & old.keys()), 'no_longer_observed':len(old.keys()-new.keys())},
            message='Un hallazgo que no volvió a observarse no equivale a una corrección verificada. La comparación describe diferencias entre capturas y no demuestra su causa.')
        result['message'] += ' Las listas de detalle muestran hasta 120 entradas por grupo; sus recuentos incluyen el conjunto completo.'
        return result
    if before.kind == after.kind == AuditJob.Kind.SEARCH:
        a, b = before.search_import, after.search_import
        valid = before.status == after.status == AuditJob.Status.SUCCEEDED and (a.property_url, a.search_type, a.data_state)==(b.property_url,b.search_type,b.data_state)
        valid = valid and a.end_date-a.start_date == b.end_date-b.start_date and a.end_date < b.start_date
        x,y = a.datasets.get('totals',{}).get('rows',[]), b.datasets.get('totals',{}).get('rows',[])
        if not valid or not x or not y:
            result['message'] = 'Para comparar rendimiento se necesitan resúmenes completos, períodos sin solapamiento de igual duración y la misma propiedad, tipo de búsqueda y estado de datos.'
            return result
        for key,label in [('clicks','Clics'),('impressions','Impresiones'),('ctr','CTR (%)'),('position','Posición media')]:
            factor = 100 if key == 'ctr' else 1
            result['changed'].append({'label': label, 'before':x[0][key]*factor, 'after':y[0][key]*factor, 'difference':(y[0][key]-x[0][key])*factor})
        result.update(available=True, before_period=f'{a.start_date} — {a.end_date}', after_period=f'{b.start_date} — {b.end_date}', message='Se comparan resúmenes de la propiedad. CTR se expresa en puntos porcentuales; posición, en posiciones. La diferencia no demuestra por sí misma el efecto de una corrección SEO.')
        return result
    result['message'] = 'Estos tipos de fuentes no admiten una comparación homogénea en este reporte.'
    return result


def build(job, baseline=None):
    data = {'version':'codefy-report-1.0', 'project':text(job.project.name,120), 'domain':job.domain,
        'source':source(job), 'baseline':source(baseline) if baseline else None, 'sources':[],
        'limits':[], 'cards':[], 'findings':[], 'pages':[], 'tables':[], 'comparison':None,
        'summary':'', 'review_status':'Las observaciones de este documento no constituyen un registro de correcciones verificadas.'}
    if job.status != AuditJob.Status.SUCCEEDED:
        data['limits'].append('La lectura de origen no terminó completamente. Este reporte conserva la evidencia disponible y no representa una revisión de todo el sitio.')
    if job.kind in {'crawl','diagnosis'}:
        rows = audit_rows(job)
        findings = Finding.objects.filter(diagnostic__job=job, diagnostic__record__job__project_id=job.project_id).select_related('diagnostic__record')
        counts = Counter(findings.values_list('priority',flat=True))
        total = findings.count()
        data['cards'] = [{'label':'Páginas HTML analizadas','value':sum(bool(row.facts.get('html_analyzed')) for row in rows)}, {'label':'Observaciones y recomendaciones','value':total}, {'label':'Prioridad P1','value':counts['P1']}, {'label':'Prioridad P2','value':counts['P2']}]
        resource_label = 'recurso analizado' if len(rows)==1 else 'recursos analizados'
        finding_label = 'observación' if total==1 else 'observaciones'
        data['summary'] = f'La muestra contiene {len(rows)} {resource_label} y {total} {finding_label}. Las prioridades ordenan la revisión según las señales encontradas; no son una puntuación de Google ni una predicción de posiciones.'
        data['limits'].append('Se revisó HTML recibido, sin ejecutar JavaScript. No se midieron Core Web Vitals ni se confirmó indexación en Google. El presupuesto del rastreo limita la muestra.')
        if not job.summary.get('diagnostic',{}).get('complete'):
            data['limits'].append('El diagnóstico de la muestra está incompleto; la ausencia de hallazgos no demuestra que no existan problemas.')
        if total > MAX_FINDINGS:
            data['limits'].append(f'Se muestran {MAX_FINDINGS} de {total} hallazgos, ordenados por prioridad. El diagnóstico original conserva el resto.')
        for item in findings[:MAX_FINDINGS]:
            row=item.diagnostic
            data['findings'].append({'url':row.record.url, 'href':link(row.record.url), 'code':item.code, 'priority':item.priority,
                'category':item.get_category_display(), 'certainty':item.get_certainty_display(), 'title':text(item.title,200),
                'recommendation':text(item.recommendation), 'evidence':text(json.dumps(item.evidence,ensure_ascii=False,sort_keys=True)),
                'captured_at':row.record.collected_at.isoformat(), 'fingerprint':row.fingerprint,
                'rule_version':row.engine_version, 'reference':item.reference_url})
        for row in rows[:20]:
            facts=row.facts
            schema=facts.get('structured_data',{})
            data['pages'].append({'url':row.record.url,'href':link(row.record.url),'status':row.record.status_code,
                'title':text(facts.get('title'),300), 'description':text(facts.get('description'),500),
                'html_analyzed':facts.get('html_analyzed',False), 'h1':facts.get('h1_count'),
                'schema_count':schema.get('entities_count'), 'schema_scope':'Inventario y comprobaciones locales; sin prueba externa de resultados enriquecidos.' if schema else '',
                'extraction_partial':facts.get('extraction_partial',False)})
            data['sources'].append({'label':'Captura HTML / HTTP','url':row.record.url,'href':link(row.record.url),
                'date':row.record.collected_at.isoformat(),'hash':row.fingerprint,'version':row.engine_version})
        if len(rows)>20:
            data['limits'].append(f'Se detalla la ficha de 20 de {len(rows)} recursos; los totales corresponden a la muestra completa analizada.')
    elif job.kind == AuditJob.Kind.SEARCH:
        snapshot=job.search_import
        totals=snapshot.datasets.get('totals',{}).get('rows',[])
        data['summary']=f'Rendimiento de búsqueda web para {snapshot.property_url}, del {snapshot.start_date} al {snapshot.end_date}, con datos finales y fechas en horario del Pacífico de Google.'
        if totals:
            t=totals[0]
            data['cards']=[{'label':'Clics','value':t['clicks']},{'label':'Impresiones','value':t['impressions']},{'label':'CTR (%)','value':round(t['ctr']*100,2)},{'label':'Posición media','value':round(t['position'],2)}]
        else:
            data['limits'].append('El resumen no contiene filas; no se reemplaza esa ausencia con métricas cero.')
        data['limits'].append('Google puede omitir filas por privacidad y límites internos. Las tablas no suman necesariamente el resumen. La ausencia de datos no prueba falta de indexación.')
        if 'totals' in snapshot.datasets:
            dataset=snapshot.datasets['totals']
            data['sources'].append({'label':'Google Search Console API · Resumen de la propiedad','url':snapshot.property_url,'href':link(snapshot.property_url),
                'date':dataset.get('collected_at',job.finished_at.isoformat() if job.finished_at else ''),'hash':'','version':f'{snapshot.search_type} / {snapshot.data_state} / byProperty'})
        for key,label in [('daily','Por fecha'),('queries','Consultas principales'),('pages','Páginas principales')]:
            if key in snapshot.datasets:
                dataset=snapshot.datasets[key]
                data['tables'].append({'label':label,'received':len(dataset['rows']), 'shown':min(MAX_ROWS,len(dataset['rows'])), 'rows':dataset['rows'][:MAX_ROWS]})
                data['sources'].append({'label':'Google Search Console API · '+label,'url':snapshot.property_url,'href':link(snapshot.property_url),'date':dataset.get('collected_at',job.finished_at.isoformat() if job.finished_at else ''),'hash':'','version':f'{snapshot.search_type} / {snapshot.data_state} / {dataset.get("aggregation", "sin declarar")}'})
        data['limits'].append('Cada tabla del reporte muestra hasta 30 filas de las recibidas; la importación original permite consultar y exportar el resto. El resumen se obtuvo por separado de las dimensiones.')
    elif job.kind == AuditJob.Kind.QUALITY:
        snapshot = job.web_quality
        result = snapshot.result
        data['summary'] = 'Auditoría de calidad de una URL: ' + snapshot.requested_url
        data['limits'].append('Una URL y un dispositivo; las puntuaciones de Lighthouse no representan todo el sitio ni confirman indexación, accesibilidad completa o posiciones. TBT no equivale a INP.')
        if snapshot.source == 'import':
            data['limits'].append('Reporte aportado por el usuario: no se ejecutó una medición nueva ni se verificó su autenticidad.')
        data['quality'] = result
        data['cards'] = [{'label': row['label'] + ' / 100', 'value': row['score'] if row['score'] is not None else 'No evaluado'} for row in result.get('categories', [])]
        data['sources'].append({'label': snapshot.get_source_display(), 'url': snapshot.requested_url, 'href': link(snapshot.requested_url), 'date': result.get('fetch_time', ''), 'hash': result.get('input_sha256', ''), 'version': result.get('lighthouse_version', '')})
    elif job.kind == AuditJob.Kind.ANALYTICS:
        from analytics.providers import METRIC_LABELS
        snapshot=job.analytics_import
        data['summary']=f'Datos orgánicos de Analytics para {snapshot.property_id}, del {snapshot.start_date} al {snapshot.end_date}, filtrados por el hostname {job.domain} y el canal Organic Search.'
        data['limits'].append('La zona horaria, moneda, restricciones y muestreo pertenecen a la propiedad de Analytics. No se equiparan sus sesiones a clics de Search Console ni se verifican pedidos de Tiendanube.')
        data['limits'].append('Cada tabla muestra hasta 30 filas recibidas. No se completa una respuesta ausente con ceros ni se presupone configurada la medición comercial.')
        labels={'summary':'Resumen orgánico','landing':'Páginas de entrada','events':'Eventos orgánicos','commerce':'Comercio orgánico'}
        data['analytics_tables']=[]
        for name,dataset in snapshot.datasets.items():
            data['analytics_tables'].append({'label':labels.get(name,name),'metrics':[METRIC_LABELS.get(key,key) for key in dataset['metrics']],'rows':dataset['rows'][:30],
                'received':len(dataset['rows']),'metadata':dataset['metadata']})
            data['sources'].append({'label':'Google Analytics Data API · '+labels.get(name,name),'url':job.domain,'href':'',
                'date':dataset.get('collected_at',''),'hash':'','version':snapshot.property_id+' / hostName exacto / Organic Search'})
        totals=snapshot.datasets.get('summary',{}).get('rows',[])
        if totals:
            metrics=totals[0]['metrics']
            data['cards']=[{'label':'Sesiones orgánicas registradas','value':metrics['sessions']},{'label':'Usuarios activos registrados','value':metrics['activeUsers']}]
    elif job.kind == AuditJob.Kind.INSPECT:
        snapshot=job.search_inspection
        data['summary']='Estado de la versión de la URL conocida por el índice de Google: '+snapshot.inspection_url
        data['limits'].append('Esta consulta no prueba la URL en vivo, no solicita indexación y no garantiza su aparición en resultados.')
        labels={'verdict':'Veredicto de Google','coverageState':'Cobertura','robotsTxtState':'Robots.txt','indexingState':'Permiso de indexación observado','pageFetchState':'Obtención de página','lastCrawlTime':'Último rastreo','googleCanonical':'Canónica de Google','userCanonical':'Canónica declarada','crawledAs':'Rastreador'}
        data['inspection']=[{'label':label,'value':text(snapshot.result[key],4096)} for key,label in labels.items() if key in snapshot.result]
        data['sources'].append({'label':'Google URL Inspection API','url':snapshot.inspection_url,'href':link(snapshot.inspection_url),'date':snapshot.result.get('collected_at',''),'hash':'','version':'Versión conocida por el índice'})
        if not snapshot.result:
            data['limits'].append('No hay una respuesta de inspección guardada. No se interpreta como una URL fuera de Google.')
    elif job.kind == AuditJob.Kind.CATALOG:
        totals=Counter()
        for page in job.pages.all(): totals[page.resource]+=len(page.items)
        data['cards']=[{'label':'Productos recibidos','value':totals['products']},{'label':'Categorías recibidas','value':totals['categories']}]
        data['summary']='Resumen de la lectura del catálogo autorizado. Los recuentos corresponden a elementos recibidos durante esta ejecución.'
        data['limits'].append('La lectura de catálogo no comprueba el HTML publicado, sus canonicals, indexación, precios actuales ni rendimiento. Puede ser parcial; no se exportan fichas completas del catálogo en este documento.')
        data['sources'].append({'label':'Catálogo Tiendanube autorizado','url':job.domain,'href':'','date':job.finished_at.isoformat() if job.finished_at else '', 'hash':'','version':'Lectura de solo lectura'})
    else:
        raise ValueError('Unsupported report source')
    if baseline:
        data['comparison']=compare(baseline,job)
    return data
