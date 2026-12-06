from django import forms
from django.utils import timezone

COUNTRIES=[('','Sin segmentar'),('MX','México'),('US','Estados Unidos'),('ES','España'),('CO','Colombia'),('AR','Argentina'),('CL','Chile'),('PE','Perú')]
LANGUAGES=[('und','Sin segmentar'),('es','Español'),('en','Inglés'),('pt','Portugués')]
DEVICES=[('all','Todos / sin segmentar'),('mobile','Móvil'),('desktop','Computadora')]
TOPICS=[('context','Contexto'),('keywords','Palabras y observaciones'),('diagnostics','Hallazgos guardados'),('reports','Lista de reportes'),('opportunities','Oportunidades de Search Console'),('evidence','Muestras propias')]

class ContextForm(forms.Form):
    brand=forms.CharField(label='Marca',max_length=120,required=False)
    audience=forms.CharField(label='Público y mercado',max_length=500,required=False)
    competitors=forms.CharField(label='Dominios de referencia, uno por línea (hasta 10)',required=False,widget=forms.Textarea,max_length=2600)
    notes=forms.CharField(label='Contexto del negocio',required=False,max_length=4000,widget=forms.Textarea)

class KeywordForm(forms.Form):
    phrase=forms.CharField(label='Palabra o consulta',max_length=200)
    country=forms.ChoiceField(label='País',choices=COUNTRIES,required=False)
    language=forms.ChoiceField(label='Idioma',choices=LANGUAGES,initial='und')
    device=forms.ChoiceField(label='Dispositivo',choices=DEVICES,initial='all')
    tags=forms.CharField(label='Etiquetas separadas por comas (hasta 10)',max_length=510,required=False)
    favorite=forms.BooleanField(label='Seguir y marcar como favorita',required=False)

class EvidenceForm(forms.Form):
    source=forms.CharField(label='Fuente declarada',max_length=120)
    observed_on=forms.DateField(label='Fecha de la muestra',widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    country=forms.ChoiceField(label='País',choices=COUNTRIES,required=False)
    language=forms.ChoiceField(label='Idioma',choices=LANGUAGES,initial='und')
    def clean_observed_on(self):
        value=self.cleaned_data['observed_on']
        if value>timezone.now().date(): raise forms.ValidationError('La fecha no puede estar en el futuro.')
        return value

class BacklinkForm(EvidenceForm):
    source_url=forms.URLField(label='Página que enlaza',max_length=2048)
    target_url=forms.URLField(label='Página de destino del proyecto',max_length=2048)
    anchor=forms.CharField(label='Texto del enlace',max_length=300,required=False)
    link_type=forms.ChoiceField(label='Relación declarada',choices=[('unknown','Sin comprobar'),('follow','Follow declarado'),('nofollow','Nofollow declarado'),('sponsored','Patrocinado declarado')])

class LocalForm(EvidenceForm):
    business=forms.CharField(label='Negocio',max_length=200)
    phrase=forms.CharField(label='Palabra local',max_length=200)
    latitude=forms.DecimalField(label='Latitud del punto',max_digits=9,decimal_places=6,min_value=-90,max_value=90)
    longitude=forms.DecimalField(label='Longitud del punto',max_digits=10,decimal_places=6,min_value=-180,max_value=180)
    radius_km=forms.IntegerField(label='Radio del área (km)',min_value=1,max_value=100,initial=5)
    status=forms.ChoiceField(label='Resultado de la muestra',choices=[('observed','Posición observada y declarada'),('not_observed','No observado en la muestra'),('error','La consulta falló')])
    position=forms.IntegerField(label='Posición (solo si fue observada)',min_value=1,max_value=100,required=False)
    def clean(self):
        value=super().clean()
        if (value.get('status')=='observed') != (value.get('position') is not None):
            raise forms.ValidationError('Indica posición únicamente cuando el resultado sea observado.')
        return value

class AISampleForm(EvidenceForm):
    model=forms.CharField(label='Modelo utilizado',max_length=120)
    prompt=forms.CharField(label='Consulta realizada',max_length=1000,widget=forms.Textarea)
    response=forms.CharField(label='Respuesta obtenida',max_length=8000,widget=forms.Textarea)
    citations=forms.CharField(label='Fuentes citadas, una URL por línea (hasta 10)',required=False,max_length=21000,widget=forms.Textarea)

class GrantForm(forms.Form):
    label=forms.CharField(label='Nombre de la conexión MCP',max_length=100)
    topics=forms.MultipleChoiceField(label='Lecturas autorizadas',choices=TOPICS,widget=forms.CheckboxSelectMultiple)
    days=forms.IntegerField(label='Vigencia en días',min_value=1,max_value=90,initial=7)

class ShareForm(forms.Form):
    scope=forms.ChoiceField(label='Contenido que se publicará',choices=[('summary','Solo resumen y alcance'),('findings','Resumen y hallazgos, sin evidencia detallada')])
    days=forms.IntegerField(label='Vigencia del enlace en días',min_value=1,max_value=30,initial=7)
    allow_embed=forms.BooleanField(label='Permitir incrustar esta vista en otros sitios',required=False)
    consent=forms.BooleanField(label='Autorizo publicar el contenido seleccionado para cualquiera que tenga el enlace')

class MessageForm(forms.Form):
    message=forms.CharField(label='Pregunta sobre los datos guardados del proyecto',max_length=1000,widget=forms.Textarea)
