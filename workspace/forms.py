from urllib.parse import urlsplit

from django import forms
from django.core.validators import validate_domain_name

from .models import Membership, Organization, Project, ProjectAccess


class OrganizationForm(forms.ModelForm):
    class Meta:
        model = Organization
        fields = ["name"]


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ["name", "domain"]
        labels = {"domain": "Dominio del sitio"}
        help_texts = {"domain": "Puedes auditar un sitio público sin conectar Tiendanube. Indica solo el dominio."}

    def clean_domain(self):
        value = self.cleaned_data["domain"].strip()
        if not value:
            return value
        try:
            url = urlsplit(value if "://" in value else "https://" + value)
            port = url.port
        except ValueError:
            raise forms.ValidationError("El dominio no es válido.") from None
        if url.scheme not in {"http", "https"} or url.username or url.password or port or url.query or url.fragment or url.path not in {"", "/"}:
            raise forms.ValidationError("Indica solo el dominio del sitio, sin rutas ni parámetros.")
        try:
            host = (url.hostname or "").encode("idna").decode().lower()
        except UnicodeError:
            raise forms.ValidationError("El dominio no es válido.") from None
        validate_domain_name(host)
        return host


class InvitationForm(forms.Form):
    username = forms.CharField(label="Usuario de la cuenta que recibirá la invitación", max_length=150)


class MembershipForm(forms.Form):
    role = forms.ChoiceField(label="Rol", choices=Membership.Role.choices)


class ProjectAccessForm(forms.Form):
    membership = forms.ModelChoiceField(label="Persona", queryset=Membership.objects.none())
    role = forms.ChoiceField(label="Acceso", choices=ProjectAccess.Role.choices)

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["membership"].queryset = Membership.objects.filter(organization=organization).select_related("user", "organization")


class ProjectFilterForm(forms.Form):
    q = forms.CharField(label="Buscar proyectos", max_length=120, required=False)
    organization = forms.ModelChoiceField(label="Organización", queryset=Organization.objects.none(), required=False, empty_label="Todas mis organizaciones")

    def __init__(self, *args, organizations, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["organization"].queryset = organizations
