# Fase 10 · Diagnóstico SEO sobre evidencia capturada

Los rastreos nuevos generan un diagnóstico de las capturas recibidas. El panel muestra hallazgos por URL, prioridad, área y nivel de comprobación, con recomendación, regla, fecha, versión del motor y huella de la entrada. No aplica correcciones a la tienda ni genera una puntuación SEO.

## Cómo utilizarlo

1. Actualizar el entorno y las migraciones con `bash scripts/setup.sh`.
2. Iniciar PostgreSQL, la web y el trabajador como indica el README.
3. Ejecutar un **Rastreo del sitio**. Desde su ficha, abrir **Ver diagnóstico SEO**.
4. Filtrar por prioridad, área o nivel de comprobación y desplegar la evidencia de cada hallazgo.
5. Para un rastreo ya terminado, elegir **Diagnosticar capturas guardadas**. Se crea otro trabajo en la cola, con sus propios resultados, sin volver a descargar páginas ni necesitar una conexión vigente con Tiendanube.

Un rastreo cancelado, limitado o fallido también puede aportar capturas útiles. Su diagnóstico conserva la condición de muestra parcial. Al volver a analizar, se conservan tanto las capturas originales como los diagnósticos anteriores; no se sobrescriben ni se presentan como evidencia actualizada de la tienda.

## Señales y reglas

| Área | Comprobación de esta versión |
| --- | --- |
| HTTP y rastreo | Errores HTTP, bloqueos 403/429, bucles y límites de redirección, recursos descartados o no permitidos por robots |
| Títulos y descripciones | Texto ausente o vacío, varias etiquetas, repeticiones entre páginas de la muestra |
| Canonicals | Fuentes HTML y HTTP Link; destinos vacíos o no válidos, declaraciones conflictivas y destinos con errores HTTP ya capturados |
| Directivas robots | Meta robots y googlebot, X-Robots-Tag global o por agente; noindex y none se interpretan de manera restrictiva |
| Encabezados | Inventario H1–H6, ausencia de H1, encabezados sin texto y revisión contextual de saltos dentro de main |
| Imágenes | Atributo alt ausente, diferenciado de alt vacío; no se descargan imágenes ni se decide automáticamente su función |
| Enlaces | Variables `{url}` sin sustituir y destinos 404/410 que constan en la misma muestra |
| Paginación | Revisión de canonical hacia la primera página; los títulos y descripciones repetidos en una secuencia paginada no se marcan como duplicados |
| Versiones localizadas | Inventario hreflang en HTML y HTTP, valores incompletos y retorno no confirmado en la muestra |
| Contenido | Huellas del texto principal extraído, con recomendación de comprobar intención y equivalencia antes de actuar |

Las ausencias observadas en HTML recibido requieren comprobar el render antes de concluir que faltan en la página que ve un usuario. Los casos que exigen contexto o nuevas fuentes llevan el nivel **Requiere comprobación adicional**. Las observaciones directas se identifican como **Observado en la captura**. No se generan hipótesis sobre plantillas porque este módulo no inspecciona su código.

No hay reglas automáticas de longitud ideal de title o description, número máximo de H1, nombre de producto siempre H3, mínimo de palabras ni penalización por coincidencia textual. Un alt vacío puede ser adecuado para una imagen decorativa. La estructura de encabezados no demuestra su visibilidad CSS ni una certificación de accesibilidad.

Las páginas paginadas, las alternativas con canonical hacia otra URL, las que declaran noindex y las extracciones parciales se excluyen de las advertencias de texto repetido. La canonical declarada no prueba la seleccionada por Google. Robots.txt tampoco demuestra por sí solo el estado de indexación.

## Comparación con el catálogo guardado

Se busca una lectura de catálogo completada antes del rastreo, del mismo proyecto, dominio e identidad de conexión. Solo se comparan fichas observadas con ruta `/productos/{handle}/` y un único producto coincidente. El panel informa cuántas fichas coincidieron; la existencia de una captura compatible no se presenta como comparación efectiva si no hubo coincidencias.

La comparación se limita a metatítulo y metadescripción guardados y recibidos no vacíos, con procedencia y fecha. Las diferencias se presentan como revisión, porque pueden deberse a fechas distintas, sufijos de marca o reglas del tema. Un valor de catálogo vacío o ausente no genera una diferencia artificial. No se infiere la URL completa de categorías a partir de su slug.

Las categorías se diagnostican mediante su HTML capturado igual que otras páginas; no se inventa una relación con el catálogo cuando faltan los datos necesarios para probarla.

## Ejecución, acceso y límites

- Se utiliza el trabajador único de PostgreSQL y la cola existente. Abrir o filtrar el diagnóstico no ejecuta el analizador ni hace solicitudes externas.
- Los administradores y colaboradores pueden solicitar un diagnóstico de evidencia guardada; los lectores solo consultan resultados de sus proyectos. Se conservan POST y CSRF para las mutaciones.
- Un proyecto mantiene como máximo un trabajo activo, incluido el nuevo tipo de diagnóstico. Se conservan los límites globales y por organización.
- El analizador no tiene funciones de red, no ejecuta JavaScript ni evalúa expresiones de la página. lxml se configura con `no_network=True`, recuperación de HTML y límites del parser activos.
- Se procesan secuencialmente hasta 20 capturas, sin almacenar todas sus columnas HTML en la caché del QuerySet. Se comprueban permisos, cancelación y tiempo entre unidades de trabajo y antes de confirmar su resultado.
- Los inventarios de encabezados, enlaces, canonicals y hreflang se limitan a 200 entradas por documento. Títulos y descripciones conservan hasta 1,000 caracteres en la ficha, con longitud y huella del texto completo; alcanzar ese límite de extracción no es un error SEO.
- Los límites del parser o de extracción se declaran parciales. No se comparan duplicados de una extracción parcial como si fuera contenido completo.
- La revisión de hreflang no certifica todos los códigos de idioma o región, ni descarta otras declaraciones posibles en sitemaps. Un retorno no observado requiere comprobación adicional.
- Las respuestas privadas no se almacenan en cachés compartidas. Los resultados se escapan al generar HTML; la vista no carga el cuerpo HTML completo de las capturas ni lo renderiza como contenido ejecutable.

Las prioridades P1–P3 organizan la revisión, no cuantifican una pérdida de tráfico ni garantizan que toda observación deba corregirse. Los enlaces no capturados no se clasifican como rotos. El módulo no conoce el estado de Google Search Console ni acredita resultados enriquecidos; esos conectores y validaciones corresponden a otras fases.

## Verificación

La suite completa pasa **121 pruebas sobre PostgreSQL**. Los nuevos casos incluyen ausencias y declaraciones múltiples, canonical HTML/HTTP, reglas robots por agente, paginación, alternativas canónicas, alt vacío, varios H1, navegación anterior al H1, contenido de scripts y plantillas, entidades externas inertes, límites de extracción, enlaces a errores observados, procedencia, aislamiento, filas inconsistentes entre organizaciones, permisos, CSRF, lectura sin análisis en GET y conservación de diagnósticos anteriores.

La comprobación de navegador utilizó web, trabajador y Scrapy en procesos separados, con transporte simulado y una base temporal eliminada al terminar. Verificó generación automática, enlace roto observado, filtro por prioridad, evidencia desplegable, presentación a 320 y 390 píxeles, consulta sin JavaScript y el nuevo trabajo sobre capturas guardadas. Sin errores JavaScript ni desbordamiento exterior. El primer trabajo inició un subproceso de rastreo; el segundo inició cero.

El perfil SQLite pasó 26 casos del módulo, con 10 omisiones explícitas de ejecución de cola que requieren PostgreSQL. No se diagnosticaron tiendas reales, no se crearon cuentas ni demostraciones en la base principal y no se modificaron metadatos de ninguna tienda. Las pruebas de contenido no equivalen a mediciones de posicionamiento o indexación.

## Fuentes y versiones

Motor `seo-html-1.0`. lxml **6.2.1** ya estaba instalado como dependencia del rastreador; ahora es una dependencia directa fijada en el lockfile. No se añadieron servicios, compilación desde fuentes ni instalaciones globales. Se usa Django **5.2.20** y se mantiene PostgreSQL **16.15**.

Documentación consultada el 6 de diciembre de 2026:

- [Enlaces de título](https://developers.google.com/search/docs/appearance/title-link?hl=es) y [metadescripciones](https://developers.google.com/search/docs/appearance/snippet?hl=es).
- [Canonicalización](https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls?hl=es), [directivas robots](https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag?hl=es) y [paginación](https://developers.google.com/search/docs/specialty/ecommerce/pagination-and-incremental-page-loading?hl=es).
- [Imágenes](https://developers.google.com/search/docs/appearance/google-images?hl=es), [enlaces rastreables](https://developers.google.com/search/docs/crawling-indexing/links-crawlable?hl=es), [versiones localizadas](https://developers.google.com/search/docs/specialty/international/localized-versions?hl=es) y [estados HTTP](https://developers.google.com/crawling/docs/troubleshooting/http-status-codes?hl=es).
- [Parseo lxml](https://lxml.de/parsing.html) y [seguridad](https://lxml.de/FAQ.html), recuperados mediante Context7 y contrastados con la versión instalada. No había índice específico de 6.2.
- [QuerySets de Django 5.2](https://docs.djangoproject.com/en/5.2/ref/models/querysets/), recuperados mediante Context7; la fuente disponible era 5.2.18 y las APIs utilizadas se comprobaron sobre 5.2.20.

Para revertir, detener el trabajador, conservar una copia de la base y revertir el commit. Revertir la migración 0004 elimina los diagnósticos y el campo de procedencia de los nuevos trabajos; no hacerlo si se necesita conservar su historial. Las capturas anteriores y los datos remotos de Tiendanube no se editan.
