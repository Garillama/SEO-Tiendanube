from django import forms
from .models import AuditJob, Finding


class AuditForm(forms.Form):
    kind = forms.ChoiceField(label="Tipo de trabajo", choices=[(AuditJob.Kind.CATALOG, "Catálogo Tiendanube (requiere conexión)"), (AuditJob.Kind.CRAWL, "Rastreo y diagnóstico público")], initial="crawl", required=False)
    max_pages = forms.IntegerField(
        label="Presupuesto de consultas", min_value=2, max_value=20, initial=4,
        help_text="Catálogo: páginas de hasta 30 elementos. Rastreo: hasta 20 recursos, incluidos robots.txt, sitemaps y redirecciones.",
    )

    def clean_kind(self):
        return self.cleaned_data["kind"] or AuditJob.Kind.CATALOG


class DiagnosticFilterForm(forms.Form):
    priority = forms.ChoiceField(label="Prioridad", required=False, choices=[("", "Todas"), *Finding.Priority.choices])
    category = forms.ChoiceField(label="Área", required=False, choices=[("", "Todas"), *Finding.Category.choices])
    certainty = forms.ChoiceField(label="Comprobación", required=False, choices=[("", "Todas"), *Finding.Certainty.choices])
