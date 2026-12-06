# Fase 11 · Inventario y comprobaciones locales de datos estructurados

El diagnóstico incorpora JSON-LD y microdata del HTML capturado antes de retirar los scripts de la extracción de texto. Las entidades, identidades, fuentes y relaciones quedan guardadas en el mismo diagnóstico y se muestran dentro de cada página. Se puede filtrar por **Datos estructurados** y volver a analizar capturas existentes sin consultar de nuevo la tienda.

## Uso

1. Actualizar el proyecto con `bash scripts/setup.sh` para aplicar la migración de la nueva categoría de hallazgos.
2. Iniciar PostgreSQL, la web y el trabajador según el README.
3. Ejecutar un rastreo o abrir uno terminado y elegir **Diagnosticar capturas guardadas**.
4. Abrir **Ver diagnóstico SEO**, filtrar por **Datos estructurados** y desplegar una página en **Páginas y señales extraídas**.
5. Dentro de la página se muestran los bloques, las cinco dimensiones de comprobación, los perfiles de producto evaluados y las entidades con sus relaciones.

Los diagnósticos históricos se conservan. Un diagnóstico anterior puede no incluir este inventario; para incorporarlo se crea otro trabajo sobre sus capturas originales, sin alterar el HTML guardado.

## Inventario, identidad y relaciones

- Bloques `application/ld+json` con formato, índice, ruta del elemento en el HTML y SHA-256 del contenido.
- Objetos, arrays, `@graph`, referencias `@id`, nodos anidados y estructuras comunes `@list`, `@set` y `@value`.
- Identidades explícitas compartidas se agrupan dentro de su grafo, conservando las procedencias. Una declaración complementaria en otro bloque no es un error por repetirse.
- Las identidades de grafos con nombre y los nodos anónimos de documentos distintos no se fusionan por accidente. Tampoco se igualan arbitrariamente IDs con diferencias de barra o fragmento.
- Las referencias a otras entidades conservan propiedad, origen, destino y si existe una definición en el grafo capturado. No resolver una referencia externa no demuestra que esté rota.
- Microdata con `itemscope`, `itemtype`, `itemid`, propiedades y scopes anidados. Se leen los valores de atributos habituales y se conservan relaciones Product → Offer.
- Se detectan indicadores RDFa, pero no se expande ni valida RDFa. `itemref`, contextos personalizados y algunas estructuras avanzadas se presentan como límites de lectura.

No se considera un error que una colección tenga varios Product ni que haya varios bloques. No se fusionan entidades solo por tener el mismo tipo o nombre. Se identifica un candidato principal por `WebPage.mainEntity`, URL/identidad o una coincidencia única de nombre y H1 en una ruta PDP; nunca simplemente por ser el primer Product.

## Cinco dimensiones separadas

| Dimensión | Comprobación implementada | Alcance que no se presume |
| --- | --- | --- |
| Sintaxis | Parseo JSON, ubicación de errores y detección independiente de claves repetidas | No demuestra expansión ni conformidad completa JSON-LD |
| Vocabulario | Tipos y propiedades frente a una copia local de Schema.org; herencia y comprobaciones concretas de valores/rangos | No valida todos los dominios, rangos o significados del modelo |
| Coherencia | Identidad y nombre principal frente al HTML; posibles precios contradictorios de una misma identidad de oferta | No certifica contenido visible, precio real, stock, reseñas, envíos o devoluciones |
| Google | Subconjunto documentado de requisitos de producto, aplicado cuando se identifica una entidad principal y la lectura lo permite | No acredita elegibilidad, calidad ni todas las condiciones de la experiencia |
| Resultado externo | Se registra que Rich Results Test y Search Console no fueron ejecutados | No se inventan resultados de herramientas ni apariciones en Google |

Las observaciones directas y las que requieren comprobación adicional siguen los niveles de evidencia de la fase 10. Las desviaciones de vocabulario, los requisitos de un perfil de Google y la sintaxis JSON son problemas distintos. Un `brand` poco específico no se etiqueta como JSON inválido.

## Comprobaciones concretas

- JSON no interpretable, claves duplicadas, límites de lectura y tipos o propiedades no encontrados en la copia local.
- Valores `brand` con tipo de objeto inesperado, disponibilidad declarada no reconocida como ItemAvailability y rangos AggregateOffer invertidos.
- Precios declarados distintos bajo la misma identidad de Offer, conservando el contexto y solicitando revisión. No se elige automáticamente uno.
- Perfil de **fragmentos de producto**: nombre y alternativa offers/review/aggregateRating; precio básico de Offer o lowPrice/moneda de AggregateOffer cuando procede.
- Perfil de **fichas de comerciantes**: nombre, imagen, Offer y precio/moneda básicos. AggregateOffer no sustituye al Offer de esta experiencia.
- El precio cero se diferencia entre fragmentos y fichas de comerciantes. Las cadenas numéricas no son errores por estar entre comillas.
- Un precio activo explícito en Offer prevalece en la comprobación sobre priceSpecification. Precios complejos o referencias no resueltas quedan para revisión; no se escoge una tarifa de miembro o un precio tachado como si fuera el activo.
- La moneda se comprueba por formato de tres letras, sin afirmar que se validó todo ISO 4217.
- En ProductGroup se conserva el grupo y sus variantes; se revisan el nombre y la lista de Google para variesBy cuando se declara. La arquitectura de variantes, sus identificadores y URLs requieren revisión adicional; no se exige ProductGroup a todos los productos.
- No se presupone que Google soporte automáticamente todo subtipo de Product. Una CollectionPage no obtiene comprobaciones individuales de ficha para cada tarjeta.

No se generan reseñas, ratings, políticas, fechas, precios, monedas, GTIN ni disponibilidad. No se escribe marcado en tiendas, no se añade otro formato encima del existente y no se sustituye el marcado de una aplicación externa.

## Lectura limitada y seguridad

El motor no descarga contextos JSON-LD ni sigue referencias externas. Los contextos comunes de Schema.org y algunos contextos inline sencillos se reconocen localmente; no se implementa un expansor JSON-LD general. Los prefijos no vinculados no adquieren significado de Schema.org por su apariencia.

Límites por captura: 20 bloques JSON-LD, 256 KiB por bloque, 512 KiB de JSON acumulado, profundidad de 32 niveles, hasta 5,000 valores recorridos y 200 entidades. Los inventarios de relaciones y las vistas de atributos se acotan. Alcanzar un límite se informa como lectura parcial; no se declara JSON inválido solo por agotar recursos. Las constantes NaN/Infinity no se aceptan como JSON; un número válido que excede la representación local se distingue como límite de lectura.

Los bloques con claves duplicadas no se interpretan tomando silenciosamente la última aparición. Si hay lectura incompleta, errores o estructuras no soportadas que impiden completar el inventario, no se aplican comprobaciones de propiedades ausentes como si la lectura fuera completa. Los contextos no interpretados tampoco reciben una validación de vocabulario fingida.

El HTML, los scripts y los valores se tratan como datos inertes. Los resultados se escapan en el panel y no se insertan como HTML ejecutable. Los permisos, el aislamiento por proyecto, CSRF, la cola y la cancelación de fases anteriores se mantienen. Abrir el panel no ejecuta análisis ni valida en servicios externos.

No encontrar JSON-LD o microdata en el HTML inicial no prueba su ausencia en el DOM renderizado. También pueden existir RDFa o fuentes fuera del alcance. No se afirma que un campo válido localmente genere resultados enriquecidos.

## Copia local de Schema.org

Se incorporó un índice derivado de 110,304 bytes: 939 clases, 1,538 propiedades y 546 miembros del vocabulario, con herencia y rangos declarados. Se capturó del archivo oficial el **6 de diciembre de 2026** y se carga con verificación SHA-256, sin actualización automática.

- Fuente: https://schema.org/version/latest/schemaorg-current-https.jsonld
- SHA-256 de fuente: `0a4b8c4c910fc831ec8695196510973390906a5ee34dc6b862dfec4d21a12f74`.
- Metadatos: `diagnostics/data/schemaorg-index.meta.json`.
- Atribución y licencia CC BY-SA 3.0 del índice: `diagnostics/data/NOTICE-SCHEMAORG.md`.

El endpoint capturado no identifica una edición en su payload; se conserva fecha y huella sin inventar un número oficial de release. El índice se construye con `scripts/build_schema_vocabulary.py` desde un archivo local suministrado por el mantenedor. La captura pública original se conserva solo en la evidencia local, excluida de Git; el índice derivado y su procedencia sí se versionan. No se añade una dependencia con la carpeta del agente ni con código de temas de clientes.

## Verificación

La suite completa pasa **151 pruebas en PostgreSQL**. Los casos nuevos cubren JSON-LD y microdata, relaciones Product/Offer/Organization/WebPage/BreadcrumbList, referencias entre bloques, IDs complementarios, grafos con nombre, identidades distintas, errores JSON, claves repetidas, NaN, límites, contextos externos sin red, prefijos no vinculados, precios, AggregateOffer, ProductGroup, productos relacionados, colecciones, ausencia de marcado y separación de las dimensiones de validación.

La prueba de navegador utilizó web, trabajador y Scrapy separados, transporte simulado y una base temporal eliminada al terminar. Pasó filtro por Datos estructurados, tabla de dimensiones, perfiles de Google, relaciones anidadas por entidad, evidencia, móvil a 320/390 píxeles y consulta sin JavaScript. El reanálisis conservó sus hallazgos y no inició otro rastreador. Sin errores JavaScript ni desbordamiento exterior. No se hizo una validación de Google ni una certificación completa de accesibilidad.

No se analizaron tiendas reales, no se crearon cuentas o demostraciones en la base principal y no se modificó ninguna tienda. Se mantuvieron las dependencias de la fase 10; esta entrega no instala paquetes, navegadores o servicios nuevos.

## Fuentes y reproducción

Motor HTML `seo-html-2.1`; lector estructurado `schema-local-1.0`. Fuentes consultadas el 6 de diciembre de 2026:

- [Modelo Schema.org](https://schema.org/docs/datamodel.html), [definiciones para desarrolladores](https://schema.org/docs/developers.html) y [licencia](https://schema.org/docs/terms.html).
- [JSON-LD 1.1](https://www.w3.org/TR/json-ld11/) y [microdata HTML](https://html.spec.whatwg.org/multipage/microdata.html).
- [Fragmentos de producto](https://developers.google.com/search/docs/appearance/structured-data/product-snippet?hl=es), [fichas de comerciantes](https://developers.google.com/search/docs/appearance/structured-data/merchant-listing?hl=es), [variantes](https://developers.google.com/search/docs/appearance/structured-data/product-variants?hl=es) y [políticas generales](https://developers.google.com/search/docs/appearance/structured-data/sd-policies?hl=es).
- [JSON en Python 3.12](https://docs.python.org/3.12/library/json.html) y [traversal lxml](https://lxml.de/tutorial.html), consultados mediante Context7 y contrastados con Python 3.12.3 y lxml 6.2.1 locales. Context7 sirvió Python 3.12.16 y la documentación actual de lxml al no haber un índice exacto de 6.2; los métodos utilizados se probaron localmente.

`bash scripts/check.sh` comprueba el proyecto y su suite. Para volver a generar un índice desde una nueva captura oficial, el mantenedor debe revisar procedencia/licencia y ejecutar el constructor con `--captured-on`, comparar el diff y repetir las pruebas. No se refresca desde contenido suministrado por una tienda.

Para revertir, detener el trabajador, respaldar la base y revertir el commit. La migración 0005 cambia las opciones de una categoría, sin borrar capturas ni diagnósticos anteriores. Los hechos de un diagnóstico nuevo incluyen el inventario estructurado, mientras que los anteriores conservan su versión original.
