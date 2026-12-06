# Fase 5 · Panel Codefy y navegación

Se incorporaron el logo original, las fuentes locales Geist e Instrument Serif, la paleta Codefy, navegación, formularios, tarjetas de proyectos y filtros por nombre y organización. Los activos se sirven localmente con sus licencias; no se incorporó un compilador de frontend.

HTMX 2.0.11 mejora el filtro y la paginación con fragmentos HTML. El formulario GET y los enlaces funcionan sin JavaScript. Las respuestas parciales y de historial tienen cabeceras Vary; una sesión caducada redirige a la página completa de acceso. Las respuestas autenticadas utilizan `private, no-store`.

Se comprobaron cuatro casos de filtros y sesión, además de revisar en un navegador real el acceso, el filtrado, el funcionamiento sin JavaScript, el enlace de salto por teclado y la ausencia de desbordamiento a 320 y 390 píxeles. Se guardaron capturas de escritorio y móvil en `.logs/`, fuera de Git. No se presenta esta comprobación como certificación de accesibilidad completa.

La prueba visual utilizó cuentas y proyectos sintéticos en una base temporal separada; el servidor y esa base se retiraron al terminar. La herramienta de navegador ya estaba disponible en el equipo y no es una dependencia de ejecución de la aplicación.

Los componentes de catálogo se incorporan en fases posteriores. No se muestran métricas SEO simuladas ni estados de conexión ficticios.
