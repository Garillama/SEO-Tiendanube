from django import forms
from .models import AuditJob


class AuditForm(forms.Form):
    kind = forms.ChoiceField(label="Tipo de trabajo", choices=AuditJob.Kind.choices, initial="catalog", required=False)
    max_pages = forms.IntegerField(
        label="Presupuesto de consultas", min_value=2, max_value=20, initial=4,
        help_text="Catálogo: páginas de hasta 30 elementos. Rastreo: hasta 20 recursos, incluidos robots.txt, sitemaps y redirecciones.",
    )

    def clean_kind(self):
        return self.cleaned_data["kind"] or AuditJob.Kind.CATALOG
