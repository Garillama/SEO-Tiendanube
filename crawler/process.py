"""Bounded subprocess streaming. No credentials or proxy environment reach the crawler."""
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys

MAX_EVENT_BYTES = 8 * 1024 * 1024

MESSAGES = {
    "http_blocked": "El sitio respondió 403 o 429. El rastreo se detuvo sin reintentos.",
    "robots_unavailable": "No se pudo comprobar robots.txt. El rastreo se detuvo antes de recorrer el sitio.",
    "blocked_destination": "El destino DNS incluye direcciones privadas o no permitidas. No se realizó la conexión.",
    "download_failed": "No se pudo descargar un recurso con los límites de conexión y tamaño establecidos. No se reintentó.",
    "body_too_large": "El recurso supera el límite de tamaño permitido: HTML 2 MiB, sitemap 1 MiB y robots.txt 512 KiB. El rastreo se detuvo sin reintentos.",
    "process_failed": "El proceso de rastreo no terminó correctamente. Los resultados guardados se conservan.",
}


class CrawlError(Exception):
    def __init__(self, code="process_failed"):
        super().__init__(MESSAGES.get(code, MESSAGES["process_failed"]))


def crawl_events(domain, budget, checkpoint):
    root = Path(__file__).resolve().parent.parent
    environment = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT") if key in os.environ}
    environment["PYTHONUNBUFFERED"] = "1"
    process = subprocess.Popen([sys.executable, "-m", "crawler.runner", "--domain", domain, "--budget", str(budget)],
        cwd=root, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    buffer = bytearray()
    done = False
    try:
        while True:
            checkpoint()
            if not selector.select(timeout=0.2):
                continue
            data = os.read(process.stdout.fileno(), 65536)
            if not data:
                break
            buffer.extend(data)
            if len(buffer) > MAX_EVENT_BYTES:
                raise CrawlError()
            while b"\n" in buffer:
                raw, _, remaining = buffer.partition(b"\n")
                buffer = bytearray(remaining)
                try:
                    event = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise CrawlError() from None
                if not isinstance(event, dict) or event.get("event") not in {"page", "done"} or done:
                    raise CrawlError()
                checkpoint()
                yield event
                if event["event"] == "done":
                    done = True
                else:
                    # No new request is scheduled until the parent commits and authorizes it.
                    checkpoint()
                    try:
                        process.stdin.write(b"continue\n")
                        process.stdin.flush()
                    except BrokenPipeError:
                        raise CrawlError() from None
        if not done or buffer or process.wait(timeout=5) != 0:
            raise CrawlError()
    finally:
        selector.close()
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=2)
        process.stdin.close()
        process.stdout.close()
