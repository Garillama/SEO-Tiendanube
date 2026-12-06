# Contrato de lectura · Google Search Console

Referencia de mantenimiento; no especifica una API pública propia. El panel utiliza rutas HTML privadas con sesión Django, permisos por proyecto y CSRF en cambios. Los proveedores no se pueden elegir mediante parámetros de usuario.

| Operación | Origen y método | Entrada y respuesta utilizadas |
| --- | --- | --- |
| Consentimiento | GET `https://accounts.google.com/o/oauth2/v2/auth` | Cliente, redirect URI configurada, `response_type=code`, estado, scope `webmasters.readonly`, acceso offline, consentimiento/selector de cuenta. |
| Código → tokens | POST `https://oauth2.googleapis.com/token` | Formulario `authorization_code`, código, cliente/secreto y redirect URI exacta. Tokens, tipo Bearer, scope, expiración y refresh token obligatorio para esta conexión persistente. |
| Renovación | POST al mismo endpoint de tokens | Formulario `refresh_token`, cliente y secreto. Se conserva el refresh token previo si no vuelve a aparecer. |
| Propiedades | GET `https://www.googleapis.com/webmasters/v3/sites` | Bearer. `siteEntry`: `siteUrl` y `permissionLevel`; máximo 10,000 entradas. |
| Rendimiento | POST `https://www.googleapis.com/webmasters/v3/sites/{siteUrl}/searchAnalytics/query` | `siteUrl` codificada como un solo componente; inicio/fin, dimensión, `type=web`, `dataState=final`, `aggregationType`, límite y `startRow=0`. |
| Inspección | POST `https://searchconsole.googleapis.com/v1/urlInspection/index:inspect` | Bearer; `inspectionUrl`, `siteUrl`, `languageCode=es-MX`. Subconjunto de `inspectionResult.indexStatusResult`, sin descargar la página inspeccionada. |

## Rendimiento

Se hacen peticiones separadas para dimensiones `[]`, `[date]`, `[query]` y `[page]`. Resumen: `rowLimit=1`; otras tablas: `rowLimit=1000`. Agregación `byProperty` salvo páginas, `byPage`.

Se conservan `keys`, `clicks`, `impressions`, `ctr` y `position`. Las métricas deben ser números finitos no negativos; CTR entre 0 y 1, clics no mayores que impresiones. Las claves deben corresponder a la cantidad de dimensiones y medir como máximo 4,096 caracteres. Las fechas deben estar dentro del período solicitado. La ausencia de `rows` se interpreta como lista vacía; una forma incompatible se rechaza. Si Google devuelve `responseAggregationType`, debe coincidir con lo solicitado.

No se garantiza exhaustividad ni se identifica ausencia de datos con cero. No se agregan automáticamente datos entre las cuatro tablas. Cada conjunto guardado recibe fecha de consulta y procedencia; el trabajo conserva estado y configuración.

## Inspección

Campos opcionales conservados: `verdict`, `coverageState`, `robotsTxtState`, `indexingState`, `pageFetchState`, `lastCrawlTime`, `googleCanonical`, `userCanonical`, `crawledAs`. Son texto acotado a 4,096 caracteres por campo. Se requiere un objeto `inspectionResult.indexStatusResult`; no se infieren respuestas ausentes ni se presenta la consulta como prueba en vivo.

## Errores y límites

401/autorización vencida, 403/permisos o API deshabilitada y 429/cuota se muestran de forma distinta. Otros estados, redirecciones, errores de red y formas incompatibles generan un error acotado. No se persisten cuerpos de error. Sin reintentos automáticos. Timeout HTTPX de 15 segundos por fase de I/O; máximo 4 MiB de respuesta; el trabajo también conserva el límite global de cinco minutos del trabajador.

Las cuotas reales y la aceptación de credenciales dependen de Google. Estos contratos y las pruebas simuladas no prueban que un proyecto Cloud o una cuenta concreta estén autorizados.

## Pruebas conservadas

`tests/test_searchconsole.py` ejecuta solicitudes con `httpx.MockTransport` y verifica orígenes, codificación de propiedad, scope, métodos, payload, errores, datos admitidos y efectos persistidos. También incluye casos negativos por proyecto/rol y respuestas descartadas tras retirada de autorización. No sustituye una prueba de integración con consentimiento real.
