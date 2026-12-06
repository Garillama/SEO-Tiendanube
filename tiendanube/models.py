from django.core.exceptions import ValidationError
from django.db import models

from workspace.models import Organization, Project


class StoreGrant(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="store_grants")
    store_id = models.CharField(max_length=15)
    app_slug = models.CharField(max_length=100)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["store_id", "app_slug"], name="unique_store_organization_assignment")]

    def __str__(self):
        return f"Tienda {self.store_id} · {self.organization}"


class StoreConnection(models.Model):
    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name="store_connection")
    grant = models.ForeignKey(StoreGrant, on_delete=models.CASCADE)
    store_name = models.CharField(max_length=300)
    language = models.CharField(max_length=20)
    checked_domain = models.CharField(max_length=253, default="")
    sealed_token = models.TextField(editable=False)
    connected_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.project_id and self.grant_id and self.project.organization_id != self.grant.organization_id:
            raise ValidationError("La tienda y el proyecto deben pertenecer a la misma organización.")

    def __str__(self):
        return f"Conexión de {self.project}"


class CliConnection(models.Model):
    """Reference to a local CLI identity; never stores its credentials."""
    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name="cli_connection")
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    alias = models.CharField(max_length=100)
    store_id = models.CharField(max_length=30)
    checked_domain = models.CharField(max_length=253)
    connected_at = models.DateTimeField(auto_now=True)


class ThemeDownload(models.Model):
    job = models.OneToOneField("audits.AuditJob", on_delete=models.CASCADE, related_name="theme_download")
    connection = models.ForeignKey(CliConnection, null=True, on_delete=models.SET_NULL)
    theme_id = models.CharField(max_length=30)
    theme_name = models.CharField(max_length=200)
    manifest = models.JSONField(default=list)
    complete = models.BooleanField(default=False)
