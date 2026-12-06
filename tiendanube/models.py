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
