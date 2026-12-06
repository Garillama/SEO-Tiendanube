# Fase 13 · Reportes Codefy en HTML y PDF

La aplicación permite preparar un reporte privado desde una lectura terminada, conservar su historial, comparar evidencia compatible y descargar el mismo documento en HTML autocontenido y PDF. La generación utiliza la cola existente: no rastrea la tienda, no consulta Google ni modifica catálogos o temas.

## Uso

1. Ejecutar `bash scripts/setup.sh` para sincronizar las dependencias fijadas y aplicar las migraciones.
2. Iniciar la web y el trabajador según el README.
3. Abrir el proyecto y **Reportes HTML y PDF**.
4. Elegir una lectura de origen y, opcionalmente, otra anterior para comparar. El selector ofrece las últimas 200 lecturas terminadas del proyecto.
5. Pulsar **Preparar HTML y PDF** y consultar el estado del trabajo.
6. Abrir el reporte o descargar sus archivos desde **Abrir reporte y descargas**.

Un colaborador o administrador puede generar reportes. Los lectores pueden consultar y descargar los ya guardados. Se mantienen el aislamiento por proyecto, CSRF, prevención de trabajos duplicados, límites de cola, cancelación y revisión de permisos durante la ejecución. Un proyecto archivado no inicia trabajos ni expone sus reportes mediante las rutas de proyectos activos.

## Presentación y contenido

La plantilla versionada `codefy-report-1.0` conserva logo original de Codefy, portada negra, contenido claro, Geist e Instrument Serif. Reutiliza los activos y licencias que ya conserva este repositorio. No depende en ejecución de Canva, del CRM, de otras carpetas de proyectos ni de fuentes remotas.

El HTML incluye CSS, logo y fuentes como recursos de datos, sin scripts. Los desplegables funcionan con HTML nativo y las tablas admiten desplazamiento horizontal contenido en móvil. Puede abrirse sin servidor, sin conexión y sin JavaScript. El diseño impreso despliega la evidencia para que el PDF conserve el contenido que en pantalla aparece plegado.

Las secciones se adaptan a la evidencia:

- **Rastreo o diagnóstico:** muestra analizada, observaciones por prioridad, hallazgos, grado de comprobación, recomendaciones, extractos de evidencia y señales de cada página.
- **Search Console:** resumen consultado por separado, fecha/período, alcance y muestras de las tablas recibidas. No se suman consultas para inventar los totales de la propiedad.
- **Inspección de URL:** subconjunto guardado del estado conocido por el índice de Google, separado de una prueba en vivo o solicitud de indexación.
- **Catálogo:** recuentos de elementos recibidos y límites de esa lectura; no exporta fichas privadas completas como si fueran una auditoría del HTML.

La portada identifica el dominio histórico de la fuente, fecha, tipo de lectura y estado. Las fechas de lectura se presentan en hora de Ciudad de México; los períodos de Search Console conservan su significado en horario del Pacífico de Google. El resumen precede al detalle. La versión para cliente omite procesos internos, referencias a agentes y secciones de pendientes; conserva límites materiales para no aparentar resultados inexistentes.

Se exportan hasta 120 hallazgos, ordenados por prioridad, 20 fichas de recursos y 30 filas por tabla de rendimiento. Los recuentos conservan sus denominadores reales y el documento indica el recorte; el diagnóstico o importación original mantiene el resto. La evidencia textual se muestra como extracto de hasta 1,200 caracteres. No se copian cuerpos HTML, tokens, secretos, respuestas OAuth ni resúmenes internos indiscriminadamente.

## Hallazgos frente a correcciones

Un hallazgo observado en una captura y una recomendación que necesita revisión adicional mantienen etiquetas distintas. Los reportes no convierten ninguna de las dos en una solución implementada.

**Esta aplicación de lectura no tiene un registro de intervenciones verificadas sobre las tiendas.** Por eso el reporte no inventa una lista de “soluciones verificadas”. Una regla que deja de aparecer se presenta como **no volvió a observarse**, con su evidencia y límites. Confirmar una intervención requiere evidencia específica del cambio y su comprobación; la comparación automática no sustituye esa revisión.

Tampoco se generan puntuaciones de Google, promesas de posiciones, estimaciones de ventas recuperadas, pruebas de accesibilidad o métricas de rendimiento que no existan en las fuentes.

## Comparación entre ejecuciones

Una comparación conserva las dos identidades de origen, fechas y huellas. Si no es homogénea, el reporte explica por qué no se calculó una mejora.

Para rastreo/diagnóstico se exige mismo dominio, orden de ejecución, diagnóstico de ambas muestras terminado, conjunto idéntico de URLs, mismas reglas y copia de vocabulario Schema.org, mismo alcance HTML/HTTP y extracción sin límites parciales. Cada URL debe tener una captura posterior independiente: reanalizar el mismo HTML no demuestra un cambio del sitio.

Los hallazgos se comparan por URL y código en tres grupos: nuevos, presentes en ambas muestras y no observados de nuevo. Se conserva el recuento total y hasta 120 entradas de detalle por grupo. No se atribuye una causa a la diferencia ni se llama “corregido” a un resultado ausente.

Para rendimiento de Google se requieren dos importaciones completadas, misma propiedad/tipo de búsqueda/estado de datos, resúmenes disponibles y períodos de igual duración, con el anterior completamente antes del posterior. El CTR se compara en puntos porcentuales y la posición en posiciones. No se sustituyen resúmenes ausentes por ceros ni se calcula una media de las filas para inventarlos.

## Selección del exportador

Se incorporó **WeasyPrint 70.0**, fijado en `uv.lock`, con diez paquetes nuevos y sin instalar un navegador adicional. Pango y las bibliotecas de fuentes necesarias ya estaban disponibles en este equipo; no se modificaron paquetes del sistema.

La decisión se comprobó con el documento de la aplicación, no solo con una conversión de texto:

| Comprobación | Resultado observado |
| --- | --- |
| PDF de prueba representativo | 5 páginas A4, aproximadamente 46 KB |
| Tiempo del renderizado y escritura en el proceso PDF | 0.602 segundos |
| Pico RSS de ese proceso | 78,928 KiB, aproximadamente 77.1 MiB |
| Contenido | Texto seleccionable y acentos conservados; evidencia desplegada en PDF |
| Marca | Logo original y fuentes Geist/Instrument Serif incrustadas |
| Enlaces | Conservados los destinos HTTPS de páginas y referencias de Google |
| Documento | PDF 1.7 etiquetado, sin JavaScript ni formularios |

Son mediciones de una ejecución local con datos sintéticos, no un promedio, garantía de servicio ni consumo total de la web y trabajador. Se revisaron imágenes rasterizadas de portada y detalle, extracción con `pdftotext`, fuentes con `pdffonts`, estructura con `pdfinfo` y enlaces con `pdftohtml`. El etiquetado no certifica PDF/UA ni accesibilidad AA.

El HTML y PDF comparten el contenido congelado, pero adaptan el diseño a pantalla y A4. No se promete igualdad de píxeles entre ambos motores. Un cambio de versión del exportador exige revisar otra vez contenido, fuentes, enlaces y composición.

## Requisitos y límites del PDF

La ejecución acotada utiliza Linux/Unix y `resource` de Python. Requiere las bibliotecas nativas documentadas por WeasyPrint, además de los paquetes Python fijados. En Debian/Ubuntu, comprobar la disponibilidad de `libpango-1.0-0`, `libpangoft2-1.0-0` y `libharfbuzz-subset0` según la distribución. La preparación no instala paquetes del sistema automáticamente. Si faltan, el HTML se puede generar y el PDF informa de su fallo; no se simula un archivo válido.

- Un único trabajador de la cola; un proceso PDF independiente por trabajo.
- Máximo 1.5 MiB de HTML guardado y 2 MiB de entrada serializada al proceso.
- Máximo 100 páginas y 8 MiB de PDF.
- Hasta 60 segundos de pared en el supervisor y 40 segundos de CPU del proceso.
- Límite de espacio de direcciones de 1 GiB; **no** se presenta como un límite de memoria RSS de 1 GiB.
- Core dumps deshabilitados y tamaño de archivo limitado. La cancelación, fallo de permisos o sesión del trabajador terminan el proceso y descartan un PDF que todavía no esté autorizado para persistir.

Si falla o se cancela la segunda etapa, el HTML ya guardado conserva su estado independiente y no aparece un enlace a un PDF inexistente. Para repetir se solicita un nuevo trabajo; no hay un bucle de reintentos automáticos.

## Seguridad, integridad e historial

La plantilla solo recibe una proyección explícita de los modelos. El texto de la tienda y sus evidencias se escapan; no se inserta el HTML capturado ni se permiten plantillas/CSS proporcionados por usuarios. Los enlaces clicables de fuentes aceptan HTTP/HTTPS sin credenciales; otras identidades se muestran como texto.

El proceso PDF recibe únicamente el documento y la lista exacta de tres recursos empaquetados. Su entorno no hereda credenciales de PostgreSQL, Clustok, Google ni Django. El fetcher rechaza HTTP, HTTPS, `file:` y cualquier recurso `data:` que no sea uno de los empaquetados; la generación no depende de red. No es un sandbox general de sistema operativo: el proceso usa bibliotecas y fuentes locales necesarias para funcionar, con las entradas controladas y los límites descritos.

Se conservan snapshot JSON, versión de plantilla, fecha de generación, HTML, PDF y SHA-256 por contenido/formato. Cada descarga vuelve a comprobar autorización e integridad del artefacto. Las vistas y descargas son privadas y envían `no-store`, `nosniff`, política de recursos restrictiva y `no-referrer`; el HTML conserva una política equivalente al abrirse como archivo.

El historial carga sin los blobs grandes. Al descargar un formato no se carga innecesariamente el otro. No se crean enlaces públicos ni se publica un documento automáticamente; los enlaces compartidos siguen correspondiendo a la fase 14. Un archivo ya descargado permanece bajo control de quien lo recibió; retirar acceso al proyecto impide descargas nuevas.

## Verificación

La suite del proyecto pasa **204 pruebas en PostgreSQL**, con **20 casos de reportes**: proyección y procedencia, muestras parciales, comparación homogénea e incompatible, rendimiento, catálogo e inspección, escape HTML, permisos y aislamiento, CSRF, integridad, cola, PDF real, fallo con HTML conservado, cancelación y retirada de permisos, entorno sin credenciales, recursos externos bloqueados, presupuesto de entrada y timeout.

La prueba de navegador usó una base temporal con datos sintéticos y web/trabajador separados. Comprobó generación, descargas, comparación, evidencia, procedencia, marca, 320/390 px sin desbordamiento exterior, HTML sin conexión y desplegables sin JavaScript. El PDF fue real. Se eliminaron base y usuario de prueba al terminar. No se conectaron proveedores ni se crearon reportes o cuentas en la base principal.

Reproducción: `bash scripts/check.sh` y, para el módulo, `uv run --locked --no-sync --env-file .env python manage.py test tests.test_reporting --keepdb --noinput`. El perfil SQLite ejecuta lógica y límites del proceso, omitiendo los tres casos del trabajador PostgreSQL.

## Fuentes y reversión

Consultadas el 6 de diciembre de 2026:

- [WeasyPrint 70.0: API y estabilidad de renderizado](https://doc.courtbouillon.org/weasyprint/v70.0/api_reference.html).
- [Instalación y primeros pasos](https://doc.courtbouillon.org/weasyprint/v70.0/first_steps.html).
- [Límites de recursos en Python 3.12](https://docs.python.org/3.12/library/resource.html).
- Context7 `/kozea/weasyprint`, documentación de la versión 70, contrastada con 70.0 instalada.

La referencia visual Codefy conserva sus activos locales y se adapta al contenido real; no copia resultados de otro cliente.

Para revertir: detener web y trabajador, respaldar base y configuración, revertir el commit y restaurar las dependencias desde su lockfile compatible. Revertir la migración de Report elimina sus documentos: preservar un respaldo si se necesita el historial. No retirar reportes de usuarios como parte de una comprobación rutinaria.
