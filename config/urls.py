from django.contrib import admin
from django.urls import path
from django.contrib.auth import views as auth_views
from workspace import views as workspace
from tiendanube import views as stores
from audits import views as audits

from dashboard import views

urlpatterns = [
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
