# SEO-Tiendanube

Aplicación de Codefy para conectar tiendas Tiendanube, revisar su SEO y generar reportes con evidencia.

La base utiliza Python y Django 5.2 LTS. El desarrollo se organiza en [el plan de implementación](docs/PLAN.md), con una interfaz prevista en HTML, CSS y HTMX, PostgreSQL y un proceso separado para las auditorías.

El [alcance de la fase 1](docs/fase-1/README.md) documenta 28 capacidades, sus criterios de aceptación y las dependencias que se incorporarán por etapa.

## Estado actual

- Entorno Python exclusivo y dependencias fijadas en `uv.lock`.
- Preparación y comprobaciones reproducibles con `scripts/setup.sh` y `scripts/check.sh`.
- Django, Psycopg, HTTPX y Cryptography instalados para la base del proyecto.
- Página inicial, endpoint de estado y configuración local privada.
- PostgreSQL 16.15 privado en `127.0.0.1:5433`, con usuario y base de pruebas exclusivos.
- Migraciones y 13 pruebas verificadas sobre PostgreSQL; copia y restauración temporal comprobadas.
- El prototipo SQLite se conserva como perfil de desarrollo alternativo.

La [fase 4](docs/fase-4/README.md) incorpora cuentas, organizaciones y permisos por proyecto. El primer operador se prepara con `manage.py createsuperuser`; no hay contraseña predeterminada ni registro público. Las conexiones con tiendas y auditorías se incorporan siguiendo el plan.

## Preparar el entorno

Requisitos: Python 3.12 instalado y uv. La versión se selecciona mediante `.python-version`; la preparación no descarga otro Python ni compila dependencias desde fuentes. Desde la carpeta del proyecto:

```bash
bash scripts/setup.sh
```

El comando sincroniza `.venv` con el lockfile, prepara `.env`, revisa Django y aplica las migraciones sobre la base configurada. Genera una clave aleatoria de Django sin sobrescribir una configuración existente. La base SQLite del prototipo y los archivos privados se guardan en `var/`.

## Iniciar y comprobar

```bash
bash scripts/dev.sh
```

Abre [http://127.0.0.1:8000/](http://127.0.0.1:8000/). El servidor usa un proceso, sin recarga automática ni peticiones paralelas. Se detiene con Ctrl+C y no sirve para producción.

```bash
bash scripts/check.sh
```

Cuando uses el perfil PostgreSQL privado, inicia su instancia antes de arrancar o comprobar la aplicación:

```bash
uv run --locked --no-sync python scripts/postgres_local.py start
```

La preparación, las copias y el control de esa instancia están en [fase 3](docs/fase-3/README.md). En un checkout nuevo, `scripts/setup.sh` prepara inicialmente el prototipo SQLite; el cambio a PostgreSQL es explícito.

`scripts/check.sh` verifica el entorno, las dependencias, Django, las migraciones pendientes y las pruebas. No instala paquetes, aplica migraciones ni arranca el servidor.

Los resultados de cierre están en [fase 2](docs/fase-2/README.md). Los detalles de configuración, PostgreSQL y alcance del endpoint de estado están en [desarrollo local](docs/DESARROLLO.md).

## Archivos privados

`.env`, `.venv`, bases de datos, logs y archivos de `var/` están excluidos de Git. No se deben subir tokens, contraseñas, respuestas privadas de proveedores o copias de bases de clientes. Las credenciales del fork anterior no se copian automáticamente.
