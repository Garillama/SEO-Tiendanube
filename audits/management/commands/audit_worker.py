import signal
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from audits.worker import WorkerBusy, claim_next, recover_interrupted, run_job, worker_lock


class Command(BaseCommand):
    help = "Procesa la cola de lecturas de catálogo con un único trabajador PostgreSQL."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Procesa como máximo un trabajo y termina.")

    def handle(self, *args, **options):
        stopping = False

        def request_stop(signum, frame):
            nonlocal stopping
            stopping = True

        previous = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            with worker_lock() as guard:
                recover_interrupted(guard)
                self.stdout.write("Trabajador listo. Una ejecución a la vez; detención con Ctrl+C.")
                while not stopping:
                    job = claim_next(guard)
                    if job:
                        run_job(guard, job, stop=lambda: stopping)
                    if options["once"]:
                        break
                    if not job:
                        time.sleep(2)
        except WorkerBusy as problem:
            raise CommandError(str(problem)) from None
        except DatabaseError:
            raise CommandError("Se perdió el acceso a la base de datos. El trabajador se detuvo sin reintentos automáticos.") from None
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
