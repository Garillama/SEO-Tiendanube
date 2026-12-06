# Auditorías públicas y calidad web

Un proyecto puede representar cualquier sitio público, aunque no sea una tienda Tiendanube y aunque no esté instalado Clustok. La cuenta del usuario y sus permisos sobre el proyecto siguen siendo necesarios. «Público» describe el sitio analizado, no el acceso a los resultados privados de la aplicación.

## Cómo usarlo

1. Crear un proyecto en una organización autorizada e indicar el dominio del sitio.
2. Abrir **Auditorías del sitio**, seleccionar **Rastreo y diagnóstico público** y elegir el presupuesto de recursos.
3. Abrir **Rendimiento y calidad** para analizar una URL concreta con PageSpeed, en móvil o computadora, o importar JSON de Lighthouse.
4. Consultar los resultados y, si se necesita, preparar HTML/PDF desde **Reportes**.

El rastreo ya no exige `StoreConnection`. Puede conservar una referencia opcional a una conexión existente para comparar capturas previas del catálogo, pero no utiliza un token para descargar las páginas. La lectura del catálogo sigue exigiendo una tienda conectada, dominio comprobado y permisos. Search Console y Analytics siguen requiriendo sus propias autorizaciones Google.

El trabajador comprueba permisos y dominio antes y después de cada respuesta. Archivar el proyecto, retirar acceso, cambiar el dominio o cancelar el trabajo impide guardar una respuesta en curso. Un reanálisis utiliza las capturas previas sin volver a consultar el sitio. La cola, los límites de admisión y la ejecución de un trabajo a la vez se conservan.

## Qué cubre cada revisión

| Revisión | Fuente | Alcance |
| --- | --- | --- |
| Rastreo y diagnóstico | HTML y respuestas HTTP públicas | Robots, sitemaps, enlaces, estados, títulos, descripciones, encabezados, imágenes, canonicals, directivas y datos estructurados de la muestra. |
| PageSpeed | API oficial de Google, con Lighthouse | Una URL y dispositivo por trabajo: rendimiento, accesibilidad, buenas prácticas y SEO. |
| Lighthouse importado | Archivo JSON aportado por el usuario | Proyección de una prueba existente; conserva su fecha, versión y dispositivo, sin certificar autenticidad ni generar una medición nueva. |

El rastreador mantiene su presupuesto de 2–20 recursos, que incluye robots, sitemaps y redirecciones; no equivale a revisar 20 páginas HTML ni todo el sitio. Conserva la validación DNS contra destinos privados, mismo hostname, HTTPS, respeto de robots y detención sin reintentos ante 403/429. No ejecuta JavaScript.

La prueba Lighthouse cubre la página renderizada que declare el reporte. Las unidades `millisecond` de Lighthouse se normalizan a milisegundos; las unidades incompatibles se descartan. Una puntuación de 100 no certifica indexación, posicionamiento, accesibilidad completa ni ausencia de errores en otras páginas. No se instaló ni se ejecuta un navegador local automáticamente desde el trabajador: PageSpeed hace la prueba remota; los reportes del navegador se importan.

## PageSpeed y su clave

Configuración opcional, exclusivamente en el `.env` privado del servidor:

```dotenv
PAGESPEED_API_KEY=valor_privado
```

La clave pertenece a un proyecto Google con PageSpeed Insights API habilitada; no es el token de Tiendanube ni la clave de Clustok. Debe conservarse fuera de Git. Reiniciar la web y el trabajador después de configurarla. La aplicación no crea una cuenta de Google, una clave o un presupuesto contratado automáticamente.

El cliente solicita explícitamente las cuatro categorías mediante parámetros repetidos `category`, estrategia y locale. Solo llama a `https://pagespeedonline.googleapis.com/pagespeedonline/v5/runPagespeed`, no sigue redirecciones de ese endpoint ni reintenta respuestas fallidas. No envía tokens de la tienda. La respuesta tiene un máximo de 12 MiB; hay límites de espera de conexión/lectura y comprobaciones del trabajador durante el consumo de la respuesta. Un error, cuota agotada o resultado con `runtimeError` no se transforma en puntuaciones cero.

Google permite peticiones sin clave con cuota limitada. La primera prueba real sobre `https://example.com/` devolvió 429 sin clave; no se reintentó esa solicitud. Después de configurar la clave privada en este proyecto, una nueva prueba autorizada respondió correctamente: Lighthouse 13.6.0, las cuatro categorías y seis métricas válidas en 7.02 s. La web y el trabajador se reiniciaron para cargar la credencial. El resultado corresponde exclusivamente a example.com en móvil; no describe ninguna tienda del usuario. Ver [evidencia sanitizada](pagespeed-verification.json).

## Resultados y privacidad

Se guardan URL solicitada/final del mismo dominio, estrategia, fecha declarada, versión, condiciones, puntuaciones, métricas numéricas, avisos y hasta 120 entradas para revisar. Las categorías no devueltas quedan sin evaluar. Las pruebas manuales y las que la herramienta no pudo evaluar se distinguen de las observaciones automáticas; los recuentos no se reducen al truncar la lista.

Se conservan LCP, FCP, CLS, TBT, Speed Index y respuesta del servidor cuando existen valores/unidades válidos. TBT no se presenta como INP. Los percentiles de campo que Google devuelva se mantienen separados entre URL y origen, con sus valores brutos; la ausencia de CrUX no se reemplaza por ceros ni significa evaluación aprobada. Google anuncia la retirada de esos datos de esta API, por lo que su disponibilidad no se presupone y no se ha integrado una consulta CrUX separada.

Las importaciones admiten JSON de hasta 12 MiB. Se valida dominio, ruta pública, dispositivo, fecha y estructura; la URL no admite credenciales, destinos locales, rutas privadas o parámetros. Las capturas de pantalla, HTML y el reporte original completo no se guardan. Se conservan muestras limitadas de selectores/snippets como texto escapado. Las URLs de recursos se muestran sin query ni fragmento; esto no constituye una redacción exhaustiva de secretos que un usuario incluya en textos arbitrarios de un archivo.

Los documentos Codefy incluyen las categorías, métricas y observaciones seleccionadas, con su fuente y límites. El reporte de calidad mantiene su propia ruta e historial. Los reportes públicos compartidos conservan las proyecciones explícitas anteriores; no se amplió automáticamente su contenido a toda la evidencia Lighthouse.

## Verificación

- Suite completa: **263 pruebas descubiertas, 262 aprobadas y una medición opcional omitida**.
- **16 casos nuevos**: rastreo sin conexión, catálogo aún privado, cola, importación, límites, dominios/dispositivo, permisos, CSRF, proyección segura, categorías ausentes, valores inválidos, errores de Google, cancelación y exportación HTML/PDF real.
- Navegador: flujo de análisis con proveedor simulado, importación JSON, PDF real y rastreo sin conexión. Calidad revisada a 320, 390, 768 y 1440 px, sin desbordamiento exterior ni errores JavaScript. Las capturas se inspeccionaron visualmente.
- La revisión utilizó datos sintéticos, una base PostgreSQL temporal y respuestas simuladas. La base temporal se eliminó; no se incorporaron puntuaciones de ejemplo a los proyectos reales.
- La migración `audits.0010_web_quality` se aplicó al entorno local después de crear un respaldo privado. No se modificó ningún catálogo de tienda ni se preparó despliegue.

Evidencia local ignorada: `.logs/public-full-check.log`, `.logs/public-browser.json`, `.logs/public-quality-*.png`, `.logs/pagespeed-live.json` y `.logs/pagespeed-live-key.json`.

## Contrato y fuentes

Context7: `/websites/developers_google_speed_insights_rest_v5`, `/googlechrome/lighthouse` y `/microsoft/playwright`, consultados el 6 de diciembre de 2026. El JSON Lighthouse se lee por versión y propiedades recibidas, sin depender de un paquete Lighthouse instalado.

La skill `postman:api-discovery` identificó el endpoint mediante Orbit. El recurso seleccionado fue `urn:orbit:endpoint:v1:1Jfo7i1x79qpt6HoJnZyZJTv2QqEVkK5zFHQexJxjh378hxrPM5thbg2VLDfE:brewing:measure-page-performance`; search/integrate respondieron 200. Su ejemplo solo incluía rendimiento, por lo que no se tomó como cobertura suficiente: se contrastó con Google para solicitar las cuatro categorías. La CLI Postman instalada no reconoce `status`; no se inició sesión, no se consultaron recursos privados de equipo ni se publicó una colección o mock. Los contratos repetibles se mantienen en `tests/test_public_quality.py` con HTTPX MockTransport.

- [PageSpeed: inicio y clave opcional](https://developers.google.com/speed/docs/insights/v5/get-started).
- [PageSpeed v5: endpoint y categorías](https://developers.google.com/speed/docs/insights/rest/v5/pagespeedapi/runpagespeed).
- [Lighthouse: resultados y modos de puntuación](https://github.com/GoogleChrome/lighthouse/blob/main/docs/understanding-results.md).
- [Chrome: Lighthouse y sus formas de ejecución](https://developer.chrome.com/docs/lighthouse/overview).

Para revertir, detener web/trabajador, respaldar base y configuración y revisar el diff. Revertir la migración elimina los resultados `WebQuality`; no retirar esos datos automáticamente. La edición revierte también la separación del rastreo y catálogo, por lo que debe coordinarse con los trabajos existentes.

La comprobación posterior a la integración real volvió a aprobar los 16 casos de calidad con la unidad canónica `millisecond`. El cliente real confirmó la lectura de esos campos con Lighthouse 13.6.0. No se publicó la clave ni el JSON original completo.

El límite actual de HTML es 2 MiB; sitemaps y robots mantienen sus límites anteriores. Ver [ajuste y comprobación real en Rhino](limite-html.md).

El límite vigente de sitemaps es 8 MiB. Los recursos demasiado grandes con respuesta exitosa confirmada se registran y el rastreo continúa, manteniendo la muestra parcial. Ver [comprobación y límites actuales](limite-sitemap.md).
