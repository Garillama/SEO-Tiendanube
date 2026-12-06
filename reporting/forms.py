from django import forms
from audits.models import AuditJob
from .services import SOURCE_KINDS


class ReportForm(forms.Form):
    source=forms.ModelChoiceField(label='Lectura de origen',queryset=AuditJob.objects.none())
    baseline=forms.ModelChoiceField(label='Lectura anterior para comparar (opcional)',required=False,queryset=AuditJob.objects.none())

    def __init__(self,*args,project,**kwargs):
        super().__init__(*args,**kwargs)
        choices=AuditJob.objects.filter(project=project,kind__in=SOURCE_KINDS).exclude(status__in=['queued','running'])
        recent=list(choices.values_list('pk',flat=True)[:200])
        choices=choices.filter(pk__in=recent)
        for name in ('source','baseline'):
            self.fields[name].queryset=choices
            self.fields[name].label_from_instance=lambda job:f'{job.get_kind_display()} · {job.created_at:%Y-%m-%d %H:%M} · {job.status_label} · {str(job.pk)[:8]}'
