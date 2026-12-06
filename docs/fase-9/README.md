# Fase 9 · Rastreador acotado del sitio

El panel incorpora **Rastreo del sitio** como segundo tipo de trabajo. Utiliza la misma cola, los permisos y la exclusión de duplicados de la fase 8. La solicitud web no descarga páginas: un trabajador lanza Scrapy en un subproceso nuevo para cada recorrido.

## Utilizarlo

1. Actualizar el entorno con `bash scripts/setup.sh`. Esta entrega añade Scrapy y sus dependencias al lockfile y aplica la migración del tipo de trabajo y las evidencias de rastreo.
2. Iniciar PostgreSQL, la web y el trabajador siguiendo el README. No se instala un servicio permanente ni se inicia automáticamente al abrir el panel.
3. En un proyecto con dominio y conexión verificados, abrir **Trabajos y resultados guardados**, seleccionar **Rastreo del sitio** y elegir entre 2 y 20 consultas.
4. Consultar el estado o cancelar. Al terminar, actualizar la página para ver los recursos guardados y abrir su detalle.

El tipo anterior **Lectura del catálogo** sigue disponible y es el valor predeterminado. Si ya existe cualquier trabajo activo en el proyecto, se devuelve ese trabajo: cambiar el selector no crea una segunda ejecución simultánea.

## Recorrido y evidencia

- Comienza por `https://dominio/robots.txt`. Una respuesta 404 o 410 se registra como ausencia de ese archivo; un error de disponibilidad, una página HTML en su lugar o un fallo de descarga detienen el recorrido.
- Aplica las reglas de robots mediante el parser Protego de Scrapy, incluidos grupos de agente, comodines y reglas Allow/Disallow. Respeta una pausa mínima de un segundo y un Crawl-delay válido mayor, cuando se declara.
- Descubre la home, `/sitemap.xml`, hasta 20 sitemaps declarados en robots y los enlaces internos del HTML recibido. Recorre sitemap indexes y urlsets, con soporte de gzip acotado.
- Registra respuestas HTTP, destinos de redirecciones dentro del alcance, bucles o límites de saltos, URLs no permitidas por robots, referencias internas, procedencia y fecha.
- Conserva el HTML recibido de las páginas y el texto de robots en la base privada, junto con la huella SHA-256 de los bytes recibidos. No se ejecutan scripts. La evidencia del sitemap incluye estado, huella, formato, entradas y referencias seleccionadas; no conserva su XML completo.
- Los resultados de una ejecución interrumpida, cancelada o limitada se conservan como parciales. Los resultados no incluyen diagnóstico SEO automático ni una conclusión sobre la indexación en Google.

Una URL bloqueada por robots puede aparecer como recurso descartado sin respuesta HTTP: se examinó la regla, no se descargó la página. Las referencias de sitemaps y HTML se contabilizan como observaciones, no como un total de URLs únicas.

## Alcance y límites

| Control | Valor de esta entrega |
| --- | --- |
| Ejecución | Un trabajo activo global, un subproceso de rastreo y una descarga a la vez |
| Recursos por trabajo | De 2 a 20; incluyen robots, sitemaps, redirecciones y descartes por robots |
| Respuesta descomprimida | Hasta 1 MiB por recurso; robots hasta 512 KiB |
| Tiempo | 5 minutos supervisados desde el padre; cierre del hijo al cancelar o agotar el plazo |
| Conexión/descarga | Timeout de 15 segundos de Scrapy; sin reintentos |
| Redirecciones | Hasta 5 saltos, validados uno a uno; sin redirects ni meta refresh automáticos |
| Descubrimiento | Hasta 2,000 URLs admitidas por recorrido |
| Referencias guardadas | Hasta 200 por documento; una extracción truncada se declara parcial |
| Gzip/XML | Descompresión acotada; se rechazan DTD, entidades y XML inválido |

El cierre forzado del hijo puede añadir hasta unos segundos de limpieza al plazo. No es un presupuesto de tiempo para esperas de base de datos. El catálogo conserva el límite cooperativo documentado en fase 8.

Solo se visita **HTTPS en el hostname exacto del proyecto**, con puerto predeterminado. No se siguen versiones www, subdominios, destinos HTTP u otros dominios automáticamente. Se descartan cuentas, administración, carrito, checkout, búsquedas internas y archivos ajenos al HTML/sitemap previsto.

Como política conservadora, solo se admite la query `page` con un entero positivo acotado. Otras queries se excluyen del recorrido; no se transforman en URLs limpias ni se concluye que sean duplicados o que deban llevar una canonical determinada. El fragmento se elimina para evitar repetir una descarga idéntica. Un muestreo de 20 recursos no implica cobertura completa del sitio.

## Conexiones y datos privados

El resolver valida las direcciones que Twisted entrega realmente al conector. No es una comprobación DNS preliminar seguida de una resolución distinta. Se retienen las direcciones hasta completar la respuesta y se rechaza todo el resultado si incluye una IP privada, local, reservada, multicast o un mecanismo de traducción/túnel IPv6 no admitido. Una nueva resolución vuelve a pasar por ese filtro.

La validación de URL también se aplica en el downloader, antes de cada conexión, y en el padre antes de guardar evidencia. Los IP literales, credenciales en URL, otros esquemas, puertos y dominios no se admiten. TLS usa la verificación de certificados de BrowserLikeContextFactory. Se desactivan proxies de entorno, cookies, reintentos, telnet y control remoto de Scrapy; los únicos handlers habilitados son HTTP/HTTPS.

El hijo recibe únicamente un entorno mínimo sin las credenciales de PostgreSQL, Clustok o Tiendanube, y no importa Django ni consulta la base. Esta separación no es un sandbox del sistema operativo. El padre comprueba permisos, dominio, conexión, cancelación y plazo mientras supervisa el proceso y antes de autorizar que continúe. No se imprime ni se guarda stderr externo; los errores públicos son controlados.

Un 403 o 429 detiene el trabajo después de guardar el estado observado, sin reintentar ni intentar evadir el bloqueo. Las redirecciones hacia destinos excluidos se registran sin seguirlas. No se envían formularios, no se modifica la tienda y no se usan sesiones autenticadas para el rastreo.

El HTML recibido puede contener información pública dinámica; se conserva como evidencia privada por proyecto y queda incluido en sus copias de base. No se incorpora a Git ni se renderiza como HTML ejecutable en el panel. La publicación y la política de retención de una instalación de producción deberán definirse en la etapa de despliegue.

## Verificación

La suite completa pasa 95 pruebas en PostgreSQL. Los nuevos casos verifican política de URLs, direcciones IPv4/IPv6, respuesta DNS mixta, XML y gzip acotados, ejecución real del pipeline de Scrapy con transporte simulado, robots, sitemaps, redirecciones, 403/429, presupuesto, rechazo de HTML como robots, IPC, supresión de variables privadas y cierre del subproceso al cancelar.

Una prueba con el handler HTTP real y una respuesta DNS sintética privada confirmó que el resolver filtrado participa en la conexión: no hubo respuesta HTTP y se registró destino bloqueado. Los escenarios de contenido utilizan respuestas simuladas, no tiendas reales.

La prueba visual utilizó web, trabajador y Scrapy en procesos separados, una base temporal y transporte simulado. Pasó programación, duplicados, cancelación pendiente, actualización automática, persistencia, visualización del destino de redirección, exclusiones de robots, ausencia de token en el panel, móvil a 320 y 390 píxeles y consulta sin JavaScript. Sin errores JavaScript ni desbordamiento exterior. No certifica accesibilidad completa ni resultados de Google.

La comprobación adicional del perfil SQLite pasó 11 casos, con 4 omisiones explícitas de ejecución de cola que requieren PostgreSQL. No se crearon cuentas ni rastreos de demostración en la base principal. El diagnóstico de títulos, descripciones, encabezados, canonicals y otras señales corresponde a la fase 10; este módulo proporciona su evidencia de entrada.

## Dependencias y fuentes

Scrapy **2.20.0** y Twisted **26.10.0** quedaron fijados en `uv.lock`, dentro de la `.venv` del proyecto y sin compilación desde fuentes ni cambios globales. El rango de Scrapy se limita a 2.20.x: se utiliza `TWISTED_DNS_RESOLVER` de esa línea y cualquier cambio requiere comprobar de nuevo la protección de conexiones.

Context7 consultado el 6 de diciembre de 2026, contrastado con el código instalado:

- [Scrapy 2.20: spiders](https://docs.scrapy.org/en/2.20/topics/spiders.html), [resolvers y settings](https://docs.scrapy.org/en/2.20/topics/settings.html), [seguridad](https://docs.scrapy.org/en/2.20/topics/security.html) y [robots](https://docs.scrapy.org/en/2.20/topics/downloader-middleware.html#module-scrapy.downloadermiddlewares.robotstxt).
- [Twisted: IHostnameResolver](https://docs.twisted.org/en/stable/api/twisted.internet.interfaces.IHostnameResolver.html) e [IResolutionReceiver](https://docs.twisted.org/en/stable/api/twisted.internet.interfaces.IResolutionReceiver.html).

Para revertir, detener el trabajador, conservar una copia de la base y revertir el commit. Revertir la migración 0003 elimina las evidencias de rastreo y el campo de tipo; no hacerlo sin respaldarlas. Las tablas de catálogo anteriores y los datos remotos de Tiendanube no se modifican.
