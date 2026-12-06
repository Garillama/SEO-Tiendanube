# Fase 12 · Search Console

La aplicación incorpora conexión OAuth de Google por proyecto, selección de propiedades autorizadas, importaciones de rendimiento, comparación de períodos, exportación CSV e inspección del estado de una URL conocido por Google. Todo el acceso al proveedor es de lectura. No se publican cambios en tiendas ni se solicitan indexaciones.

La implementación está probada con transporte simulado y bases temporales. **No se ha conectado una cuenta real ni se han configurado credenciales OAuth de Google en la base principal.** La comprobación del consentimiento y de las respuestas con una cuenta real requiere esa configuración y la autorización del titular.

## Configurar Google

1. En un proyecto propio de Google Cloud, habilitar **Search Console API** y configurar la pantalla de consentimiento, la audiencia y, cuando corresponda, los usuarios de prueba. Cumplir los requisitos de verificación de Google antes de ofrecer públicamente la conexión.
2. Crear un cliente OAuth de tipo **Aplicación web** y registrar exactamente la URI de retorno. Para desarrollo: `http://127.0.0.1:8000/integrations/google/callback/`. En producción, utilizar HTTPS y `DJANGO_DEBUG=false`.
3. Completar en el archivo privado `.env`, sin compartir valores en chats o Git:

   ```dotenv
   GOOGLE_SEARCH_CLIENT_ID=
   GOOGLE_SEARCH_CLIENT_SECRET=
   GOOGLE_SEARCH_REDIRECT_URI=http://127.0.0.1:8000/integrations/google/callback/
   ```

4. Ejecutar `bash scripts/setup.sh`. La preparación genera `GOOGLE_SEARCH_ENCRYPTION_KEY` si falta, independientemente de la clave de Tiendanube, sin imprimirla ni reemplazar una existente. Conservarla en las copias privadas: sustituirla sin migrar las credenciales impide descifrarlas.
5. Iniciar la web y el trabajador según el README. Un administrador de organización abre el proyecto y **Search Console y rendimiento**, pulsa **Conectar con Google**, concede el permiso y selecciona una propiedad. La sesión local de Codefy debe seguir abierta en el mismo navegador.

No se toman credenciales del antiguo OpenSEO ni de otras aplicaciones. El secreto del cliente permanece en el servidor. La aplicación solicita únicamente `https://www.googleapis.com/auth/webmasters.readonly`; no solicita correo, perfil ni permisos de escritura. Google puede exigir nueva autorización por caducidad, retirada de permisos o restricciones de una aplicación en pruebas.

## Propiedades y acceso

- Una conexión independiente por proyecto; la cuenta se autoriza explícitamente para compartir sus resultados con las personas que tengan acceso al proyecto.
- Solo los administradores de organización y el operador pueden conectar, actualizar propiedades, seleccionar una o desconectar.
- Los colaboradores pueden programar importaciones e inspecciones. Los lectores pueden consultar resultados guardados, comparar y exportar; no provocar consultas a Google.
- Se conservan las propiedades devueltas por Google con `siteOwner`, `siteFullUser` o `siteRestrictedUser`; se descartan usuarios no verificados. Un permiso restringido no garantiza acceso a todos los datos: un rechazo posterior se muestra como tal.
- Se filtran por el dominio exacto del proyecto. Para propiedades de prefijo se admiten raíces HTTP/HTTPS de ese hostname; no se sustituyen protocolos, `www`, puertos o subcarpetas. Una propiedad `sc-domain:` debe coincidir exactamente con el dominio configurado.
- Una propiedad de dominio puede agregar protocolos y subdominios. El selector explica su alcance; no se presenta como si fuera exclusivamente una URL HTTPS.
- Seleccionar o actualizar propiedades vuelve a consultar permisos. Antes de cada trabajo se consulta otra vez la lista de propiedades; durante el trabajo se revisan también los permisos locales y la identidad de la conexión.
- El administrador que autorizó la conexión debe seguir activo y conservar permiso de administración. Si deja de tenerlo, se requiere reconectar con un administrador autorizado.

Cambiar el dominio, archivar el proyecto, retirar permisos, cambiar la propiedad, volver a conectar o desconectar invalida trabajos que ya no coincidan. Se comprueba de nuevo después de cada respuesta, antes de persistirla. La desconexión elimina credenciales y estados OAuth locales, conserva el historial e impide consultas posteriores con esa conexión. No revoca automáticamente el consentimiento global de Google: podría afectar a otros proyectos de la misma cuenta/aplicación. El panel enlaza a las conexiones de la cuenta para que su titular lo retire expresamente.

## Rendimiento e historial

Cada importación ocupa la cola PostgreSQL existente. No ejecuta trabajo largo dentro de la petición web, no requiere una conexión Tiendanube y no rastrea el sitio.

- Fechas inclusivas de Google en horario del Pacífico; hasta 90 días anteriores a hoy y dentro de los últimos 480 días como límites propios de la aplicación. Google puede disponer de menos datos. El formulario propone los últimos 28 días hasta tres días antes de hoy.
- Búsqueda `web`, datos `final`, sin filtros adicionales. Se conserva esa configuración junto con las fechas y la propiedad.
- Cuatro consultas de datos: resumen sin dimensiones, fecha, consulta y página. Además, una consulta de propiedades y, si hace falta, una renovación de token. El contador de cuatro conjuntos **no es un contador de todas las peticiones OAuth/API**.
- Hasta 1,000 filas por tabla, sin descarga exhaustiva ni paginación remota automática. Se señala si se alcanza el límite. Incluso por debajo, la API puede devolver solo las filas principales u omitir búsquedas por privacidad.
- Resumen, fecha y consulta se agregan por propiedad; las páginas, por página. No se calcula el resumen sumando consultas o páginas ni se promedian sus posiciones para inventar un total.
- El CTR se conserva como fracción y se presenta como porcentaje. La posición es una media suministrada por Google, no un puesto fijo garantizado.
- Fechas sin filas no se rellenan con cero. Una respuesta sin filas no demuestra ausencia de tráfico o de indexación.
- Se conserva cada ejecución, sus fechas, resultado, procedencia y momento de lectura. Las tablas se paginan localmente de 50 en 50; abrirlas no llama a Google.

Una interrupción, cancelación o error puede dejar conjuntos parciales ya guardados. El panel indica que la importación no terminó correctamente y no presenta el resto como si estuviera consultado. Una respuesta en curso se descarta si cambian sus permisos o se cancela antes de guardarla. No hay reintentos automáticos ante 401, 403, 429, otros errores HTTP, redirecciones o errores de transporte.

## Comparación y CSV

La comparación utiliza exclusivamente el resumen de dos importaciones completadas del mismo proyecto, propiedad, tipo de búsqueda y estado de datos. Exige períodos de igual duración y sin solapamiento. Ofrece las últimas 200 importaciones completadas; no interpreta los cambios como prueba de una causa SEO.

Se muestran valores A/B, diferencia B − A y cambio relativo de clics/impresiones cuando la base no es cero. El CTR se compara en puntos porcentuales y la posición en posiciones. No se sustituyen resúmenes ausentes por ceros.

Cada importación se puede descargar en CSV con propiedad, período, filtros fijos, estado del trabajo, dimensión, clave, métricas y fecha de lectura. El CTR exportado es una fracción y así lo indica su columna. Los valores de texto que podrían iniciar fórmulas de hoja de cálculo se prefijan con apóstrofo. La descarga respeta el acceso al proyecto y también puede reflejar resultados parciales, identificados por el estado de su trabajo.

## Inspección de URLs

Desde el proyecto se puede programar una inspección individual de una URL de su dominio exacto y dentro del alcance de la propiedad elegida. Se usan el mismo trabajador, comprobaciones de permisos, cancelación, límites y credenciales cifradas.

Se conserva un subconjunto explícito de `indexStatusResult`: veredicto, cobertura, robots, permiso de indexación, obtención, último rastreo, canónicas y rastreador, cuando Google los devuelve. Los campos ausentes no se inventan. Las inspecciones tienen su propio historial y se muestran las 20 más recientes en el proyecto.

**Esta API consulta la versión conocida por el índice de Google. No ejecuta “Probar URL publicada”, no envía solicitudes de indexación y no garantiza resultados enriquecidos.** No se mezclan sus resultados con la indexabilidad técnica inferida por el rastreador local. No se llama a Indexing API ni a endpoints para modificar propiedades o sitemaps.

## Seguridad y contrato

El [contrato conservado](CONTRATO.md) identifica orígenes, parámetros y límites de respuesta. Las peticiones usan HTTPX ya instalado: sin nuevas dependencias, descubrimiento dinámico ni descarga de SDKs.

El flujo OAuth REST sigue la documentación oficial para aplicaciones web confidenciales. Es una implementación acotada, no un proveedor de identidad general. Se optó por no instalar otro SDK para este conjunto reducido de operaciones; su seguridad depende de los controles y pruebas descritos, no de esa decisión por sí sola.

- Estado aleatorio de 256 bits, ligado a usuario, proyecto, dominio y sesión de servidor; solo se guarda su SHA-256. Expira a los diez minutos y se consume una vez, también ante rechazo de consentimiento o fallo posterior.
- Inicio de conexión por POST con CSRF. Retorno por GET de Google, con estado comprobado; sin sesión se vuelve al login sin copiar el código a `next`.
- Una autorización posterior o desconexión impide que una respuesta anterior en curso reinstale credenciales. La instalación de una nueva conexión ocurre solo después de comprobar token, scope y respuesta de propiedades.
- Access y refresh tokens cifrados con Fernet independiente. Renovación serializada con bloqueo de fila; se conservan refresh token y scope cuando Google los omite en la renovación. Se comprueba la vinculación al cliente OAuth y la caducidad de acceso temporal cuando Google la devuelve.
- Orígenes de Google fijos; la propiedad viaja codificada como un componente de ruta. Sin redirecciones ni proxies de entorno, 15 segundos de timeout y máximo 4 MiB de JSON por respuesta. Se validan estructuras, cantidades, claves y métricas finitas antes de guardarlas.
- Errores traducidos a mensajes acotados. No se guardan códigos OAuth, cuerpos de error, cabeceras ni tokens en trabajos o actividad. Los valores externos se escapan en HTML.
- El retorno no renderiza códigos ni errores externos y envía `no-store`/`no-referrer`. Los logs Django de peticiones redactan su query. **En un despliegue hay que excluir también la query del callback de los logs del proxy, servidor y observabilidad**; el filtro de Django no controla sistemas externos. Los decoradores de variables sensibles no sustituyen configurar `DEBUG=false` en producción.

## Verificación realizada

La suite completa incluye **184 pruebas PostgreSQL**, con 33 casos de esta integración: contrato HTTP, fechas y entradas nativas en español, cifrado y renovación, scopes, estado de un uso/sesión/caducidad, permisos y aislamiento, callback sin filtración, cancelación y respuestas en curso, errores 403/429 sin reintentos, resultados parciales, CSV, comparaciones e inspección de URLs.

La prueba de navegador ejecuta web y trabajador separados en una base PostgreSQL temporal: programación y finalización, resumen/tablas, CSV, comparación, inspección, historial, desconexión y acceso posterior a resultados. Se comprobó escritorio, móvil 320/390, ausencia de desbordamiento exterior y consulta sin JavaScript. La base, usuario y datos simulados se eliminan al terminar. No se crean cuentas, conexiones o métricas de demostración en la base principal.

Las pruebas HTTP usan `httpx.MockTransport`: ejercitan serialización, cabeceras, rutas, respuestas y persistencia, pero **no acreditan consentimiento real, TLS, conectividad, cuotas ni permisos efectivos de una cuenta Google**. La CLI Postman disponible no reconoce `status`; se omitió búsqueda de recursos de organización. Orbit encontró candidatos públicos, pero el paso integrate falló y algunos paths diferían del contrato oficial; no se usaron como autoridad. Se contrastaron endpoints con documentación oficial y se conservaron contratos/pruebas en este repositorio.

Reproducir con `bash scripts/check.sh`. El perfil SQLite permite probar panel y lógica con `DB_ENGINE=sqlite uv run --locked --no-sync --env-file .env python manage.py test tests.test_searchconsole --noinput`; los cuatro casos de trabajador requieren PostgreSQL.

## Fuentes

Consultadas el 6 de diciembre de 2026:

- [OAuth para aplicaciones web de Google](https://developers.google.com/identity/protocols/oauth2/web-server).
- [sites.list](https://developers.google.com/webmaster-tools/v1/sites/list), [niveles de permiso](https://developers.google.com/webmaster-tools/v1/sites), [Search Analytics query](https://developers.google.com/webmaster-tools/v1/searchanalytics/query).
- [URL Inspection index.inspect](https://developers.google.com/webmaster-tools/v1/urlInspection.index/inspect).
- [Django 5.2, widgets](https://docs.djangoproject.com/en/5.2/ref/forms/widgets/), [sesiones](https://docs.djangoproject.com/en/5.2/topics/http/sessions/), [transacciones](https://docs.djangoproject.com/en/5.2/topics/db/transactions/) y [errores sensibles](https://docs.djangoproject.com/en/5.2/howto/error-reporting/).

Context7: `/websites/developers_google_webmaster-tools` y `/django/django`, solicitud 5.2; sirvió documentación Django 5.2.18, contrastada con 5.2.20 instalada. No se modificaron dependencias.

## Reversión

Detener web y trabajador, respaldar base/configuración privadas y revertir el commit. Las migraciones nuevas añaden tablas de conexiones, estados, resultados e inspecciones y un enlace nullable desde trabajos; revertirlas elimina esas tablas. Conservar un respaldo si se necesita el historial. No retirar ni regenerar claves privadas como método de reversión.
