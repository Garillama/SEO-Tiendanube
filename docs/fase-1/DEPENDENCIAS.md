# Fuentes de datos, dependencias e instalaciones

Este mapa diferencia lo identificado en el código de referencia de lo que la aplicación Django ya tiene. Los contratos externos deberán consultarse en documentación oficial vigente al implementar cada adaptador; esta fase no ha ejecutado proveedores ni validado nuevas cuentas.

## Proveedores por capacidad

| Fuente o proveedor | Capacidad prevista | Evidencia inspeccionada | Condición antes de activarla |
| --- | --- | --- | --- |
| Tiendanube | Identidad de tienda, productos y categorías; campos SEO de lectura | Servicios locales `tiendanube`, cliente y funciones de servidor | Token de una instalación autorizada, identidad de tienda comprobada y alcance de lectura verificado; contrato a revalidar en fase 6 |
| Clustok | Acceso del servidor a tiendas autorizadas | `ClustokClient.ts` y contrato conservado en la documentación del fork | Clave privada del vault y asignación explícita de tiendas a organizaciones; no entregar el vault global a cada administrador |
| HTML del storefront | Contenido publicado, etiquetas, enlaces, robots y sitemaps | `page-analyzer.ts`, motor de auditoría y catálogo de issues | URLs autorizadas, políticas de rastreo, límites y validación de destinos |
| Google Search Console | Propiedades, rendimiento e inspección de URLs | Módulos `google`, `gsc` y herramientas MCP correspondientes | OAuth propio, consentimiento y propiedad autorizada; comprobar API, permisos, cuotas y periodos disponibles |
| Google Analytics 4 | Analítica orgánica, páginas, eventos y comercio | Módulo `ga4` y sus herramientas | Propiedad seleccionada con permiso y medición existente; definir correspondencia de periodos con GSC |
| DataForSEO | Palabras clave, SERP, dominios, backlinks, posiciones, datos locales y determinadas consultas IA; también una ruta Lighthouse en el origen | `src/server/lib/dataforseo/client.ts` y sus consumidores | Cuenta y credenciales propias, contrato por endpoint, presupuesto y control de cuota; no hay credenciales configuradas en Django |
| treg | Ruta alternativa a ciertas capacidades DataForSEO en el origen | `src/server/lib/dataforseo/treg.ts` | Comprobar compatibilidad por endpoint; no asumir paridad ni hacer failover silencioso |
| Ubersuggest | Candidato para investigación SEO solicitado durante la conversación | No existe adaptador en los archivos del origen revisados | Verificar qué capacidades, autenticación y uso admite su integración oficial; decidir por capacidad antes de sustituir otra fuente |
| OpenRouter | Modelo para el asistente del panel y tareas que lo utilicen | `src/server/lib/openrouter.ts` y `SamChatAgent.ts` | Cuenta, modelo y presupuesto; separar generación de texto de hechos observados y permisos de herramientas |
| Google Maps | Visualización de áreas locales en el origen | `GoogleMapsService.ts`, funciones y módulo local | Clave, condiciones y presupuesto si se conserva ese proveedor; distinguir el mapa visual del proveedor de posiciones |
| IndexNow | Avisar de URLs al servicio compatible cuando se pruebe el dominio | Módulo `indexnow` | Posibilidad real de alojar la clave en la tienda y validación de su contenido; no se presupone resuelta en Tiendanube |
| Cloudflare Browser Rendering y Context.dev | Rutas de render en el proyecto original | `src/server/lib/audit/rendered-page.ts` | Son referencias de ejecución, no dependencias obligatorias del nuevo producto; decidir si un servicio remoto aporta algo frente al trabajador previsto |
| Lighthouse / mediciones de rendimiento | Resultados por dispositivo y muestra | `lighthouse.ts` y exportaciones | Elegir ejecución y fuente en fase 15, con perfiles comparables; no inventar un contrato de PageSpeed ni una API de datos de campo |

Una clave de DataForSEO, OpenRouter o Google no se obtiene del token de Tiendanube. La conexión de Clustok tampoco proporciona derechos sobre todas las propiedades de Google de un cliente.

## Dependencias de software

| Componente | Estado actual en este repositorio | Instalación o decisión prevista |
| --- | --- | --- |
| Python y uv | Entorno local preparado con Python 3.12 | Mantener versión compatible y documentar la reproducción |
| Django, Psycopg, HTTPX y Cryptography | Declarados en `pyproject.toml`, fijados en `uv.lock` e instalados en `.venv` | Reutilizar la base; revisar documentación compatible al implementar sus APIs |
| PostgreSQL | Configuración preparada; acceso de aplicación y migraciones no validados en ese servidor | Base y rol exclusivos, prueba de conexión, migraciones y respaldo en fase 3 |
| HTMX | Previsto, todavía no añadido | Incorporar una copia local versionada y su licencia en fase 5; no requiere instalar un compilador de frontend para esa incorporación |
| Scrapy | No instalado en `.venv` | Añadir y fijar al implementar el rastreador en fase 9, después de definir límites y la interfaz del trabajador |
| Cola y trabajador | No implementados | Seleccionar el mecanismo persistente en fase 8; comenzar con un trabajador. No añadir Redis o Celery por adelantado |
| Playwright y navegador | No instalados como capacidad de este proyecto | Evaluar instalación y recursos en fase 15; la presencia de un navegador en el equipo no constituye una dependencia reproducible del repositorio |
| Exportación PDF | Sin herramienta seleccionada | Comparar fidelidad, memoria, fuentes y enlaces en fase 13; instalar únicamente la alternativa elegida |
| SDK MCP | No instalado | Elegir el SDK y el contrato Python al abordar F26 en fase 14 |
| Almacenamiento de evidencias y reportes | `var/` local excluido de Git | Definir persistencia, acceso privado, retención y copias antes de publicar |

## Reglas de instalación y ejecución

1. Instalar dependencias Python en `.venv`, actualizar el manifiesto y el lockfile, revisar diferencias y comprobar el resultado.
2. Preferir distribuciones precompiladas compatibles. Una dependencia que requiera compiladores, servicios del sistema o privilegios se evalúa al aparecer; no se modifica la máquina globalmente para resolverla sin revisar sus efectos.
3. No instalar herramientas del rastreador o del navegador mientras se ejecutan esas mismas tareas; mantener el trabajo en serie en este equipo.
4. No publicar `.env`, tokens, cabeceras de autenticación, respuestas completas del vault, bases locales ni datos privados en Git o en reportes.
5. Validar cada proveedor sin credenciales mediante fixtures y después con una lectura autorizada acotada. Distinguir ambas evidencias.
6. Los endpoints, versiones, scopes, cuotas y costes que aparezcan en la referencia no se tratan como vigentes indefinidamente. Reconsultar Context7 y documentación oficial cuando la implementación dependa de ellos.
