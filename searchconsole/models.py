import uuid
from django.conf import settings
from django.db import models


class SearchConnection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.OneToOneField('workspace.Project', on_delete=models.CASCADE, related_name='search_connection')
    authorized_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    sealed_credentials = models.TextField(editable=False)
    properties = models.JSONField(default=list)
    selected_property = models.CharField(max_length=2048, blank=True)
    connected_at = models.DateTimeField(auto_now_add=True)
    properties_checked_at = models.DateTimeField(auto_now_add=True)


class OAuthAttempt(models.Model):
    project = models.ForeignKey('workspace.Project', on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    state_digest = models.CharField(max_length=64, unique=True, editable=False)
    session_digest = models.CharField(max_length=64, editable=False)
    domain = models.CharField(max_length=253)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)


class SearchImport(models.Model):
    job = models.OneToOneField('audits.AuditJob', on_delete=models.CASCADE, related_name='search_import')
    property_url = models.CharField(max_length=2048)
    start_date = models.DateField()
    end_date = models.DateField()
    search_type = models.CharField(max_length=10, default='web')
    data_state = models.CharField(max_length=10, default='final')
    datasets = models.JSONField(default=dict)


class SearchInspection(models.Model):
    job = models.OneToOneField('audits.AuditJob', on_delete=models.CASCADE, related_name='search_inspection')
    property_url = models.CharField(max_length=2048)
    inspection_url = models.URLField(max_length=2048)
    result = models.JSONField(default=dict)
