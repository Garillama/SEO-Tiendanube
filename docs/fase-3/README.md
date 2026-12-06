# Fase 3 · PostgreSQL exclusivo del proyecto

La aplicación local utiliza PostgreSQL 16.15 en una instancia privada del proyecto. La configuración anterior de SQLite y su archivo de datos se conservaron. La instancia del sistema en el puerto 5432 no fue administrada por los comandos de esta fase.

## Configuración comprobada

| Elemento | Configuración |
| --- | --- |
| Instancia de desarrollo | Archivos privados en `var/postgres/data`, fuera de Git |
| Acceso TCP | Solo `127.0.0.1:5433` |
| Base de aplicación | `seo_tiendanube` |
| Usuario de aplicación | `seo_tiendanube_app`, propietario de sus bases de desarrollo |
| Privilegios globales | Sin SUPERUSER, CREATEDB, CREATEROLE, REPLICATION o BYPASSRLS |
| Base de pruebas | `test_seo_tiendanube`, creada por el administrador de la instancia privada |
| Autenticación | SCRAM-SHA-256 para conexiones TCP y socket local |
| Datos | UTF8 y checksums habilitados |
| Límites de desarrollo | 15 conexiones, 32 MiB de shared buffers, 2 MiB de work_mem por operación y 16 MiB de maintenance_work_mem |

Estos límites son una configuración inicial de desarrollo, no un presupuesto total de RAM ni una certificación de rendimiento. La instancia tiene su propio administrador generado durante `initdb`; esa credencial no se utiliza en Django ni concede acceso a la instancia compartida del sistema.

## Preparar y utilizar

En un checkout nuevo prepara primero Python y la configuración:

```bash
bash scripts/setup.sh
uv run --locked --no-sync python scripts/postgres_local.py init
uv run --locked --no-sync --env-file .env python manage.py migrate --noinput
bash scripts/check.sh
```

`init` usa los binarios PostgreSQL ya instalados, seleccionados a través de `pg_config`. Si hace falta indicar una instalación, se puede configurar `POSTGRES_BIN_DIR` en el entorno del comando. Se comprobó esta ruta con PostgreSQL 16.15 en Linux; el script no instala servicios ni solicita privilegios administrativos del sistema.

El puerto predeterminado es 5433. Para una instancia nueva se puede indicar otro puerto con `init --port NUMERO`; una instancia ya creada no se reconfigura silenciosamente. Si el puerto está ocupado, el arranque falla y no detiene el proceso que lo ocupa.

Para el trabajo cotidiano:

```bash
uv run --locked --no-sync python scripts/postgres_local.py start
bash scripts/dev.sh
```

Para revisar o detener únicamente esta instancia:

```bash
uv run --locked --no-sync python scripts/postgres_local.py status
uv run --locked --no-sync python scripts/postgres_local.py stop
```

La instancia no se registra para iniciar automáticamente al arrancar el sistema. Después de reiniciar el equipo ejecuta `start` antes de los comandos que necesiten la base. El comando `stop` no toca el PostgreSQL del sistema.

## Credenciales y configuración

`init` genera contraseñas diferentes para el administrador de la instancia y la aplicación. El estado local se guarda en `var/postgres/local.json` con permisos privados. El archivo no se versiona ni debe enviarse en reportes.

La conexión de Django se guarda en `.env`, conservando su clave de Django y los ajustes ajenos a la base. Antes de la primera actualización se conserva `var/postgres/env.before-postgres`, también privado. Repetir `init` conserva las credenciales; no cambia automáticamente la contraseña de un rol existente. Una configuración `.env` que apunte a otra conexión PostgreSQL no se reemplaza.

El archivo original `var/db.sqlite3` permanece disponible. No había usuarios nativos de Django en esa base al cambiar el perfil. No se ha realizado una migración general de datos de negocio entre motores; la aplicación todavía no contiene esos modelos. Para volver al prototipo SQLite se selecciona `DB_ENGINE=sqlite` de forma explícita, conservando los demás ajustes relevantes.

## Pruebas

La configuración impide usar el mismo nombre para la base de aplicación y la de pruebas. `scripts/check.sh` utiliza `--keepdb`: el rol de aplicación no necesita permiso para crear bases y la base de pruebas ya está preparada por `init`. No se debe ejecutar una suite de pruebas contra la base de aplicación.

Se comprobaron:

- Las 18 migraciones nativas de Django en PostgreSQL y la reutilización de la base de pruebas.
- 13 pruebas aprobadas: configuración, preparación, límites HTTP, rol y conexión de pruebas, texto localizado a través del adaptador y conservación del entorno local.
- El perfil SQLite: 13 casos descubiertos, 11 aprobados y los dos exclusivos de PostgreSQL omitidos.
- Repetir `init` conserva la configuración y no rota credenciales.
- Una contraseña incorrecta se rechaza; el rol de aplicación no puede crear otra base.
- La instancia escucha solo en loopback, usa contraseñas SCRAM y tiene checksums habilitados.
- Detener y arrancar la instancia conserva las 18 migraciones; la base temporal de restauración no queda creada.

Las pruebas del perfil PostgreSQL se ejecutaron sobre el servidor real de desarrollo. No son mocks de SQL ni equivalen a una prueba de producción.

## Copias y restauración de comprobación

```bash
uv run --locked --no-sync python scripts/postgres_local.py backup
uv run --locked --no-sync python scripts/postgres_local.py verify-backup
```

`backup` guarda un archivo privado en formato custom de `pg_dump` dentro de `var/backups/`. Usa el rol de aplicación, no imprime su contraseña y no la incluye en argumentos de línea de comandos. La contraseña se transmite al subproceso mediante su entorno privado.

`verify-backup` crea una copia nueva, la restaura en una base de nombre aleatorio del mismo clúster y compara la lista de tablas, el historial de migraciones y los permisos nativos de Django. La restauración se ejecuta en una transacción. La base temporal se elimina al finalizar; el comando no restaura ni reemplaza la base de aplicación.

La comprobación de esta fase coincidió en 10 tablas, 18 migraciones y los registros de permisos. Su alcance es la base inicial sin datos de negocio. No certifica que una futura base activa, con escrituras concurrentes, archivos externos o extensiones, tenga una recuperación completa. Las copias actuales permanecen en el mismo equipo: la retención y recuperación fuera de la máquina corresponden a la preparación de producción.

## Documentación consultada

Se contrastaron los comandos con los binarios instalados y con documentación oficial de [initdb](https://www.postgresql.org/docs/16/app-initdb.html), [pg_ctl](https://www.postgresql.org/docs/16/app-pg-ctl.html), [creación de un clúster](https://www.postgresql.org/docs/16/creating-cluster.html), [Psycopg SQL](https://www.psycopg.org/psycopg3/docs/api/sql.html) y [pruebas de Django](https://docs.djangoproject.com/en/5.2/topics/testing/overview/).

Context7 proporcionó documentación PostgreSQL 16, Django 5.2 y Psycopg 3.3.8, el parche indexado más cercano a Psycopg 3.3.9 instalado. La ejecución real descrita arriba comprobó los métodos utilizados en este entorno.
