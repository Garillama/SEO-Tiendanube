# Límite HTML y diagnóstico de muestras parciales

Actualización posterior: el sitemap admite ahora 8 MiB y ciertos excesos de tamaño se omiten sin detener el resto del recorrido. La tabla y resultados de esta página documentan el ajuste anterior. Ver [límites vigentes](limite-sitemap.md).

El 6 de diciembre de 2026 se confirmó un fallo de captura en la home de Rhino. La página respondía HTTP 200, pero superaba el límite original de 1 MiB al descomprimirse. Scrapy descartaba la respuesta; el trabajador conservaba un registro genérico de descarga fallida. Reanalizar esos registros no descargaba la página otra vez y mostraba un estado de límite de páginas que no distinguía la muestra incompleta.

## Ajuste

`crawler/limits.py` concentra los límites por recurso:

| Recurso | Máximo |
| --- | --- |
| HTML de página | 2 MiB |
| Sitemap | 1 MiB |
| robots.txt | 512 KiB |

El límite HTML se aplica al downloader, la descompresión, el texto UTF-8 que se emite y la validación del trabajador antes de guardar. El límite previo de lectura de diagnósticos históricos de 4 MiB se conserva; no permite descargar cuerpos nuevos más grandes. El protocolo de eventos mantiene su máximo de 8 MiB. Los destinos, robots, tiempos, ausencia de reintentos y detención ante 403/429 se conservan.

Las respuestas que exceden el máximo se detienen. Se clasifican como `body_too_large` cuando lo detecta el spider o cuando Scrapy 2.20 comunica los fallos reconocidos de tamaño anunciado/descompresión. No se almacena el texto de las excepciones. Los errores no identificados conservan su clasificación genérica; no se inventa una causa.

El registro conserva el límite aplicable y el diagnóstico genera `capture_size_limit`. Las muestras parciales se presentan como **Rastreo parcial** o **Diagnóstico de muestra parcial**, sin cambiar los valores persistidos del estado. Los registros históricos se conservan; no se reescriben sus observaciones para atribuirles una causa no registrada originalmente.

El motor de diagnóstico pasa a `seo-html-2.2`. Las comparaciones que exigen reglas iguales no deben tratar esta versión como idéntica a 2.1.

## Verificación

La suite completa descubrió 268 pruebas: **267 aprobadas** y una medición opcional omitida. Cinco casos nuevos comprueban HTML gzip entre 1 y 2 MiB, detención por encima de 2 MiB, aceptación por el trabajador, límites por bytes UTF-8 y conservación de evidencia específica de tamaño. La prueba existente de reanálisis parcial verifica la etiqueta corregida. El sitemap gzip superior a 1 MiB sigue rechazándose.

En una ejecución nueva y acotada de Rhino, todos los recursos respondieron 200:

- robots.txt: descargado.
- Home: **1,453,887 bytes UTF-8**, capturada y analizada.
- sitemap.xml: consultado y procesado.
- /productos/: **742,210 bytes UTF-8**, capturada y analizada.

El trabajo terminó como **Rastreo parcial** con cuatro recursos y dos páginas HTML analizadas. El presupuesto y la cobertura de enlaces siguen limitando la muestra. Esto verifica la corrección de descarga; no constituye una auditoría completa del dominio ni una comprobación de indexación. Las variaciones de tamaño respecto de la primera comprobación pueden proceder del contenido dinámico.

La evidencia local se conserva fuera de Git en `.logs/rhino-download-diagnostic.log`, `.logs/html-limit-full-check.log` y `.logs/html-limit-rhino-result.json`. La última incluye identificadores privados del proyecto, que no se publican en esta documentación.

Fuente compatible con la instalación Scrapy 2.20.0: [DOWNLOAD_MAXSIZE](https://docs.scrapy.org/en/2.20/topics/settings.html#download-maxsize), contrastada mediante Context7 y código instalado. El límite se aplica antes y después de la descompresión. La clasificación de excepciones se verificó con el middleware real de compresión en los subprocesos de pruebas.

No hay paquetes ni migraciones nuevos. Para revertir, conservar las capturas, revertir el commit y reiniciar web/trabajador. Volver al límite anterior hará que páginas como la home de Rhino vuelvan a descartarse.
