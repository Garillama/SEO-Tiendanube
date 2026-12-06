from django.contrib import admin
from django.urls import path
from django.contrib.auth import views as auth_views
from workspace import views as workspace
from tiendanube import views as stores
from tiendanube import cli_views
from tiendanube import source_views
from audits import views as audits
from searchconsole import views as search
from reporting import views as reports
from workbench import views as advanced
from analytics import views as analytics

from quality import views as quality
from dashboard import views

urlpatterns = [
    path('projects/<uuid:project_id>/source/', source_views.index, name='source_links'),
    path('projects/<uuid:project_id>/source/reviews/<uuid:job_id>/', source_views.detail, name='source_review'),
    path('projects/<uuid:project_id>/source/matches/<int:match_id>/proposal/', source_views.prepare, name='source_prepare'),
    path('projects/<uuid:project_id>/source/proposals/<int:proposal_id>/', source_views.proposal, name='code_proposal'),
    path('projects/<uuid:project_id>/tiendanube-cli/', cli_views.index, name='theme_cli'),
    path('projects/<uuid:project_id>/tiendanube-cli/<uuid:job_id>/', cli_views.snapshot, name='theme_snapshot'),
    path('projects/<uuid:project_id>/quality/', quality.index, name='quality'),
    path('projects/<uuid:project_id>/quality/<uuid:job_id>/', quality.report, name='quality_report'),
    path("shared/<str:token>/", advanced.shared, name="shared_report"),
    path("integrations/analytics/callback/", analytics.callback, name="analytics_callback"),
    path("projects/<uuid:project_id>/advanced/", advanced.index, name="advanced"),
    path("projects/<uuid:project_id>/context/", advanced.context, name="seo_context"),
    path("projects/<uuid:project_id>/keywords/", advanced.keywords, name="keywords"),
    path("projects/<uuid:project_id>/keywords/import/", advanced.import_search, name="keyword_import"),
    path("projects/<uuid:project_id>/keywords/export/", advanced.keyword_export, name="keyword_export"),
    path("projects/<uuid:project_id>/keywords/<int:keyword_id>/", advanced.keyword_history, name="keyword_history"),
    path("projects/<uuid:project_id>/evidence/<str:kind>/", advanced.evidence, name="research_evidence"),
    path("projects/<uuid:project_id>/evidence/<str:kind>/export/", advanced.evidence_export, name="evidence_export"),
    path("projects/<uuid:project_id>/assistant/", advanced.assistant, name="local_assistant"),
    path("projects/<uuid:project_id>/agent-access/", advanced.access, name="agent_access"),
    path("projects/<uuid:project_id>/agent-access/<int:grant_id>/revoke/", advanced.revoke_grant, name="revoke_agent_access"),
    path("projects/<uuid:project_id>/report-shares/<int:report_id>/", advanced.shares, name="report_shares"),
    path("projects/<uuid:project_id>/report-shares/<int:report_id>/preview/<str:scope>/", advanced.share_preview, name="share_preview"),
    path("projects/<uuid:project_id>/report-shares/revoke/<int:share_id>/", advanced.revoke_share, name="revoke_report_share"),
    path("projects/<uuid:project_id>/indexnow/", advanced.indexnow, name="indexnow_preparation"),
    path("projects/<uuid:project_id>/indexnow/download/", advanced.indexnow_download, name="indexnow_download"),
    path("projects/<uuid:project_id>/analytics/", analytics.index, name="analytics"),
    path("projects/<uuid:project_id>/analytics/connect/", analytics.connect, name="analytics_connect"),
    path("projects/<uuid:project_id>/analytics/select/", analytics.select, name="analytics_select"),
    path("projects/<uuid:project_id>/analytics/disconnect/", analytics.disconnect, name="analytics_disconnect"),
    path("projects/<uuid:project_id>/analytics/reports/<uuid:job_id>/", analytics.report, name="analytics_report"),
    path("projects/<uuid:project_id>/reports/", reports.index, name="reports"),
    path("projects/<uuid:project_id>/reports/<uuid:job_id>/", reports.detail, name="report_detail"),
    path("projects/<uuid:project_id>/reports/<uuid:job_id>/<str:format>/", reports.artifact, name="report_artifact"),
    path("integrations/google/callback/", search.callback, name="search_callback"),
    path("projects/<uuid:project_id>/search-console/inspect/", search.inspect, name="search_inspect"),
    path("projects/<uuid:project_id>/search-console/inspections/<uuid:job_id>/", search.inspection_report, name="search_inspection_report"),
    path("projects/<uuid:project_id>/search-console/export/<uuid:job_id>/", search.export, name="search_export"),
    path("projects/<uuid:project_id>/search-console/compare/", search.compare, name="search_compare"),
    path("projects/<uuid:project_id>/search-console/", search.overview, name="search_console"),
    path("projects/<uuid:project_id>/search-console/connect/", search.start, name="search_connect"),
    path("projects/<uuid:project_id>/search-console/properties/", search.properties, name="search_properties"),
    path("projects/<uuid:project_id>/search-console/disconnect/", search.disconnect, name="search_disconnect"),
    path("projects/<uuid:project_id>/search-console/reports/<uuid:job_id>/", search.report, name="search_report"),
    path("", views.home, name="home"),
    path("health/", views.health, name="health"),
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("stores/assignments/", stores.grants, name="store_grants"),
    path("stores/assignments/<int:grant_id>/revoke/", stores.revoke, name="store_revoke"),
    path("projects/<uuid:project_id>/catalog/<str:resource>/", stores.catalog, name="catalog"),
    path("projects/<uuid:project_id>/jobs/", audits.jobs, name="audit_jobs"),
    path("projects/<uuid:project_id>/jobs/<uuid:job_id>/", audits.detail, name="audit_job"),
    path("projects/<uuid:project_id>/jobs/<uuid:job_id>/cancel/", audits.request_cancel, name="audit_cancel"),
    path("projects/<uuid:project_id>/jobs/<uuid:job_id>/diagnostics/", audits.diagnostics, name="audit_diagnostics"),
    path("projects/<uuid:project_id>/jobs/<uuid:job_id>/diagnose/", audits.diagnose_saved, name="audit_diagnose_saved"),
    path("projects/<uuid:project_id>/connect/", stores.connect, name="store_connect"),
    path("projects/<uuid:project_id>/disconnect/", stores.disconnect, name="store_disconnect"),
    path("app/", workspace.index, name="workspace"),
    path("organizations/new/", workspace.organization_create, name="organization_create"),
    path("organizations/<uuid:organization_id>/", workspace.organization_detail, name="organization"),
    path("organizations/<uuid:organization_id>/projects/new/", workspace.project_edit, name="project_create"),
    path("organizations/<uuid:organization_id>/projects/<uuid:project_id>/edit/", workspace.project_edit, name="project_edit"),
    path("organizations/<uuid:organization_id>/members/<int:member_id>/", workspace.member_change, name="member_change"),
    path("organizations/<uuid:organization_id>/invite/", workspace.invitation_issue, name="invitation_issue"),
    path("organizations/<uuid:organization_id>/invitations/<int:invitation_id>/revoke/", workspace.invitation_revoke, name="invitation_revoke"),
    path("invitations/<str:token>/", workspace.invitation_accept, name="invitation_accept"),
    path("projects/<uuid:project_id>/", workspace.project_detail, name="project"),
    path("projects/<uuid:project_id>/state/<str:action>/", workspace.project_state, name="project_state"),
    path("projects/<uuid:project_id>/access/", workspace.project_access, name="project_access"),
]
