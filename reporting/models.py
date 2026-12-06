from django.db import models


class Report(models.Model):
    job = models.OneToOneField('audits.AuditJob', on_delete=models.CASCADE, related_name='report')
    baseline = models.ForeignKey('audits.AuditJob', null=True, on_delete=models.SET_NULL, related_name='comparison_reports')
    template_version = models.CharField(max_length=40, default='codefy-report-1.0')
    snapshot = models.JSONField(default=dict)
    content_hash = models.CharField(max_length=64, blank=True)
    html = models.BinaryField(default=bytes)
    pdf = models.BinaryField(default=bytes)
    html_hash = models.CharField(max_length=64, blank=True)
    pdf_hash = models.CharField(max_length=64, blank=True)
    renderer = models.JSONField(default=dict)
    generated_at = models.DateTimeField(null=True)
