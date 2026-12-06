from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from django import forms
from .services import validate_dates


class InspectionForm(forms.Form):
    inspection_url = forms.URLField(label='URL del proyecto', max_length=2048)


class ImportForm(forms.Form):
    start_date = forms.DateField(label='Desde', widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    end_date = forms.DateField(label='Hasta', widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        end = datetime.now(ZoneInfo('America/Los_Angeles')).date() - timedelta(days=3)
        self.fields['start_date'].initial = end-timedelta(days=27)
        self.fields['end_date'].initial = end

    def clean(self):
        data = super().clean()
        if data.get('start_date') and data.get('end_date'):
            validate_dates(data['start_date'], data['end_date'])
        return data
