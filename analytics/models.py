import uuid
from django.conf import settings
from django.db import models

class AnalyticsConnection(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    project=models.OneToOneField('workspace.Project',on_delete=models.CASCADE,related_name='analytics_connection')
    authorized_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL)
    sealed_credentials=models.TextField(editable=False)
    properties=models.JSONField(default=list)
    selected_property=models.CharField(max_length=40,blank=True)
    checked_domain=models.CharField(max_length=253)
    connected_at=models.DateTimeField(auto_now_add=True)

class AnalyticsAttempt(models.Model):
    project=models.ForeignKey('workspace.Project',on_delete=models.CASCADE)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    state_digest=models.CharField(max_length=64,unique=True)
    session_digest=models.CharField(max_length=64)
    domain=models.CharField(max_length=253)
    expires_at=models.DateTimeField()
    used_at=models.DateTimeField(null=True)

class AnalyticsImport(models.Model):
    job=models.OneToOneField('audits.AuditJob',on_delete=models.CASCADE,related_name='analytics_import')
    connection=models.ForeignKey(AnalyticsConnection,null=True,on_delete=models.SET_NULL)
    property_id=models.CharField(max_length=40)
    start_date=models.DateField()
    end_date=models.DateField()
    datasets=models.JSONField(default=dict)
