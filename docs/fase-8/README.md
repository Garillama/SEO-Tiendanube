# Fase 8 · Trabajos persistentes y ejecución independiente

El panel permite programar una lectura del catálogo, consultar su avance, cancelarla y recuperar sus resultados guardados. La solicitud web únicamente crea el trabajo en PostgreSQL: las consultas a Tiendanube se ejecutan en otro proceso. Cerrar la pestaña no elimina la cola.

## Uso local

Iniciar PostgreSQL y la web como indica el README. En otra terminal, desde la carpeta del proyecto:

```bash
bash scripts/worker.sh
```

Para procesar como máximo un trabajo y terminar, también cuando la cola esté vacía:

```bash
bash scripts/worker.sh --once
```

En el proyecto, abrir **Trabajos y resultados guardados** y elegir el presupuesto de páginas. Se requiere una conexión configurada y verificada; ver las fases 6 y 7. El trabajador no se inicia automáticamente con la web ni queda instalado como un servicio del sistema. Si está apagado, los trabajos permanecen en cola.

## Primer tipo de trabajo

Lectura acotada de productos y categorías mediante el cliente existente. Alterna ambos recursos, solicita 30 elementos por página y guarda identificador, nombre, slug, visibilidad y campos SEO seleccionados, con idioma, fecha y número de página de procedencia. No copia el token ni el HTML de las descripciones a los resultados.

No escribe en la tienda. Tampoco rastrea el storefront ni diagnostica etiquetas, indexación o datos estructurados: esos motores corresponden a las fases 9, 10 y 11. Los metadatos de la API pueden diferir de los publicados en HTML.

## Cola, límites y estados

- Orden de admisión por fecha e identificador; un único trabajador para la misma base PostgreSQL, incluso desde procesos diferentes.
- Un trabajo activo por proyecto, protegido también mediante una restricción de base de datos. Una solicitud duplicada devuelve el trabajo existente y conserva su presupuesto.
- Hasta 100 trabajos activos globales y 20 por organización. La admisión se serializa con una fila de control.
- Presupuesto de 2 a 20 páginas por trabajo, predeterminado 4; hasta 600 elementos guardados. Una respuesta con más de 30 elementos se rechaza.
- Límite de tiempo de 5 minutos comprobado entre consultas y antes de guardar cada respuesta. Es cooperativo: no es un corte exacto de un proceso ni interrumpe una petición HTTP en curso. Se conservan además los límites de tamaño y los tiempos de espera del cliente de la fase 6.
- Progreso por páginas y elementos guardados. El presupuesto no se presenta como porcentaje de cobertura del catálogo.
- Estados separados: en cola, en ejecución, completado, limitado, fallido y cancelado. Agotar páginas sin recorrer todos los enlaces se presenta como lectura parcial.

La cola usa tablas Django y un bloqueo de sesión de PostgreSQL (`pg_try_advisory_lock`), sin Redis, Celery ni dependencias nuevas. El trabajador requiere conexión directa con afinidad de sesión; no es compatible con un pooler en modo de transacciones. SQLite conserva su uso de prototipo del panel, pero no ejecuta la cola.

## Cancelación, fallos y recuperación

Cancelar un trabajo pendiente lo detiene inmediatamente. Si está en ejecución, se comprueba la solicitud antes de la siguiente consulta y nuevamente antes de guardar la respuesta actual; una respuesta que llega después de esa comprobación de cancelación se descarta. Las páginas ya confirmadas se conservan.

Ctrl+C y SIGTERM solicitan una salida controlada. Si se pierde la conexión a PostgreSQL, el trabajador termina sin reconectar ni repetir consultas. Al obtener el bloqueo exclusivo, el siguiente trabajador marca las ejecuciones interrumpidas como fallidas, o canceladas si tenían esa solicitud, conservando sus resultados. No las reencola automáticamente. Un nuevo intento se programa explícitamente desde el panel.

Los errores 401, 403 y 429 finalizan el trabajo sin reintentos de esa consulta. Se muestran mensajes controlados; no se guardan cuerpos de excepciones, cabeceras privadas o respuestas completas del proveedor.

## Permisos y presentación

Los administradores y colaboradores de un proyecto pueden programar y cancelar trabajos; los lectores solo consultan historial y resultados. Se vuelve a comprobar el usuario activo, su permiso, el dominio y la conexión antes de cada consulta y después de recibirla. Archivar el proyecto, revocar el acceso, desconectar o verificar otra conexión detiene el trabajo en la siguiente comprobación.

El historial está paginado y los resultados se consultan por proyecto. El estado se actualiza cada 3 segundos mediante HTMX y deja de consultar al terminar. Con JavaScript desactivado, los formularios y los resultados siguen disponibles mediante navegación normal. Los datos externos se escapan al generar HTML y las respuestas autenticadas no se guardan en cachés compartidas.

## Verificación

La entrega suma 78 pruebas aprobadas sobre PostgreSQL. Los nuevos casos incluyen admisión simultánea desde dos sesiones, bloqueo exclusivo entre sesiones, duplicados, presupuestos, aislamiento, CSRF, permisos revocados durante una consulta, cancelación, cambios de conexión o dominio, proyecto eliminado, límite de tiempo, parada controlada, fallos del proveedor, recuperación de estado interrumpido y filtrado de evidencias.

La prueba de navegador utilizó web y trabajador en procesos separados, proveedor simulado y una base temporal eliminada al terminar. Comprobó programación, duplicados, cancelación pendiente, actualización automática, parada del sondeo al finalizar, resultados persistidos, escape de contenido, móvil a 320 y 390 píxeles y consulta sin JavaScript. No tuvo errores JavaScript ni desbordamiento exterior. No certifica accesibilidad completa.

No se lanzaron trabajos contra tiendas reales para esta fase; el cliente del proveedor conserva las lecturas acotadas verificadas en las fases 6 y 7. La base principal no recibió cuentas ni trabajos de demostración.

## Fuentes técnicas

Documentación consultada mediante Context7 el 6 de diciembre de 2026, contrastada con Django 5.2.20 y PostgreSQL 16.15 instalados:

- [Transacciones Django 5.2](https://docs.djangoproject.com/en/5.2/topics/db/transactions/), [bloqueo de filas](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update) y [restricciones condicionales](https://docs.djangoproject.com/en/5.2/ref/models/constraints/#uniqueconstraint). Context7 sirvió documentación de la rama 5.2.18, compatible con las APIs utilizadas y comprobadas localmente.
- [Bloqueos de PostgreSQL 16](https://www.postgresql.org/docs/16/explicit-locking.html#ADVISORY-LOCKS) y [funciones de bloqueo](https://www.postgresql.org/docs/16/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS).
- [Sondeo HTMX](https://htmx.org/attributes/hx-trigger/) e [historial](https://htmx.org/docs/#history). Context7 sirvió 2.0.8 como versión indexada más cercana a la copia 2.0.11; su comportamiento se comprobó con la copia local en el navegador.

Para revertir esta entrega, detener el trabajador, conservar una copia de la base y revertir el commit. Revertir las migraciones de `audits` elimina el historial y sus resultados; no hacerlo si se necesita conservarlos. La implementación no cambia el catálogo de Tiendanube.
