from django.apps import AppConfig
from django.contrib.admin.apps import AdminConfig


class WorkspaceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "workspace"
    verbose_name = "Organizaciones y proyectos"


class OperatorAdminConfig(AdminConfig):
    default_site = "workspace.admin_site.OperatorAdminSite"
