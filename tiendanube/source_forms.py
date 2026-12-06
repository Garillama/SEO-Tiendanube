from django import forms
from django.utils import timezone

from audits.models import AuditJob
from .models import ThemeDownload
from .source_services import MAX_EDIT


class AuditChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f'{obj.get_kind_display()} · {timezone.localtime(obj.created_at):%d/%m/%Y %H:%M} · {obj.status_label}'


class DownloadChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f'{obj.theme_name} · {obj.theme_id} · {timezone.localtime(obj.job.created_at):%d/%m/%Y %H:%M}'


class SourceForm(forms.Form):
    audit = AuditChoice(queryset=AuditJob.objects.none(), label='Auditoría con hallazgos')
    download = DownloadChoice(queryset=ThemeDownload.objects.none(), label='Copia de la plantilla')

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['audit'].queryset = AuditJob.objects.filter(project=project, domain=project.domain,
            kind__in=['crawl', 'diagnosis'], status__in=['succeeded', 'limited'],
            summary__diagnostic__complete=True, diagnostics__findings__isnull=False).distinct()
        self.fields['download'].queryset = ThemeDownload.objects.filter(job__project=project,
            job__domain=project.domain, complete=True, job__status='succeeded').select_related('job').defer('manifest')


class ProposalForm(forms.Form):
    proposed = forms.CharField(label='Código propuesto del archivo completo', strip=False,
        max_length=MAX_EDIT, widget=forms.Textarea(attrs={'rows': 18, 'spellcheck': 'false', 'class': 'code-input'}))
    explanation = forms.CharField(label='Qué cambia y por qué', max_length=4000,
        widget=forms.Textarea(attrs={'rows': 4}))


class RevisionForm(forms.Form):
    revision_hash = forms.RegexField(regex=r'\A[a-f0-9]{64}\Z', widget=forms.HiddenInput)
