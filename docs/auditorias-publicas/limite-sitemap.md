# Sitemaps grandes y continuación del rastreo

La comprobación del 6 de diciembre de 2026 sobre el sitemap de Damar recibió HTTP 200 y un XML bien formado de **4,996,314 bytes descomprimidos**, con **4,625 entradas**. El límite anterior de 1 MiB de nuestra herramienta impedía capturarlo; ese hallazgo no demostraba un bloqueo del sitio ni un error de Google.

## Límites actuales

- HTML: 2 MiB.
- Sitemap: **8 MiB**, tanto en descarga/descompresión HTTP como en el lector XML/gzip.
- robots.txt: 512 KiB.

Los límites se conservan en `crawler/limits.py`. No se amplió el máximo de HTML ni el protocolo de eventos. Los sitemaps no se envían completos al proceso Django: se conserva su hash y una proyección de metadatos y referencias.

La extracción mantiene sus límites: hasta 2,000 ubicaciones descubiertas por documento y 200 referencias en el evento. Se señala `truncated` cuando la cobertura es parcial. Descargar el archivo completo no significa visitar todas sus URLs; el presupuesto del trabajo continúa siendo de hasta 20 recursos.

## Comportamiento al superar un límite

Una respuesta de tamaño excesivo conserva el registro `body_too_large` y su observación `capture_size_limit`. Si se ha confirmado una respuesta exitosa, se omite esa URL y se continúa con otras del alcance. La URL permanece en el conjunto de visitadas y no se reintenta. El resultado se marca parcial.

Los bloqueos HTTP 403/429 siguen deteniendo el rastreo, incluso cuando la respuesta comprimida supera el límite. Para los fallos del middleware de compresión se reconoce únicamente el formato de excepción comprobado de Scrapy 2.20; no se guarda el texto original. Cuando no se conoce el estado HTTP, o existe un fallo de red/destino, el recorrido se detiene de forma conservadora. No hay fallback de resolución ni evasión de bloqueos.

## Verificación

La suite completa aprobó 270 pruebas de 271 descubiertas, con una medición opcional omitida. Después del ajuste final de identificación HTTP se repitieron y aprobaron los **25 casos del rastreador**, incluidos 403/429 con cuerpos comprimidos demasiado grandes.

Los nuevos escenarios aceptan XML gzip de 5 MiB, rechazan documentos superiores a 8 MiB, conservan el límite de 2,000 ubicaciones y verifican la continuación sin repetir las URLs descartadas. Las comprobaciones de HTML y destinos privados siguen vigentes.

El recorrido final de Damar completó su presupuesto de **20 recursos**, con **16 páginas HTML analizadas**. El sitemap respondió 200 y se procesó como `urlset`. Dos páginas, `/preventa/` y `/marcas-1ewpr/rhode/`, superaron 2 MiB: conservaron su observación de tamaño y el resto del recorrido continuó. No hubo bloqueos HTTP observados. El trabajo terminó como **Rastreo parcial**, no como auditoría completa del dominio.

Los registros anteriores conservan sus evidencias originales. Para revisar la configuración nueva se debe abrir la ejecución posterior, no volver a diagnosticar las capturas antiguas. Evidencia privada local: `.logs/damar-sitemap-size.json`, `.logs/sitemap-continuation-full-check.log`, `.logs/sitemap-final-crawler-check.log` y `.logs/sitemap-final-damar-result.json`.

## Archivo nativo y organización

El sitemap de Zenttu consultado es un `sitemapindex` con cinco archivos: productos, páginas, colecciones, artículos y blogs. El de Damar reúne las URLs en un `urlset`.

Tiendanube administra el archivo nativo y no permite cambiarlo desde el tema. Se pueden plantear sitemaps adicionales generados y alojados externamente, con actualización y verificación de propiedad para su envío cruzado a Google. Esta entrega no genera, aloja ni publica esos archivos ni altera el sitemap nativo de ninguna tienda.

El tamaño y número de URLs observados en Damar están por debajo de los límites de Google de 50 MB descomprimidos y 50,000 URLs por archivo. Eso no certifica el contenido semántico o la indexación de todas las entradas.

Fuentes: [Tiendanube: cambios permitidos desde código](https://ayuda.tiendanube.com/es_MX/123227-editar-el-codigo-de-diseno/que-tipo-de-cambios-se-pueden-hacer-sobre-el-diseno-via-codigo), [Google: formatos, límites y envío cruzado](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap), [Zenttu](https://zenttu.com/es/sitemap.xml) y documentación/código Scrapy 2.20 ya comprobados en el ajuste anterior.

No hay migraciones ni dependencias nuevas. Para revertir, revertir el commit y reiniciar web/trabajador; conservar capturas y credenciales. Revertir vuelve a aplicar el límite anterior de sitemap y el comportamiento de detención anterior.
