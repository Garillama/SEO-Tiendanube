from django import forms


class AuditForm(forms.Form):
    max_pages = forms.IntegerField(
        label="Máximo de páginas a consultar", min_value=2, max_value=20, initial=4,
        help_text="Se alternan productos y categorías. Cada página solicita hasta 30 elementos. Máximo: 20 páginas por trabajo.",
    )
