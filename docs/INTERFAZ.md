# Interfaz de Codefy SEO

La interfaz toma como referencia la estructura visual de OpenSEO: navegación lateral, herramientas agrupadas por proyecto, títulos compactos y paneles de datos. Conserva el logo y las fuentes locales de Codefy. Los iconos SVG son propios; no se incorporó código ni dependencias de la interfaz de OpenSEO.

## Comportamiento

- La navegación se construye desde el proyecto que la vista ya autorizó, sin consultar otras organizaciones ni añadir lecturas de proveedores. La herramienta actual se identifica con `aria-current`.
- Los accesos del operador se muestran únicamente al superusuario. Las rutas conservan sus comprobaciones de permisos en el servidor.
- Los indicadores del panel usan datos reales del contexto. No se añadieron puntuaciones SEO, gráficas, crecimiento ni datos de ejemplo a la base activa.
- El filtro progresivo actualiza tanto los proyectos como su contador mediante HTMX. Sin JavaScript sigue funcionando con navegación normal.
- El tema oscuro es el predeterminado. El botón permite cambiar al tema claro y guarda únicamente esa preferencia en `localStorage`; el uso de almacenamiento es opcional y no contiene credenciales.
- El menú móvil usa `details` nativo. Se puede abrir con teclado, cerrar con Escape y navegar sin JavaScript. En escritorio permanece abierto. Los controles conservan foco visible y enlace para saltar al contenido.
- Los formularios, sus nombres de campo, CSRF, destinos y acciones se conservan. La configuración de acceso del proyecto queda dentro de un desplegable nativo.
- Los reportes autocontenidos y PDF conservan su diseño independiente: el tema de la aplicación no modifica documentos ya generados.

Se rediseñaron el marco común, acceso, portada, proyectos, organizaciones, vista general y trabajos. El resto de las herramientas reutiliza la nueva navegación, colores, tablas, formularios y componentes comunes.

## Comprobación del 6 de diciembre de 2026

La suite completa descubre 247 pruebas: 246 aprobadas y la medición de capacidad opcional omitida. Se conserva el presupuesto de consultas del diagnóstico y proyecto; no se hicieron afirmaciones nuevas de rendimiento por el cambio visual.

La revisión de navegador usa una base PostgreSQL temporal, credenciales generadas para esa sesión y datos sintéticos. Comprobó inicio de sesión, filtro progresivo y contador, navegación activa, persistencia del tema, siete pantallas de herramientas y organizaciones a 320, 390, 768 y 1440 píxeles, ausencia de desbordamiento exterior, menú móvil, Escape, enlace de salto y acceso/filtro sin JavaScript. No hubo errores JavaScript ni respuestas 5xx. Las tablas pueden desplazarse dentro de su contenedor en móvil.

Las capturas de ambos temas y escritorio/móvil se inspeccionaron visualmente. Los datos sintéticos se eliminaron junto con la base temporal. El informe local queda en `.logs/design-browser.json` y las capturas en `.logs/design-*.png`, fuera de Git. Esto no constituye una certificación de accesibilidad ni una auditoría de todas las combinaciones posibles de contenido.

Fuentes: captura del README y código local de [OpenSEO](https://github.com/every-app/open-seo); Context7 `/django/django`, documentación 5.2.18 compatible con la rama 5.2, e instalación Django 5.2.20 para etiquetas de inclusión con contexto. Skill local `web-design-guidelines` para jerarquía, foco, formularios y comportamiento adaptable.

No hay migraciones ni paquetes nuevos. Para revertir, revertir el commit de interfaz y reiniciar la web; no es necesario alterar datos de tiendas, usuarios o conexiones.
