# Fase 14 · Datos propios y conexiones preparadas, sin gasto

El alcance acordado para esta entrega es **sin consultas de pago**. Se incorporan herramientas que trabajan con datos del proyecto, muestras aportadas y conexiones de lectura que requieren configuración y consentimiento. No se contrataron proveedores, no se copiaron credenciales de otras aplicaciones y no se ejecutaron solicitudes de pago.

La fase original incluía investigación externa, SERP, backlinks de terceros, seguimiento contratado, mapas y modelos de IA. **Esas ejecuciones no están implementadas ni activadas en esta entrega.** No se consideran sustituidas por datos manuales ni por resultados de Search Console. El plan conserva esa distinción.

## Funciones disponibles

Desde **Proyecto → Funciones ampliadas sin gasto**:

| Capacidad | Implementación y alcance |
| --- | --- |
| Contexto | Marca, público, notas y hasta diez dominios de referencia. Se guardan como información aportada, sin rastrear competidores. |
| Palabras guardadas | Identidad por proyecto, palabra normalizada y mercado; etiquetas, favoritos, filtros, historial y CSV. |
| Importación GSC | Lee hasta 1,000 consultas de una importación ya guardada, sin llamar otra vez a Google. Conserva fuente, propiedad, período y mercado sin segmentar. |
| Seguimiento propio | Historial de posición media GSC. Una favorita ausente recibe “no observada en la muestra”, sin posición cero ni supuesto “fuera del ranking”. No es un rastreador SERP contratado. |
| Oportunidades | Selección explícita de consultas de la última importación completada: al menos 50 impresiones y posición media entre 4 y 20, ordenadas por impresiones. No predice tráfico o conversiones. |
| Backlinks aportados | Fuente, origen, destino, texto, relación declarada y fecha. El destino pertenece al dominio del proyecto; no se comprueba la existencia del enlace. |
| Observaciones locales | Negocio, palabra, coordenadas, área, resultado y fecha. Posición solo cuando fue declarada como observada; ausencia y error siguen separados. |
| Muestras de IA | Proveedor, modelo, consulta, respuesta, citas, mercado y fecha aportados. La coincidencia de marca/dominio es textual; no prueba recomendación, veracidad o cuota de mercado. |
| Asistente local | Conversaciones privadas de cada usuario, con respuestas por reglas sobre datos guardados. No llama a modelos externos ni ejecuta herramientas de escritura comercial. |
| MCP | Servidor stdio real con una herramienta de lectura, temas delegados por proyecto, caducidad y revocación comprobadas en cada llamada. |
| Vistas compartidas | Publicación explícita de resumen o resumen/hallazgos, con vista previa, caducidad, revocación e incrustación opcional. No publica el reporte privado completo. |
| GA4 | OAuth independiente, selección comprobada de propiedad/flujo web e importación orgánica con trabajador. Requiere cliente Google y consentimiento reales. |
| IndexNow | Archivo de clave descargable y ubicación prevista. No se publica, verifica ni envía una URL. No se anuncia activación. |

Las muestras manuales muestran su procedencia declarada, no una comprobación independiente de la aplicación. Las visualizaciones y exportaciones no activan nuevas consultas.

## Palabras, mercados e importaciones

La normalización usa NFKC, espacios exteriores y casefold; no borra acentos ni combina mercados. La identidad incluye país, idioma y dispositivo. Las etiquetas se guardan sin duplicados y cada exportación utiliza los mismos filtros que su tabla.

Las consultas de la fase 12 no estaban segmentadas por país, idioma o dispositivo. Al importarlas se mantiene país vacío, idioma `und` y dispositivo `all`; el contexto comercial del proyecto no se utiliza para inventar un mercado. Una palabra manual de México permanece separada de su homónima sin segmentar.

La observación conserva propiedad, fechas, fuente, estado y métricas. Repetir el mismo trabajo de origen no duplica observaciones. Si varias consultas diferentes coinciden al normalizarse, no se suman clics ni se promedian sus posiciones: se omiten sus métricas, se informa la omisión y una favorita existente recibe estado de ambigüedad. La fuente original conserva sus filas.

Las escrituras se agrupan en lotes de hasta 200 bajo transacción y bloqueo del proyecto, en lugar de hacer miles de consultas individuales en la petición. Límites: 5,000 palabras, 500 favoritas y hasta 1,000 consultas recibidas por importación. Las omisiones por longitud, cupo o ambigüedad se comunican. Esto no sustituye mediciones de carga de producción.

El seguimiento es histórico de **posición media en GSC**, no una posición SERP exacta por ubicación. No hay programación de consultas externas ni estimaciones de volumen/CPC. El asistente local tampoco genera métricas que no existan.

## Muestras propias

Backlinks, datos locales y respuestas de IA tienen fuente, fecha, país e idioma, identidad de contenido y deduplicación por proyecto. Se admiten hasta 5,000 muestras por proyecto. El CSV respeta los filtros y protege valores textuales que podrían iniciar fórmulas de hojas de cálculo.

El registro local conserva un resultado observado, no observado o fallido. La distribución gráfica aparece al filtrar un negocio, palabra y país; muestra hasta 25 puntos relativos, sin escala cartográfica y sin llamar a Google Maps. Se conservan coordenadas y fechas en el detalle; no se infiere una tendencia entre muestras de fechas distintas.

La respuesta de IA se conserva como texto no confiable. Las citas son URLs declaradas y no se descargan ni se verifican. Se guarda qué marca/dominio se usó para comprobar coincidencias textuales, aunque cambie después el contexto. Un texto que mencione una marca de forma negativa sigue siendo una mención textual; no se etiqueta como recomendación.

## Analytics 4

Configurar en el archivo privado `.env`:

```dotenv
GOOGLE_ANALYTICS_CLIENT_ID=
GOOGLE_ANALYTICS_CLIENT_SECRET=
GOOGLE_ANALYTICS_REDIRECT_URI=http://127.0.0.1:8000/integrations/analytics/callback/
```

Habilitar Analytics Admin API y Analytics Data API, registrar exactamente el callback y preparar el consentimiento/usuarios de prueba según Google. `scripts/setup.sh` genera una clave Fernet independiente `GOOGLE_ANALYTICS_ENCRYPTION_KEY` si falta; no imprime ni sustituye una existente. La cuenta se conecta desde el panel con `analytics.readonly`, por separado de Search Console.

El ID de propiedad se introduce explícitamente y se comprueba con la cuenta autorizada y un flujo web cuyo dominio coincide. No se guardan listas de nombres de propiedades de otros clientes en el proyecto; solo se conserva la seleccionada después de comprobarla. La consulta de cuentas está acotada a 200 cuentas/500 propiedades y señala si hay paginación pendiente; no finge un inventario completo.

Los trabajos conservan identidad de conexión, propiedad, período y dominio. Antes de consultar y después de cada respuesta se revisan permisos, cancelación, dominio y vigencia de la conexión. Desconectar retira credenciales locales y conserva resultados; retirar el consentimiento global se hace desde Google. Los estados OAuth están ligados a sesión/usuario/proyecto/dominio, caducan a diez minutos y son de un solo uso.

Se leen cuatro conjuntos: resumen, páginas de entrada, eventos y comercio, filtrados por `hostName` exacto y canal `Organic Search`. Cada conjunto comprueba primero compatibilidad de dimensiones y métricas con la API. Hay además comprobaciones de propiedades/flujo y renovación de token cuando procede: el contador de cuatro conjuntos no cuenta todas las peticiones.

Se conservan moneda, zona horaria, restricciones, muestreo, motivos de vacío y cuotas informadas. El límite es 1,000 filas por conjunto; la vista muestra hasta 50. Ausencia de filas no se convierte en cero. Ingresos y compras son los que registra Analytics, no pedidos de Tiendanube verificados. Un fallo deja visibles los conjuntos parciales y no dispara reintentos automáticos.

No se igualan sesiones GA4 y clics GSC ni se unen automáticamente períodos de distinta zona horaria. Los reportes HTML/PDF admiten estas importaciones con sus límites y fuentes. La comparación automática homogénea de GA4 no se implementa: el documento lo indica en lugar de inventar diferencias.

## Acceso MCP

Un administrador autoriza en **Lecturas para agentes** los temas concretos: contexto, palabras, diagnósticos, lista de reportes, oportunidades y/o muestras. La clave se muestra una vez; solo se guarda SHA-256. Vigencia de 1 a 90 días y hasta 100 conexiones vigentes por proyecto.

El SDK oficial MCP **1.30.0** está fijado en el lockfile. Se carga únicamente al arrancar el comando del servidor; no se inicia al abrir el panel. Se añadieron 18 paquetes Python en la `.venv`, sin modificar runtimes globales ni arrancar servicios adicionales.

Configurar `SEO_MCP_TOKEN` en el entorno privado del proceso y ejecutar:

```bash
bash scripts/mcp.sh
```

Un cliente stdio puede usar `bash` como comando y la ruta absoluta de `scripts/mcp.sh` como argumento separado. El script resuelve la carpeta del proyecto y carga su configuración. No pasar claves como argumentos del proceso ni pegarlas en reportes o repositorios.

La herramienta `project_read` tiene esquema de entrada/salida, temas enumerados y anotaciones de solo lectura. Devuelve hasta 50 registros por lectura. Cada llamada vuelve a comprobar clave, ámbito, caducidad, proyecto activo y permisos actuales de quien la autorizó. La revocación impide lecturas posteriores en una sesión ya abierta. No hay herramienta para obtener tokens globales, llamar a proveedores o ejecutar escrituras.

El ORM se ejecuta mediante `sync_to_async(thread_sensitive=True)`; no se desactivó la protección async de Django. El contenido aportado se identifica como datos no confiables. Las conversaciones locales están separadas por usuario/proyecto y limitadas a 50 sesiones y 20 intercambios por sesión.

Este servidor es **stdio local**, no un servicio MCP HTTP público ni OAuth remoto. Debe ejecutarlo un operador en un entorno de confianza: la clave limita las herramientas, no los permisos de un proceso que ya tenga acceso al sistema de archivos y configuración del servidor. El despliegue/red y sus límites operacionales corresponden a la fase 15.

## Compartir reportes

Desde un reporte generado, un administrador puede abrir las vistas previas concretas de:

- Solo resumen y alcance.
- Resumen y hallazgos, sin evidencia detallada.

La creación exige elegir alcance, vigencia y marcar autorización de publicación. Se congela una proyección explícita: no incluye catálogo completo, filas de consultas, credenciales, evidencias privadas ni el reporte original íntegro. Por defecto no se permite incrustación; habilitarla es otra selección explícita y se proporciona su código iframe.

El enlace contiene una clave aleatoria que se muestra una vez y solo se almacena como hash. Vence entre 1 y 30 días; se admiten hasta 100 enlaces vigentes del proyecto, todos revocables. Desactivar el enlace, archivar el proyecto o retirar el permiso de administración a su creador impide nuevas lecturas públicas. Los datos ya descargados por un destinatario no se pueden retirar remotamente.

La vista es de lectura, sin scripts ni formularios, con política de recursos restrictiva, `no-store`, `no-referrer` y `noindex/nofollow`. No se modifica el acceso al documento privado. Las queries de callbacks y las claves de rutas compartidas se redactan en los logs Django; el servidor/proxy de producción debe configurar su propia redacción, que este filtro no controla.

## IndexNow y proveedores de pago

IndexNow solo prepara una clave válida y su archivo `.txt` desde un POST del administrador. Mantiene dominio y clave, y obliga a preparar otra al cambiar el dominio. El panel dice “alojamiento sin verificar” y “ninguna URL enviada”. No se modifica la raíz de una tienda Tiendanube. Verificar alojamiento y enviar avisos exigirían implementar y probar esas operaciones por separado; el archivo local no demuestra propiedad ni indexación.

DataForSEO, Ubersuggest, OpenRouter, proveedores de SERP/backlinks, posiciones y mapas permanecen sin conectar. No hay rutas de ejecución de pago, failover ni un selector que las habilite al añadir una clave. El bloqueo central de operaciones de pago rechaza la solicitud sin red. Sus adaptadores de ejecución, presupuestos contratados, estimaciones y programaciones se dejan fuera del alcance sin gasto; no se declaran implementados por haber consultado su documentación.

La revisión documental incluyó DataForSEO como referencia del inventario, sin instalar su SDK o consultar su API. Orbit respondió 403 y se detuvo sin reintentos; se utilizaron documentación oficial y Context7. La CLI Postman 1.77 disponible no expone la interfaz MCP indicada por la skill; no se actualizó globalmente. El protocolo se comprobó con el cliente oficial Python y se conservaron pruebas repetibles en el repositorio.

## Verificación y uso

La suite completa pasa **238 pruebas PostgreSQL**, con **34 casos nuevos** de esta entrega. Cubren mercados, importaciones idempotentes, normalización ambigua, filtros/CSV, datos declarados, escape, ausencia de gasto, conversaciones privadas, permisos MCP, protocolo stdio real, revocación en sesión, publicación por proyección, caducidad, aislamiento, embed explícito, claves IndexNow, OAuth GA4, cifrado/renovación, contrato HTTP, compatibilidad y respuestas descartadas tras cancelación o pérdida de autorización.

La prueba de navegador usó base temporal, datos sintéticos y web/trabajador separados. Pasó contexto, importación GSC sin duplicados, CSV, historial, muestras, asistente local, emisión/revocación MCP, vista previa y revocación pública, IndexNow sin activación y cuatro conjuntos GA4 con `MockTransport`. Se comprobó 320/390 px sin desbordamiento exterior y uso sin JavaScript. No se conectó una cuenta real, no se pagó un proveedor y se eliminaron los datos temporales al terminar. La base principal no recibió cuentas, conexiones, enlaces o muestras de demostración.

Para repetir: `bash scripts/check.sh` o `manage.py test tests.test_workbench tests.test_analytics`. SQLite omite tres pruebas que requieren PostgreSQL: dos del trabajador GA4 y una de MCP con otro proceso. Las pruebas simuladas no demuestran consentimiento, conectividad, cuotas reales ni datos de una cuenta concreta de Google.

Fuentes consultadas el 6 de diciembre de 2026:

- [Google Analytics Admin: cuentas autorizadas](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1beta/accountSummaries/list) y [flujos](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1beta/properties.dataStreams/list).
- [Data API runReport](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport) y [checkCompatibility](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/checkCompatibility).
- [SDK oficial MCP 1.30](https://github.com/modelcontextprotocol/python-sdk/tree/v1.30.0), [async Django 5.2](https://docs.djangoproject.com/en/5.2/topics/async/), [IndexNow](https://www.indexnow.org/documentation).
- Context7: `/websites/developers_google_analytics_devguides_reporting_data_v1`, `/modelcontextprotocol/python-sdk` (versión 1; sirvió 1.30.0, compatible con la instalada) y `/websites/dataforseo_v3` como referencia no ejecutada.

Para revertir, detener web/trabajador/servidores MCP, respaldar base y configuración y revertir el commit y sus dependencias. Las migraciones nuevas contienen contextos, palabras, muestras, conversaciones, permisos, vistas y datos GA4: revertirlas elimina esos registros. No retirar datos existentes como parte de una comprobación rutinaria.
