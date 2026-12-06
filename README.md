# SEO-Tiendanube

Aplicación de Codefy para conectar tiendas Tiendanube, revisar su SEO y generar reportes con evidencia.

La base utiliza Python y Django 5.2 LTS. El desarrollo se organiza en [el plan de implementación](docs/PLAN.md), con una interfaz prevista en HTML, CSS y HTMX, PostgreSQL y un proceso separado para las auditorías.

El [alcance de la fase 1](docs/fase-1/README.md) documenta 28 capacidades, sus criterios de aceptación y las dependencias que se incorporarán por etapa.

## Estado actual

- Entorno Python exclusivo y dependencias fijadas en `uv.lock`.
- Django, Psycopg, HTTPX y Cryptography instalados para la base del proyecto.
- Página inicial, endpoint de estado y configuración local privada.
- Migraciones nativas de Django aplicadas sobre SQLite local.
- Configuración de PostgreSQL preparada; requiere una base y un usuario exclusivos antes de validarse.

La primera página es informativa. Todavía no hay conexión con tiendas, usuarios de negocio, rastreador ni auditorías. Estas capacidades se añadirán siguiendo el plan.

## Preparar el entorno

Requisitos: Python 3.12 y uv. Desde la carpeta del proyecto:

```bash
uv sync --locked --python python3 --no-python-downloads --no-build
python3 scripts/setup_local.py
uv run --locked --no-sync --env-file .env python manage.py migrate
uv run --locked --no-sync --env-file .env python manage.py check
```

El script genera una clave aleatoria de Django y un archivo `.env` privado sin sobrescribir una configuración existente. La base local y los archivos privados se guardan en `var/`.

## Iniciar y comprobar

```bash
bash scripts/dev.sh
```

Abre [http://127.0.0.1:8000/](http://127.0.0.1:8000/). El servidor usa un proceso, sin recarga automática ni peticiones paralelas. Se detiene con Ctrl+C y no sirve para producción.

```bash
uv run --locked --no-sync python -m unittest discover -s tests -v
uv run --locked --no-sync --env-file .env python manage.py check
```

Los detalles de configuración, PostgreSQL y alcance del endpoint de estado están en [desarrollo local](docs/DESARROLLO.md).

## Archivos privados

`.env`, `.venv`, bases de datos, logs y archivos de `var/` están excluidos de Git. No se deben subir tokens, contraseñas, respuestas privadas de proveedores o copias de bases de clientes. Las credenciales del fork anterior no se copian automáticamente.
