# Inventario funcional y aceptación

Este inventario describe el alcance que se implementará. La evidencia es lectura de código; no demuestra que cada función haya sido ejecutada o probada en OpenSEO. En la aplicación Django solo está preparada la base descrita en README.

Las entregas A, B y C son dependencias de producto, no promesas de una fecha. El orden exacto está en ALCANCE.md y docs/PLAN.md. `inventario.json` conserva los mismos registros para facilitar su revisión.

## F01 · Usuarios, organizaciones y permisos

**Entrega A · Fases 4.**

**Alcance:** Identidad propia de la aplicación, roles y proyectos asignados.

**Aceptación:** Un usuario de otra organización y un miembro sin acceso reciben denegación al leer o modificar recursos; el administrador de una organización no obtiene acceso global al vault.

**Evidencia del origen:** `src/serverFunctions/organization.ts`, `src/serverFunctions/middleware.ts`, `src/server/features/projects/services/ProjectService.ts`.

## F02 · Gestión de proyectos

**Entrega A · Fases 4.**

**Alcance:** Crear, editar, archivar, restaurar y eliminar proyectos de forma autorizada.

**Aceptación:** Cambiar de proyecto cambia el conjunto de datos visible; archivar oculta el proyecto y su conexión; la eliminación exige confirmación y no afecta a otros proyectos.

**Evidencia del origen:** `src/serverFunctions/projects.ts`.

## F03 · Panel, bienvenida y configuración

**Entrega A · Fases 5.**

**Alcance:** Estado de conexiones y resumen del proyecto; ampliarlo conforme existan datos.

**Aceptación:** El panel distingue sin conexión, sin datos, cargando y error; no representa una métrica ausente como cero ni inicia consultas pagadas por abrir la página.

**Evidencia del origen:** `src/client/navigation/items.ts`, `src/serverFunctions/dashboard.ts`, `src/serverFunctions/onboarding.ts`.

## F04 · Gestión de conexiones y secretos

**Entrega A · Fases 4, 6.**

**Alcance:** Guardar y revocar conexiones de forma privada, con permisos definidos.

**Aceptación:** Los tokens no aparecen en HTML, respuestas al navegador, logs ni exportaciones; una desconexión impide nuevas consultas y queda registrada sin secretos.

**Evidencia del origen:** `src/server/features/google/GoogleAccountService.ts`, `src/serverFunctions/googleAccounts.ts`, `src/serverFunctions/config.ts`.

## F05 · Conectar Tiendanube mediante Clustok

**Entrega A · Fases 6.**

**Alcance:** Adaptar el conector local del fork a servicios Python; selección de tiendas autorizadas y validación antes de guardar.

**Aceptación:** La identidad y el dominio de la tienda coinciden; el operador solo asigna tiendas autorizadas; se comprueba la lectura del catálogo; un token rechazado no reemplaza la conexión válida.

**Evidencia del origen:** `src/serverFunctions/tiendanube.ts`, `src/server/features/tiendanube/ClustokClient.ts`, `src/server/features/tiendanube/TiendanubeService.ts`.

## F06 · Catálogo SEO de productos y categorías

**Entrega A · Fases 7.**

**Alcance:** Listado paginado, idioma principal, visibilidad, nombres, slugs y campos SEO; enlazar después con el HTML publicado.

**Aceptación:** Las páginas no repiten ni omiten elementos de la muestra controlada; campos vacíos se distinguen de valores automáticos; no se cambia precio, inventario, URL ni contenido comercial.

**Evidencia del origen:** `src/server/features/tiendanube/TiendanubeClient.ts`, `src/client/features/integrations/TiendanubeConnection.tsx`.

## F07 · Contexto y memoria del proyecto

**Entrega C · Fases 14.**

**Alcance:** Información del negocio, competidores, páginas clave y notas de investigación con procedencia.

**Aceptación:** El contexto se conserva por proyecto, identifica su origen y no convierte notas o respuestas de un modelo en datos comerciales verificados.

**Evidencia del origen:** `src/serverFunctions/projectContext.ts`, `src/server/mcp/tools/project-context.ts`.

## F08 · Trabajos e historial de auditoría

**Entrega B · Fases 8.**

**Alcance:** Cola persistente, progreso, cancelación, límites e historial fuera del proceso web.

**Aceptación:** Una solicitud duplicada no crea dos trabajos activos; cancelar detiene nuevas descargas; los límites se reflejan en el resultado y la interfaz permanece disponible.

**Evidencia del origen:** `src/serverFunctions/audit.ts`, `src/server/features/audit/services/AuditService.ts`, `src/server/workflows/SiteAuditWorkflow.ts`.

## F09 · Rastreo y diagnóstico SEO técnico

**Entrega B · Fases 9, 10.**

**Alcance:** HTTP, robots, sitemaps, redirecciones, enlaces, títulos, descripciones, encabezados, canonicals, hreflang, imágenes y duplicados.

**Aceptación:** Cada hallazgo guarda URL, fecha, evidencia y regla; las páginas deliberadamente alternativas o excluidas no se clasifican automáticamente como fallos; las pruebas cubren paginación y parámetros.

**Evidencia del origen:** `src/server/lib/audit/page-analyzer.ts`, `src/shared/audit-issues.ts`, `src/server/features/audit/services/AuditResultsService.ts`.

## F10 · Auditoría de datos estructurados

**Entrega B · Fases 11.**

**Alcance:** La extracción existe en el origen; ampliar con inventario de entidades, referencias y validaciones separadas.

**Aceptación:** Una muestra con Product, Organization y BreadcrumbList conserva sus relaciones; se distinguen sintaxis JSON, semántica Schema.org, requisitos de Google y evidencia de sus herramientas. No se afirma elegibilidad por analizar JSON.

**Evidencia del origen:** `src/server/lib/audit/page-analyzer.ts`, `src/server/lib/audit/types.ts`.

## F11 · Inspección con navegador

**Entrega C · Fases 15.**

**Alcance:** Render y capturas bajo demanda en un proceso limitado, después de disponer del rastreo HTML.

**Aceptación:** El navegador solo inicia al solicitar la tarea correspondiente; se limita su concurrencia y se cierra al terminar, cancelar o agotar presupuesto. Se comparan HTML recibido y renderizado sin ocultar diferencias.

**Evidencia del origen:** `src/server/lib/audit/rendered-page.ts`.

## F12 · Rendimiento y Lighthouse

**Entrega C · Fases 15.**

**Alcance:** Mediciones separadas por URL, dispositivo y perfil; escoger proveedor y ejecución al implementar.

**Aceptación:** Se guardan perfil, fecha, resultado y muestra; no se presenta TBT como INP ni una prueba de laboratorio como datos de campo; una medición ausente se informa como no realizada.

**Evidencia del origen:** `src/serverFunctions/lighthouse.ts`, `src/server/lib/audit/lighthouse.ts`.

## F13 · Google Search Console

**Entrega B · Fases 12.**

**Alcance:** OAuth, selección de propiedades, consultas, páginas, comparaciones, exportación e inspección de URLs cuando esté disponible.

**Aceptación:** El usuario solo ve propiedades autorizadas; las fechas y filtros viajan con los datos; revocar impide consultas; se separa indexación observada de indexabilidad técnica y no se promete indexación.

**Evidencia del origen:** `src/serverFunctions/gsc.ts`, `src/serverFunctions/searchPerformance.ts`, `src/server/mcp/tools/search-console-tools.ts`.

## F14 · Google Analytics 4 y oportunidades

**Entrega C · Fases 14.**

**Alcance:** Propiedades, tráfico orgánico, páginas de entrada, eventos, comercio y oportunidades al combinar fuentes compatibles.

**Aceptación:** Los informes mantienen propiedad, periodo y filtros; errores de permisos o ausencia de eventos no se muestran como cero; no se mezclan mediciones de dos proyectos.

**Evidencia del origen:** `src/serverFunctions/ga4.ts`, `src/server/mcp/tools/google-analytics-tools.ts`, `src/server/features/ga4/services/SearchOpportunityService.ts`.

## F15 · Reportes y plantillas

**Entrega B · Fases 13.**

**Alcance:** Reportes Codefy en HTML, plantillas, historial, comparación y exportación PDF tras evaluar el exportador.

**Aceptación:** Un reporte identifica fuentes y fecha; sus cifras son trazables; la versión para cliente mantiene las preferencias Codefy y comunica límites materiales sin procesos internos; el PDF conserva contenido y enlaces.

**Evidencia del origen:** `src/serverFunctions/reports.ts`, `src/serverFunctions/reportTemplates.ts`, `src/server/mcp/tools/report-tools.ts`, `src/server/mcp/tools/report-template-tools.ts`.

## F16 · Enlaces compartidos y embeds

**Entrega C · Fases 14.**

**Alcance:** Publicación opcional de un subconjunto explícito de datos, con revocación y vista de lectura.

**Aceptación:** Desactivar un enlace impide accesos posteriores; no publica el catálogo privado completo, credenciales o datos de otra organización; compartir requiere una acción explícita.

**Evidencia del origen:** `src/server/features/embeds/EmbedService.ts`, `src/server/features/reports/shareAccess.ts`.

## F17 · Investigación de palabras clave

**Entrega C · Fases 14.**

**Alcance:** Sugerencias, métricas y análisis SERP mediante un proveedor contratado y compatible.

**Aceptación:** Se conserva país, idioma, dispositivo, fuente y fecha; consultar algo ya disponible no duplica el cargo previsto; un proveedor no configurado produce un estado claro sin datos fabricados.

**Evidencia del origen:** `src/serverFunctions/keywords.ts`, `src/server/mcp/tools/research-keywords.ts`, `src/server/lib/dataforseo/client.ts`.

## F18 · Palabras guardadas y etiquetas

**Entrega C · Fases 14.**

**Alcance:** Listas, etiquetas, filtros, actualización de métricas y exportación por proyecto.

**Aceptación:** Guardar no duplica la palabra y su mercado; etiquetas y exportaciones respetan el proyecto y el filtro seleccionado; actualizar métricas tiene un coste y alcance visibles.

**Evidencia del origen:** `src/serverFunctions/keywords.ts`, `src/server/mcp/tools/list-saved-keywords.ts`.

## F19 · Dominio, competidores y SERP

**Entrega C · Fases 14.**

**Alcance:** Visión del dominio, páginas, palabras posicionadas, competidores y resultados por mercado.

**Aceptación:** Las consultas distinguen dominio, subdominio, carpeta y URL según lo soportado por el proveedor; se informa el alcance real y se conserva el mercado de cada resultado.

**Evidencia del origen:** `src/serverFunctions/domain.ts`, `src/server/mcp/tools/get-serp-results.ts`, `src/server/mcp/tools/dataforseo-research-tools.ts`.

## F20 · Backlinks

**Entrega C · Fases 14.**

**Alcance:** Resumen, enlaces, dominios de referencia, páginas destino y filtros.

**Aceptación:** Las tablas y exportaciones coinciden bajo el mismo filtro y fuente; los datos de terceros no se presentan como un inventario exhaustivo de todos los enlaces de Internet.

**Evidencia del origen:** `src/serverFunctions/backlinks.ts`, `src/server/mcp/tools/get-backlinks-profile.ts`.

## F21 · Seguimiento de posiciones

**Entrega C · Fases 14.**

**Alcance:** Trackers por mercado, listas, favoritos, estimaciones, ejecuciones e historial.

**Aceptación:** La programación no duplica ejecuciones; historial y cambios usan mercado y dispositivo comparables; no encontrar una palabra es un resultado distinto de un error del proveedor.

**Evidencia del origen:** `src/serverFunctions/rank-tracking.ts`, `src/server/mcp/tools/estimate-rank-tracker-cost.ts`.

## F22 · SEO local

**Entrega C · Fases 14.**

**Alcance:** Búsqueda de negocios, áreas, palabras locales, cuadrícula de posiciones e historial.

**Aceptación:** Una ejecución conserva negocio, coordenadas, área y mercado; la visualización no activa nuevas consultas de pago; fallos parciales permanecen visibles.

**Evidencia del origen:** `src/serverFunctions/local-seo.ts`, `src/serverFunctions/google-maps.ts`, `src/server/mcp/tools/local-seo-tools.ts`.

## F23 · Prompts y visibilidad en IA

**Entrega C · Fases 14.**

**Alcance:** Investigación de prompts, consultas exploratorias, trackers, menciones, respuestas, fuentes y tendencias.

**Aceptación:** Cada muestra conserva proveedor, consulta, mercado y fecha; los textos y citas del modelo se tratan como resultados observados, no como hechos verificados; un fallo no desaparece del historial.

**Evidencia del origen:** `src/serverFunctions/ai-visibility.ts`, `src/serverFunctions/ai-search.ts`, `src/server/mcp/tools/ai-visibility-tools.ts`.

## F24 · Consulta de marca en IA

**Entrega C · Fases 14.**

**Alcance:** Conservar la consulta específica de marca o dominio aunque no esté destacada en el menú principal.

**Aceptación:** La consulta identifica su fuente y alcance de marca; la comparación con competidores explica la muestra y no implica una cuota global del mercado.

**Evidencia del origen:** `src/routes/_app/p/$projectId/brand-lookup.tsx`, `src/server/features/ai-search/services/brandLookup.ts`.

## F25 · Asistente dentro del panel

**Entrega C · Fases 14.**

**Alcance:** Sesiones de conversación y herramientas del proyecto, después de establecer permisos y límites de operaciones.

**Aceptación:** El asistente no amplía sus permisos ni ejecuta escrituras comerciales por una respuesta del modelo; mantiene historial del proyecto y muestra costes o errores de sus herramientas.

**Evidencia del origen:** `src/serverFunctions/sam.ts`, `src/server/features/sam/SamChatAgent.ts`.

## F26 · MCP y acceso de agentes externos

**Entrega C · Fases 14.**

**Alcance:** Exponer capacidades seleccionadas de los mismos servicios de la interfaz; identidad, consentimiento y revocación.

**Aceptación:** Cada herramienta valida el usuario y el proyecto; no existe un endpoint global que entregue tokens; una conexión revocada falla y la primera versión ofrece solo las operaciones de lectura aprobadas.

**Evidencia del origen:** `src/server/mcp/server.ts`, `src/server/mcp/project-auth.ts`, `src/serverFunctions/mcp-connections.ts`.

## F27 · IndexNow

**Entrega C · Fases 14.**

**Alcance:** Preparación de clave, verificación de su publicación y envío explícito de URLs cuando la tienda pueda alojarla.

**Aceptación:** Antes de enviar se valida el archivo y su contenido en el dominio correcto; no se anuncia activación si Tiendanube no permite publicar esa prueba; el resultado no se interpreta como indexación garantizada.

**Evidencia del origen:** `src/serverFunctions/indexnow.ts`, `src/server/features/indexnow/services/IndexNowService.ts`.

## F28 · Proveedores, cuotas y control de consumo

**Entrega C · Fases 14, 15.**

**Alcance:** Adaptadores por capacidad, presupuestos y errores visibles; conservar trazabilidad de operaciones externas.

**Aceptación:** Un proveedor sin credenciales o cuota no se sustituye silenciosamente; el gasto requiere configuración y límites; los reintentos no duplican operaciones de pago ni el registro de consumo.

**Evidencia del origen:** `src/server/lib/dataforseo/client.ts`, `src/server/lib/dataforseo/treg.ts`, `src/server/lib/openrouter.ts`, `src/server/billing/subscription.ts`.

## Diferencias importantes con el origen

- F05 y F06 proceden del conector añadido en la carpeta local del fork, no del release base de OpenSEO. Su ejecución en Django aún no existe.
- En F10, el origen demuestra extracción de datos estructurados; la validación ampliada es un desarrollo nuevo.
- La exportación PDF de F15 es un requisito propio del nuevo producto; no se presume disponible en OpenSEO por la existencia de informes HTML.
- F24 se detectó por su ruta y servicio, aunque no figure en el menú principal.
- Los 86 registros estáticos de `registerOpenSeoTools` son una superficie a revisar por familias; no obligan a exponer 86 herramientas idénticas en la aplicación nueva.
- Las correcciones comerciales de metadatos, descripciones, imágenes o temas no pertenecen a la primera entrega de lectura. Se podrán definir como un módulo posterior con propuesta, revisión y reversión propias.
