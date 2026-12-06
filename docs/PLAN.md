# Plan de implementación

## Criterios del proyecto

- Una aplicación Django modular y un proceso independiente para tareas largas.
- Instalación aislada en `.venv` con dependencias fijadas en `uv.lock`.
- Interfaz propia de Codefy, con HTML accesible y mejoras progresivas mediante HTMX.
- Una organización puede tener varios proyectos; cada proyecto se vincula a su tienda autorizada.
- Tokens protegidos en el servidor; permisos por organización y proyecto en cada consulta.
- Auditorías acotadas, cancelables y con evidencias verificables.
- Un cambio validado se guarda en un commit y se sube al repositorio autorizado.

## Avance guardado

- [x] Repositorio inicializado y conectado a GitHub.
- [x] Entorno aislado, dependencias fijadas y primera página Django.
- [x] Configuración local privada y migraciones SQLite.
- [x] Fase 2 cerrada: preparación y comprobaciones reutilizables, copia limpia y pruebas verificadas.
- [x] Pruebas de configuración y comprobaciones HTTP locales.
- [x] Inventario de fase 1: 28 capacidades, aceptación, proveedores y cobertura estática documentada.
- [x] Fase 3: PostgreSQL privado, rol y base de pruebas propios, migraciones y copia restaurada verificados.
- [x] Fase 4: cuentas, organizaciones, invitaciones y permisos por proyecto verificados.
- [x] Fase 5: panel Codefy, filtros y navegación progresiva verificados.
- [x] Fase 6: conexión segura y asignaciones de tiendas autorizadas.
- [x] Fase 7: catálogo paginado de productos y categorías con campos SEO.
- [x] Fase 8: cola PostgreSQL, trabajador separado, límites, cancelación e historial verificados.
- [x] Fase 9: rastreo acotado, robots, sitemaps, HTTP, redirecciones y protección de destinos.
- [x] Fase 10: diagnóstico de capturas, hallazgos con evidencia, comparación acotada con catálogo y reanálisis sin red.
- [x] Fase 11: inventario JSON-LD/microdata, relaciones y comprobaciones locales separadas, con vocabulario identificado.
- [x] Fase 12: conexión OAuth, propiedades, rendimiento, comparación, CSV e inspección de URLs implementados y probados con Google simulado; conexión real requiere configurar credenciales y consentimiento.
- [x] Fase 13: reportes privados Codefy HTML/PDF, comparación de evidencia compatible e historial; PDF medido y verificado.
- [x] Fase 14, alcance sin gasto: datos propios, palabras/GSC, muestras, asistente local, MCP de lectura, vistas compartidas y GA4 preparado y probado sin cuenta real.
- [ ] Consultas externas de pago, presupuestos contratados y programaciones: fuera del alcance sin gasto acordado.
- [x] Fase 15, alcance local: rendimiento, pruebas de estabilidad y respaldos con recuperación comprobada. Despliegue excluido del alcance actual.

## Etapas

1. **Alcance e inventario.** Enumerar las funciones que se trasladarán de OpenSEO, sus proveedores externos y sus criterios de aceptación. El alcance detallado está en [fase 1](fase-1/README.md): 28 capacidades con criterios de aceptación y referencias. La inspección es estática y no certifica paridad funcional.
2. **Base del proyecto.** Completada para el prototipo SQLite: entorno, dependencias fijadas, secretos y arranque verificados. Incluye comandos reutilizables y prueba desde una copia limpia; ver [fase 2](fase-2/README.md). PostgreSQL corresponde a la fase 3.
3. **PostgreSQL.** Completada en la instancia privada del proyecto: base, credenciales, migraciones, pruebas y restauración de comprobación. La instancia compartida del sistema se conserva; ver [fase 3](fase-3/README.md). SQLite sigue disponible como perfil explícito de prototipo.
4. **Identidad y permisos.** Completada: usuarios, organizaciones, proyectos, roles e invitaciones; aislamiento comprobado con pruebas negativas. Ver [fase 4](fase-4/README.md).
5. **Panel Codefy.** Completada la base de navegación, formularios y filtros con HTML y HTMX; comprobación de escritorio, móvil y funcionamiento sin JavaScript. Ver [fase 5](fase-5/README.md).
6. **Clustok y Tiendanube.** Implementada: asignación exclusiva por organización, verificación, cifrado y desconexión; contratos probados y lectura real acotada. La configuración de la credencial y la asignación de tiendas se hacen explícitamente. Ver [fase 6](fase-6/README.md).
7. **Catálogo SEO.** Implementada la consulta de productos y categorías paginados y sus campos SEO localizados, de solo lectura. Ver [fase 7](fase-7/README.md). La comparación con el HTML publicado requiere el rastreador y el diagnóstico de las fases 9 y 10; no se incluye en esta entrega.
8. **Trabajos de auditoría.** Implementados: cola persistente en PostgreSQL, un trabajador separado, límites, progreso, cancelación, historial y prevención de duplicados. Primer trabajo: lectura acotada del catálogo, sin rastreo ni diagnóstico HTML todavía. Ver [fase 8](fase-8/README.md).
9. **Rastreador.** Implementado como segundo tipo de trabajo: Scrapy en subproceso, recorrido HTTPS acotado al hostname del proyecto, robots, sitemaps, HTTP, redirecciones y referencias internas, con validación de destinos y detención ante 403/429. Ver alcance y pruebas en [fase 9](fase-9/README.md).
10. **Diagnóstico SEO.** Implementado sobre capturas: títulos, descripciones, encabezados, canonicals, directivas robots, imágenes, enlaces, paginación, inventario hreflang y duplicados con contexto. Hallazgos con prioridad y evidencia; comparación acotada de PDP con catálogo y nuevos diagnósticos sin descargar otra vez. Ver límites y pruebas en [fase 10](fase-10/README.md).
11. **Datos estructurados.** Implementados inventario JSON-LD/microdata y relaciones por identidad, comprobaciones locales de vocabulario/coherencia y perfiles básicos de Google separados de pruebas externas. Sin generación ni publicación de marcado. Ver alcance y límites de la lectura en [fase 11](fase-11/README.md).
12. **Search Console.** Implementados OAuth de solo lectura por proyecto, selección de propiedades, rendimiento e historial, comparación de períodos, CSV e inspección de la versión conocida por Google. Ver [fase 12](fase-12/README.md); las pruebas simuladas no acreditan una cuenta real, que exige configuración OAuth y consentimiento.
13. **Reportes.** Implementados HTML Codefy autocontenido y PDF con WeasyPrint 70.0, cola, historial, comparación de muestras compatibles y trazabilidad. La desaparición de una observación no se declara corrección verificada; la aplicación no registra intervenciones sobre tiendas. Ver alcance, mediciones y límites en [fase 13](fase-13/README.md).
14. **Funciones ampliadas y agentes.** Implementado el [alcance sin gasto](fase-14/README.md): contexto, palabras y observaciones GSC, muestras propias de backlinks/local/IA, asistente por reglas, MCP stdio de lectura, publicación de selecciones e IndexNow limitado a preparación. GA4 cuenta con OAuth/lectura implementados y probados con proveedor simulado. Las consultas de investigación, SERP, backlinks externos, modelos y mapas de pago no están implementadas/activadas; se requiere una decisión posterior de proveedor y presupuesto.
15. **Rendimiento y recuperación local.** Completados medición acotada de memoria, tiempos, consultas y HTTP concurrente; optimización de consultas; respaldo con snapshot consistente y configuración privada; recuperación temporal de datos y claves; reinicio del trabajador comprobado. Ver [fase 15](fase-15/README.md). No se prepara ni ejecuta despliegue en el alcance actual.

## Dependencias por incorporar

- Base: Django 5.2 LTS, Psycopg 3, HTTPX y Cryptography.
- Panel: copia local y versionada de HTMX, con su licencia.
- Rastreo: Scrapy 2.20.0 y sus dependencias incorporados y fijados en fase 9.
- Navegador: Playwright para Python únicamente cuando se necesite render o QA visual.
- Agentes: SDK MCP 1.30.0 fijado en fase 14; se carga en el proceso stdio al solicitarlo, no al abrir la web.
- Cola: tablas Django y bloqueo de sesión PostgreSQL; implementada en fase 8 sin servicios ni paquetes adicionales.
- Reportes PDF: WeasyPrint 70.0 incorporado y fijado en fase 13, con Pango/bibliotecas nativas ya presentes y proceso limitado. No requiere navegador en ejecución; revisar requisitos del sistema al instalar en otro equipo.

## Primera entrega funcional

Los pasos 1 a 7 permitirán iniciar sesión, elegir una tienda y consultar su catálogo. Las funciones todavía no implementadas se mostrarán como tales, sin métricas simuladas ni botones que aparenten realizar operaciones.

## Verificación por etapa

Ejecutar pruebas proporcionales, comprobar aislamiento y secretos, revisar el diff y registrar el resultado real. El arranque local debe permanecer apagado durante las comprobaciones pesadas; no lanzar auditorías o navegadores al instalar dependencias. El presupuesto de memoria se establecerá con mediciones, no con promesas.
