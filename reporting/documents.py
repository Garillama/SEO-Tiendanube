import base64
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from django.conf import settings
from django.template.loader import render_to_string


def assets():
    root = settings.BASE_DIR / 'static/brand'
    def data(name, mime):
        return 'data:'+mime+';base64,'+base64.b64encode((root/name).read_bytes()).decode()
    return {'logo':data('codefy-logo.svg','image/svg+xml'), 'geist':data('geist.woff2','font/woff2'), 'serif':data('instrument-serif-italic.woff2','font/woff2')}


def render(snapshot, content_hash, generated_at):
    bundled=assets()
    css=(Path(__file__).parent/'report.css').read_text().replace('GEIST_DATA',bundled['geist']).replace('SERIF_DATA',bundled['serif'])
    def date_label(value):
        if not value:
            return 'Sin fecha registrada'
        try:
            parsed=datetime.fromisoformat(str(value))
            return parsed.astimezone(ZoneInfo('America/Mexico_City')).strftime('%d/%m/%Y · %H:%M')+' (hora CDMX)'
        except (ValueError,TypeError):
            return str(value)
    display=deepcopy(snapshot)
    for name in ('source','baseline'):
        if display.get(name):
            display[name]['finished_at']=date_label(display[name].get('finished_at'))
    for item in display.get('sources',[]):
        item['date']=date_label(item.get('date'))
    for item in display.get('findings',[]):
        item['captured_at']=date_label(item.get('captured_at'))
    return render_to_string('reporting/document.html', {'data':display, 'stylesheet':css,'logo':bundled['logo'],
        'content_hash':content_hash,'generated_at':date_label(generated_at.isoformat()),
        'font_licenses':'\n'.join((settings.BASE_DIR/'static/brand'/name).read_text() for name in ('Geist-OFL.txt','Instrument-Serif-OFL.txt'))}).encode()
