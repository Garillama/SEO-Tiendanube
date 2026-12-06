"""Presentation-only navigation, built from the already authorized view context."""
from django import template
from django.urls import reverse

register = template.Library()


@register.inclusion_tag('layout/navigation.html', takes_context=True)
def app_navigation(context):
    request = context['request']
    project = context.get('project')
    current = request.resolver_match.url_name if request.resolver_match else ''
    groups = []

    def item(label, route, icon, *, args=(), active=()):
        return {'label': label, 'href': reverse(route, args=args), 'icon': icon,
                'active': current in (route, *active)}

    groups.append({'label': 'Espacio de trabajo', 'items': [
        item('Mis proyectos', 'workspace', 'grid'),
    ]})
    if project is not None:
        args = (project.pk,)
        groups.append({'label': 'Tu proyecto', 'items': [
            item('Vista general', 'project', 'overview', args=args, active=('project_edit',)),
            item('Rendimiento y calidad', 'quality', 'bars', args=args, active=('quality_report',)),
            item('Auditorías del sitio', 'audit_jobs', 'scan', args=args,
                 active=('audit_job','audit_diagnostics','audit_diagnose_saved')),
            item('Search Console', 'search_console', 'chart', args=args,
                 active=('search_report','search_compare','search_inspect','search_inspection_report')),
            item('Analytics 4', 'analytics', 'bars', args=args, active=('analytics_report',)),
            item('Palabras clave', 'keywords', 'search', args=args, active=('keyword_history',)),
            item('Reportes', 'reports', 'file', args=args, active=('report_detail','report_shares','share_preview')),
        ]})
        groups.append({'label': 'Herramientas', 'items': [
            item('Plantillas Tiendanube', 'theme_cli', 'terminal', args=args, active=('theme_snapshot',)),
            item('Hallazgos y código', 'source_links', 'file', args=args, active=('source_review', 'source_prepare', 'code_proposal')),
            item('Contexto de marca', 'seo_context', 'globe', args=args),
            item('Muestras y conexiones', 'advanced', 'layers', args=args, active=('research_evidence',)),
            item('Asistente local', 'local_assistant', 'chat', args=args),
        ]})
        if context.get('manage') or request.user.is_superuser:
            groups[-1]['items'].append(item('Acceso para agentes', 'agent_access', 'terminal', args=args))
    if request.user.is_superuser:
        groups.append({'label': 'Administración', 'items': [
            item('Tiendas autorizadas', 'store_grants', 'store'),
            item('Crear organización', 'organization_create', 'plus'),
            item('Administración', 'admin:index', 'settings'),
        ]})
    return {'groups': groups}
