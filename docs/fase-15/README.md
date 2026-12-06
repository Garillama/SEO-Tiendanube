# Fase 15 · Rendimiento y recuperación local

Esta entrega completa el alcance local de la última fase. No incorpora configuración, dependencias ni archivos de despliegue. La aplicación sigue funcionando en el equipo de desarrollo.

## Cambios comprobados

- El diagnóstico calcula el total y las tres prioridades en una consulta agregada. La lista conserva sus filtros, paginación y evidencia; sus totales siguen describiendo toda la muestra.
- La lista de hallazgos deja de descargar repetidamente los datos JSON completos del diagnóstico asociado. El detalle de cada página conserva esos datos, y las listas siguen excluyendo el cuerpo HTML capturado.
- La ficha del proyecto consulta una sola vez el permiso de administración y carga la asignación de su conexión en la misma consulta. Se mantienen los permisos de organización y proyecto.
- Se incorpora una medición opcional y repetible, con PostgreSQL de pruebas, HTTP local concurrente y generación real de PDF.
- Se incorporan respaldos locales que incluyen base y configuración privada, junto con una restauración de comprobación que nunca reemplaza la base activa.

No se añadieron paquetes ni servicios permanentes. Los rastreos y las lecturas externas continúan con sus límites existentes; un trabajador procesa un trabajo a la vez.

## Medición reproducible

```bash
bash scripts/benchmark.sh mi-medicion
```

La etiqueta admite letras, números, guiones y guiones bajos. El resultado se escribe con permisos privados en `.logs/capacity-mi-medicion.json`; una etiqueta existente no se sobrescribe. Se utiliza la base de pruebas configurada, que debe ser distinta de la aplicación. No ejecutar simultáneamente otra suite sobre esa misma base.

El escenario crea 60 proyectos, 80 trabajos terminados, 20 capturas con datos JSON y 500 hallazgos sintéticos. Mide ocho respuestas después del calentamiento por ruta, consultas SQL, tamaño de respuesta y memoria máxima del proceso. Después realiza 40 peticiones HTTP reales con cuatro clientes concurrentes contra el servidor local de pruebas. Finalmente genera un reporte HTML y un PDF de 65 páginas en el proceso acotado existente.

El presupuesto comprobado para este PDF es 512 MiB de RSS máximo y 8 MiB de salida. Las consultas de las cuatro rutas tienen presupuestos de regresión; los tiempos no tienen un umbral automático porque dependen de la carga del equipo. El límite de memoria virtual del exportador sigue siendo independiente de la memoria RSS observada.

La comparación inicial pasó de 12 a 9 consultas SQL para el diagnóstico y de 9 a 8 para el proyecto sin conexión. El proyecto conectado también queda dentro de ocho consultas, sin una consulta adicional para leer la asignación. Los resultados concretos antes/después están en [measurements.json](measurements.json). Los tiempos corresponden a muestras locales pequeñas; no predicen capacidad de producción ni acreditan Core Web Vitals, carga de proveedores o rendimiento del navegador. La memoria del proceso de pruebas incluye sus datos y servidor HTTP; la del PDF se mide en el hijo separado. No deben sumarse como un presupuesto total del equipo.

## Respaldo completo local

```bash
uv run --locked --no-sync python scripts/local_recovery.py create
```

El comando comprueba que `.env` corresponde a la instancia privada identificada del proyecto. Crea una carpeta nueva `var/backups/recovery-FECHA/` con permisos 700 y archivos 600:

- `database.dump`: archivo custom de PostgreSQL.
- `environment.private`: copia exacta de `.env`, incluidas claves de cifrado y credenciales.
- `manifest.json`: huellas de archivos, filas de cada tabla, estructura comprobada, fecha, duración y huella del lockfile.

La captura de filas y el dump comparten un snapshot exportado de PostgreSQL. Las escrituras concurrentes posteriores no deben cambiar lo que el respaldo representa. El inventario lee filas mediante cursor de servidor y las ordena en PostgreSQL; la memoria del cliente depende principalmente de la fila más grande, mientras que el servidor puede necesitar espacio temporal para ordenar. Los subprocesos de copia y restauración tienen un límite de 120 segundos.

La carpeta contiene información sensible y se conserva fuera de Git. Los permisos del archivo restringen el acceso local, pero no cifran el respaldo en disco. No compartir ni publicar el paquete. No se enviaron copias fuera del equipo, no se programaron copias automáticas y no se elimina historial automáticamente. Este mecanismo no permite recuperar una copia perdida junto con el disco que la contiene.

## Comprobar una copia guardada

Sustituir el nombre por el que devolvió el comando anterior:

```bash
uv run --locked --no-sync python scripts/local_recovery.py verify --bundle var/backups/recovery-FECHA
```

Solo admite carpetas dentro de `var/backups` y rechaza enlaces simbólicos o archivos cuya huella haya cambiado. Los archivos deben proceder de este proyecto y de un origen local de confianza: las huellas detectan cambios, no autentican un respaldo aportado por terceros.

La verificación crea una base nueva de nombre aleatorio, revoca el acceso público y restaura en una transacción con detención ante errores. Compara todas las filas y sus recuentos, columnas, restricciones y forma de los índices. No exige igualdad textual de los predicados de índices parciales: PostgreSQL puede reescribir casts equivalentes al restaurarlos. El dump conserva sus definiciones; la comprobación no es una demostración formal de equivalencia SQL ni de secuencias bajo todas las cargas concurrentes.

También valida las tres claves de cifrado y prueba que pueden abrir las conexiones de Tiendanube, Search Console y GA4 que contenga la copia. No muestra credenciales ni llama a esos proveedores. Al finalizar elimina exclusivamente la base aleatoria recién creada, incluso si falla una comprobación. Guarda un resultado privado nuevo `verification-*.json` cuando termina correctamente.

La copia real comprobada contiene **40 tablas y 224 filas**, con restauración de aproximadamente un segundo en esta máquina. No contenía conexiones externas guardadas. La prueba adicional con datos sintéticos comprobó las tres conexiones cifradas, usuarios, texto localizado, JSON y binarios HTML/PDF. Una escritura durante el dump y otra posterior no alteraron la copia. Cambiar una clave de cifrado hizo fallar la verificación; la base temporal se eliminó y los datos activos siguieron intactos.

La restauración temporal es un ensayo local de recuperación, no un reemplazo automático de datos activos. Para una recuperación manual conservar juntos la configuración privada, el paquete íntegro y un checkout compatible con el lockfile registrado. El respaldo de la base incluye los reportes HTML/PDF porque se guardan en la base; no incluye el código, `.venv`, la instalación de PostgreSQL ni archivos privados ajenos a `.env`. La herramienta depende de que siga disponible el clúster local identificado y su estado administrativo privado; no reconstruye por sí sola un equipo perdido.

## Estabilidad y pruebas

```bash
bash scripts/check.sh
```

La suite descubre **246 pruebas**: **245 aprobadas** y la medición opcional omitida en la ejecución habitual. Esa medición se ejecutó y aprobó por separado. Los siete casos nuevos de operaciones verifican límites de consultas, filtros y totales, protección de copias, recuperación cifrada y dos escenarios con procesos reales del trabajador.

Un reinicio del trabajador marca el trabajo interrumpido como fallido, conserva sus resultados parciales y no lo ejecuta de nuevo automáticamente. Un segundo trabajador no puede recuperar ni modificar el trabajo mientras otro conserve el bloqueo de PostgreSQL. Repetir el reinicio no duplica resultados ni cambia la fecha del trabajo ya finalizado. Estos escenarios se ejecutaron en la base de pruebas; no se interrumpió una auditoría de una tienda real.

La web y el trabajador locales se detuvieron durante la suite completa sin trabajos activos y se vuelven a iniciar al cerrar la entrega. Las comprobaciones no sustituyen una medición prolongada con el volumen y proveedores reales de cada organización.

## Fuentes

Consulta del 6 de diciembre de 2026: Context7 `/django/django` sirvió documentación 5.2.18 para la rama 5.2; la instalación comprobada usa Django 5.2.20. Los patrones de agregación, campos diferidos y servidor de pruebas se verificaron en la suite instalada. PostgreSQL corresponde a la versión 16 del clúster local.

- [Django: agregación condicional](https://docs.djangoproject.com/en/5.2/topics/db/aggregation/).
- [Django: herramientas de pruebas](https://docs.djangoproject.com/en/5.2/topics/testing/tools/).
- [PostgreSQL 16: pg_dump y snapshots](https://www.postgresql.org/docs/16/app-pgdump.html).
- [PostgreSQL 16: sincronización de snapshots](https://www.postgresql.org/docs/16/functions-admin.html#FUNCTIONS-SNAPSHOT-SYNCHRONIZATION).
- [PostgreSQL 16: pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html).

Para revertir esta entrega basta revertir su commit y reiniciar web/trabajador. No contiene migraciones ni cambios del catálogo. Conservar las copias privadas; revertir el código no requiere eliminar respaldos o configuración.
