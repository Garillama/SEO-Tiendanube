from django.conf import settings
from django.db import models


class ProjectContext(models.Model):
    project=models.OneToOneField('workspace.Project',on_delete=models.CASCADE,related_name='seo_context')
    brand=models.CharField(max_length=120,blank=True)
    audience=models.CharField(max_length=500,blank=True)
    notes=models.TextField(blank=True)
    competitors=models.JSONField(default=list)
    updated_at=models.DateTimeField(auto_now=True)


class Keyword(models.Model):
    project=models.ForeignKey('workspace.Project',on_delete=models.CASCADE,related_name='keywords')
    phrase=models.CharField(max_length=200)
    normalized=models.CharField(max_length=400)
    country=models.CharField(max_length=2,blank=True)
    language=models.CharField(max_length=10,default='und')
    device=models.CharField(max_length=10,default='all')
    tags=models.JSONField(default=list)
    favorite=models.BooleanField(default=False)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['normalized','id']
        constraints=[models.UniqueConstraint(fields=['project','normalized','country','language','device'],name='unique_project_keyword_market')]


class KeywordObservation(models.Model):
    keyword=models.ForeignKey(Keyword,on_delete=models.CASCADE,related_name='observations')
    source_job=models.ForeignKey('audits.AuditJob',on_delete=models.CASCADE)
    source=models.CharField(max_length=40,default='Google Search Console API')
    property_url=models.CharField(max_length=2048)
    start_date=models.DateField()
    end_date=models.DateField()
    status=models.CharField(max_length=30)
    clicks=models.FloatField(null=True)
    impressions=models.FloatField(null=True)
    ctr=models.FloatField(null=True)
    position=models.FloatField(null=True)
    recorded_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['-end_date','-recorded_at']
        constraints=[models.UniqueConstraint(fields=['keyword','source_job'],name='one_keyword_observation_per_source')]


class Evidence(models.Model):
    project=models.ForeignKey('workspace.Project',on_delete=models.CASCADE,related_name='research_evidence')
    kind=models.CharField(max_length=12,choices=[('backlink','Backlink declarado'),('local','Observación local'),('ai','Muestra de IA')])
    fingerprint=models.CharField(max_length=64)
    payload=models.JSONField(default=dict)
    source=models.CharField(max_length=120)
    observed_on=models.DateField()
    country=models.CharField(max_length=2,blank=True)
    language=models.CharField(max_length=10,default='und')
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['-observed_on','-id']
        constraints=[models.UniqueConstraint(fields=['project','kind','fingerprint'],name='unique_project_evidence')]


class Conversation(models.Model):
    project=models.ForeignKey('workspace.Project',on_delete=models.CASCADE)
    user=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    messages=models.JSONField(default=list)
    created_at=models.DateTimeField(auto_now_add=True)


class AccessGrant(models.Model):
    project=models.ForeignKey('workspace.Project',on_delete=models.CASCADE)
    creator=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    label=models.CharField(max_length=100)
    token_digest=models.CharField(max_length=64,unique=True,editable=False)
    topics=models.JSONField(default=list)
    expires_at=models.DateTimeField()
    revoked=models.BooleanField(default=False)
    created_at=models.DateTimeField(auto_now_add=True)


class PublicShare(models.Model):
    report=models.ForeignKey('reporting.Report',on_delete=models.CASCADE)
    creator=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    token_digest=models.CharField(max_length=64,unique=True,editable=False)
    scope=models.CharField(max_length=15)
    snapshot=models.JSONField(default=dict)
    html=models.BinaryField()
    expires_at=models.DateTimeField()
    allow_embed=models.BooleanField(default=False)
    revoked=models.BooleanField(default=False)
    consent_at=models.DateTimeField(auto_now_add=True)


class IndexNowPreparation(models.Model):
    project=models.OneToOneField('workspace.Project',on_delete=models.CASCADE)
    domain=models.CharField(max_length=253)
    key=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
