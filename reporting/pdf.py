import json
import os
import selectors
import signal
import subprocess
import sys
import time
from pathlib import Path
from .documents import assets


class ReportError(Exception):
    def __init__(self):
        super().__init__('No se pudo generar el PDF dentro de sus límites. El HTML guardado sigue disponible; revisa la configuración del exportador antes de repetir.')


def export(html, checkpoint):
    payload=json.dumps({'html':html.decode(),'assets':list(assets().values())}).encode()
    if len(payload)>2*1024*1024:
        raise ReportError()
    environment={key:os.environ[key] for key in ('PATH','LANG','LC_ALL','SYSTEMROOT') if key in os.environ}
    process=subprocess.Popen([sys.executable,'-m','reporting.pdf_runner'],cwd=Path(__file__).resolve().parent.parent,
        env=environment,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True)
    selector=selectors.DefaultSelector()
    selector.register(process.stdout,selectors.EVENT_READ)
    result=bytearray()
    deadline=time.monotonic()+60
    try:
        try:
            process.stdin.write(payload)
            process.stdin.close()
        except BrokenPipeError:
            raise ReportError() from None
        while True:
            checkpoint()
            if time.monotonic()>=deadline:
                raise ReportError()
            if not selector.select(.2):
                continue
            chunk=os.read(process.stdout.fileno(),65536)
            if not chunk:
                break
            result.extend(chunk)
            if len(result)>8*1024*1024+4096:
                raise ReportError()
        if process.wait(timeout=3)!=0:
            raise ReportError()
        header, separator, pdf=bytes(result).partition(b'\n')
        if not separator or len(header)>4096 or not pdf.startswith(b'%PDF-'):
            raise ReportError()
        try:
            metadata=json.loads(header)
            if metadata['name']!='WeasyPrint' or type(metadata['pages']) is not int or not 1 <= metadata['pages'] <=100:
                raise ValueError
        except (ValueError,KeyError,TypeError):
            raise ReportError() from None
        return pdf,metadata
    finally:
        selector.close()
        if process.poll() is None:
            os.killpg(process.pid,signal.SIGTERM)
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL)
                process.wait(timeout=2)
        if not process.stdin.closed:
            process.stdin.close()
        process.stdout.close()
