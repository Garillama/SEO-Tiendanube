from django.core.management.base import BaseCommand,CommandError

class Command(BaseCommand):
    help='Sirve por stdio las lecturas MCP explícitamente autorizadas de un proyecto.'
    def handle(self,*args,**kwargs):
        from workbench.mcp_server import serve
        try: serve()
        except ValueError: raise CommandError('No se pudo iniciar MCP. Revisa la credencial privada y los permisos de la conexión.') from None
