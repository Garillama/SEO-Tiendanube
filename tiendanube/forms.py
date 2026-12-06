from django import forms

from workspace.models import Organization
from .models import StoreGrant


class GrantForm(forms.Form):
    organization = forms.ModelChoiceField(label="Organización", queryset=Organization.objects.all())
    store_id = forms.RegexField(label="ID de tienda autorizada", regex=r"^[1-9][0-9]{0,14}$", max_length=15)


class ConnectForm(forms.Form):
    grant = forms.ModelChoiceField(label="Tienda asignada a la organización", queryset=StoreGrant.objects.none())

    def __init__(self, *args, organization, app_slug, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["grant"].queryset = StoreGrant.objects.filter(organization=organization, app_slug=app_slug)


class CatalogFilterForm(forms.Form):
    page = forms.IntegerField(label="Página", min_value=1, max_value=100000, initial=1)
    q = forms.CharField(label="Buscar dentro de esta página", max_length=120, required=False)
