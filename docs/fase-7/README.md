# Fase 7 · Catálogo SEO de lectura

Los proyectos conectados permiten consultar productos y categorías desde su ficha. Cada consulta obtiene una página de 30 elementos; los enlaces anterior y siguiente siguen la paginación validada del proveedor. No se descarga todo el catálogo al abrir la pantalla.

## Datos y alcance

- Nombre, slug, identificador, visibilidad y metatítulo/metadescripción guardados, con selección del idioma de la tienda.
- La vista distingue un campo vacío de otro que la API no devolvió. No interpreta ninguno como un error SEO confirmado: el HTML publicado puede usar valores automáticos.
- El total se muestra solo si lo informa el proveedor. Un fallo de consulta presenta un aviso, sin convertirlo en un catálogo vacío.
- La búsqueda filtra nombres y slugs de los elementos de la página consultada. No es una búsqueda global del catálogo.
- Formularios y paginación funcionan con GET; HTMX actualiza el bloque sin recargar la página. Al cambiar de página también se actualiza el campo de paginación.
- La tabla permite desplazamiento horizontal en pantallas estrechas, conservando sus encabezados y relaciones semánticas.

Esta fase consulta el catálogo; no modifica productos, categorías, precios ni metadatos. La comparación automática con el HTML publicado necesita el rastreador y el diagnóstico de las fases 9 y 10. Tampoco realiza una auditoría de indexación.

## Acceso y protección

La consulta requiere acceso al proyecto y una conexión verificada para su organización y dominio actual. Los parámetros se validan antes de consultar al proveedor. Se mantienen los límites de tamaño y tiempo, los orígenes fijos y la detención ante 401, 403 o 429 de la fase 6. Los enlaces de paginación se validan por esquema, dominio, tienda, recurso y dirección; únicamente se utiliza su número de página.

Los datos externos se escapan al generar HTML. Las respuestas autenticadas no se almacenan en cachés compartidas y el token no se presenta en el panel.

## Verificación

La entrega pasa 53 pruebas en PostgreSQL, incluidas localización, paginación, enlaces no admitidos, parámetros inválidos, aislamiento entre organizaciones, escape de HTML, errores de proveedor y actualización del formulario en las respuestas parciales.

La revisión de navegador utilizó un proveedor simulado y una base temporal eliminada al terminar. Verificó tabla, búsqueda, categorías, paginación, aviso de límite de consultas y ausencia de desbordamiento exterior a 320 y 390 píxeles, sin errores JavaScript. No es una certificación completa de accesibilidad.

Por separado, una lectura real acotada verificó dos páginas de productos: 30 elementos por página, con identificadores distintos entre ambas; también verificó una página de 30 categorías. No se importaron cuentas ni conexiones a la base principal y no se escribieron datos en Tiendanube. La credencial se utilizó solo en memoria y los resultados privados quedan excluidos de Git.

Para configurar la primera tienda, seguir [la fase 6](../fase-6/README.md). Las pruebas no sustituyen esa configuración explícita.
