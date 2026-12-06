from django import forms
from .results import MAX_REPORT, QualityError, target


class QualityForm(forms.Form):
    url = forms.URLField(label='URL pública que quieres analizar', max_length=2048,
                         help_text='HTTPS, dentro del dominio del proyecto y sin parámetros. Puedes analizar la home, una categoría o una ficha.')
    strategy = forms.ChoiceField(label='Dispositivo', choices=[('mobile', 'Móvil'), ('desktop', 'Computadora')])

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.project = project
        self.fields['url'].initial = 'https://' + project.domain + '/'

    def clean_url(self):
        try:
            return target(self.cleaned_data['url'], self.project.domain)
        except QualityError:
            raise forms.ValidationError('Usa una URL HTTPS pública del dominio de este proyecto, sin parámetros ni rutas de acceso privado.') from None


class LighthouseImportForm(forms.Form):
    report = forms.FileField(label='Reporte Lighthouse en JSON', help_text='Exporta JSON desde Lighthouse en Chrome. Máximo 12 MiB. Se guardan resultados seleccionados, sin capturas de pantalla ni HTML completo.')

    def clean_report(self):
        report = self.cleaned_data['report']
        if report.size > MAX_REPORT:
            raise forms.ValidationError('El reporte supera 12 MiB.')
        return report
