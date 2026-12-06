# SEO-Tiendanube

Aplicación de Codefy para conectar tiendas Tiendanube, revisar su SEO y generar reportes con evidencia.

La base utiliza Python y Django 5.2 LTS. El desarrollo se organiza en [el plan de implementación](docs/PLAN.md), con una interfaz en HTML, CSS y HTMX, PostgreSQL y un proceso separado para los trabajos.

El [alcance de la fase 1](docs/fase-1/README.md) documenta 28 capacidades, sus criterios de aceptación y las dependencias que se incorporarán por etapa.

## Estado actual

- Entorno Python exclusivo y dependencias fijadas en `uv.lock`.
- Preparación y comprobaciones reproducibles con `scripts/setup.sh` y `scripts/check.sh`.
- Django, Psycopg, HTTPX y Cryptography instalados para la base del proyecto.
- Página inicial, endpoint de estado y configuración local privada.
- PostgreSQL 16.15 privado en `127.0.0.1:5433`, con usuario y base de pruebas exclusivos.
- Migraciones y 311 pruebas aprobadas en la última suite completa sobre PostgreSQL, más una medición opcional ejecutada por separado; copia y restauración temporal comprobadas.
- Cuentas, organizaciones, proyectos, invitaciones y permisos aislados.
- Panel Codefy con filtros progresivos y comprobaciones en escritorio y móvil.
- Conexión cifrada con Tiendanube mediante Clustok y asignación de tiendas por organización.
- Consulta paginada de productos, categorías y campos SEO guardados; sin modificar el catálogo.
- Cola persistente, trabajador separado, cancelación e historial de lecturas acotadas del catálogo.
- Rastreador HTTPS con robots, sitemaps, estados HTTP, redirecciones y referencias internas, en subproceso con destinos filtrados.
- Diagnóstico SEO de las capturas, hallazgos con evidencia, filtros y reanálisis de datos guardados sin nuevas consultas.
- Inventario JSON-LD y microdata, entidades y relaciones, con comprobaciones locales separadas de validaciones externas de Google.
- El prototipo SQLite se conserva como perfil de desarrollo alternativo.

La [fase 4](docs/fase-4/README.md) incorpora cuentas, organizaciones y permisos por proyecto. El primer operador se prepara con `manage.py createsuperuser`; no hay contraseña predeterminada ni registro público. El panel, la conexión y el catálogo se documentan en las [fases 5](docs/fase-5/README.md), [6](docs/fase-6/README.md) y [7](docs/fase-7/README.md). La [fase 8](docs/fase-8/README.md) añade los trabajos persistentes. La [fase 9](docs/fase-9/README.md) añade el rastreador. La [fase 10](docs/fase-10/README.md) añade el diagnóstico SEO, una comparación acotada con catálogo y el reanálisis sin red. La [fase 11](docs/fase-11/README.md) añade el análisis local de datos estructurados. La [fase 12](docs/fase-12/README.md) incorpora conexión OAuth con Search Console, rendimiento e historial, comparación, CSV e inspección de URLs. Para conectar una cuenta real hay que configurar el cliente OAuth y autorizarla; las pruebas de desarrollo usaron Google simulado. La [fase 13](docs/fase-13/README.md) incorpora reportes privados Codefy en HTML autocontenido y PDF, historial y comparación de evidencia compatible.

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

## Ejecutar trabajos

Desde otra terminal, con PostgreSQL iniciado:

```bash
bash scripts/worker.sh
```

Procesa un trabajo a la vez. En cada proyecto, abrir **Trabajos y resultados guardados** para programarla, consultar el progreso o cancelarla. Si el trabajador no está activo, las solicitudes permanecen en cola. `bash scripts/worker.sh --once` procesa como máximo un trabajo y termina. Seleccionar **Lectura del catálogo** o **Rastreo del sitio**. Cada rastreo genera su diagnóstico SEO; desde un rastreo terminado también puede programarse un nuevo diagnóstico de sus capturas guardadas. Ver límites, recuperación y alcance en [fase 8](docs/fase-8/README.md) y [fase 9](docs/fase-9/README.md). El alcance del diagnóstico se documenta en [fase 10](docs/fase-10/README.md).

## Primera cuenta y tienda

Con la base iniciada y las migraciones aplicadas, crear el operador interactivamente:

```bash
uv run --locked --no-sync --env-file .env python manage.py createsuperuser
```

Configurar `CLUSTOK_API_KEY` y el `CLUSTOK_APP_SLUG` correspondiente en el archivo privado `.env`, sin subirlo a Git. La preparación genera `TIENDANUBE_ENCRYPTION_KEY` sin imprimirla; conservar esa clave junto con las copias privadas de configuración.

Desde el panel, crear la organización y el proyecto con el dominio de la tienda. El operador asigna la tienda en **Tiendas autorizadas** y su administrador verifica la conexión desde el proyecto. Después aparecen las consultas de productos y categorías. No se crean cuentas ni se conectan tiendas automáticamente. La lectura real de comprobación no importó credenciales a la base principal.

## Archivos privados

`.env`, `.venv`, bases de datos, logs y archivos de `var/` están excluidos de Git. No se deben subir tokens, contraseñas, respuestas privadas de proveedores o copias de bases de clientes. Las credenciales del fork anterior no se copian automáticamente.

## Conectar Search Console

Configurar el cliente OAuth de Google en el archivo privado `.env`, registrar la URI de retorno y habilitar Search Console API según la [guía de fase 12](docs/fase-12/README.md). La preparación genera una clave de cifrado independiente sin imprimirla. Desde el proyecto, abrir **Search Console y rendimiento**, conectar la cuenta y seleccionar una propiedad autorizada. Las importaciones e inspecciones usan el trabajador existente; la conexión es de solo lectura y no requiere conectar Tiendanube.

Se conservan fechas, alcance, estado y resultados de cada lectura. Las tablas de rendimiento pueden ser parciales por los límites de Google. La inspección consulta la versión conocida por su índice: no prueba una URL en vivo ni solicita su indexación.

## Preparar reportes

Desde el proyecto, abrir **Reportes HTML y PDF**, seleccionar una lectura terminada y programar la generación. El trabajador guarda el HTML y genera el PDF en un proceso acotado; no consulta de nuevo la tienda ni Google. El historial permite abrir y descargar ambos formatos. El HTML también funciona sin conexión.

WeasyPrint está fijado en el lockfile; comprobar los requisitos nativos del sistema al instalar en otro equipo. La [guía de fase 13](docs/fase-13/README.md) describe plantillas, mediciones, comparaciones, límites y tratamiento de un PDF fallido. Las diferencias entre muestras no se presentan automáticamente como soluciones verificadas.

## Funciones ampliadas sin gasto

La [fase 14](docs/fase-14/README.md) añade contexto, palabras con etiquetas y seguimiento de muestras GSC, oportunidades con criterio explícito, registros propios de backlinks/local/IA y un asistente local por reglas. También incorpora claves MCP de lectura por proyecto y selecciones de reportes compartibles solo con autorización, caducidad y revocación.

GA4 tiene una conexión OAuth independiente y lecturas orgánicas preparadas; necesita configurar Google y autorizar una cuenta real. IndexNow solo prepara el archivo, sin verificarlo en la tienda ni enviar URLs. Las consultas de proveedores de pago permanecen bloqueadas y no se presentan como implementadas.

Abrir **Proyecto → Funciones ampliadas sin gasto**. Para MCP, crear una conexión desde el panel y configurar `SEO_MCP_TOKEN` en el entorno privado del proceso que ejecuta `bash scripts/mcp.sh`. No se inicia ningún servidor MCP al abrir el panel.

## Rendimiento y recuperación local

La [fase 15](docs/fase-15/README.md) incorpora mediciones repetibles, consultas optimizadas y respaldos locales con prueba de datos y claves de cifrado. No incorpora despliegue.

```bash
bash scripts/benchmark.sh mi-medicion
uv run --locked --no-sync python scripts/local_recovery.py create
uv run --locked --no-sync python scripts/local_recovery.py verify --bundle var/backups/recovery-FECHA
```

Usar el nombre real de la copia. El paquete contiene la configuración privada y nunca debe publicarse. La comprobación restaura en una base temporal; conserva la base activa.

## Interfaz de trabajo

Navegación lateral por proyecto, paneles y tablas con la identidad de Codefy, inspirados en la organización visual de OpenSEO. Incluye tema oscuro y claro, menú adaptable a móvil y navegación sin JavaScript. Ver [diseño y comprobaciones](docs/INTERFAZ.md).

## Plantillas de Tiendanube mediante el CLI

Desde cada proyecto abre **Plantillas Tiendanube** para vincular una tienda
autorizada en esta computadora, consultar plantillas y descargar copias de su
código. Funciona independientemente de Clustok, utiliza la cola existente y no
publica ni sincroniza cambios. Ver [uso, permisos y verificación](docs/tiendanube-cli.md).

**Hallazgos y código** relaciona una auditoría guardada con los archivos de una
copia, muestra candidatos con línea y contexto y permite redactar propuestas,
comparar diferencias y registrar su revisión. Las coincidencias requieren
investigación; revisar una propuesta no modifica ni publica una tienda. Ver
[recorrido, límites y evidencia](docs/hallazgos-y-codigo.md).

## Auditar sitios sin Clustok

Crear un proyecto con el dominio público y abrir **Auditorías del sitio → Rastreo y diagnóstico público**. El catálogo privado conserva su conexión Tiendanube. **Rendimiento y calidad** admite PageSpeed (cuota de Google y clave opcional del servidor) e importación de JSON Lighthouse. Ver [alcance, uso y pruebas](docs/auditorias-publicas/README.md).
