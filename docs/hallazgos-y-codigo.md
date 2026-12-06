# Hallazgos, archivos candidatos y propuestas

El apartado **Hallazgos y código** relaciona evidencia de una auditoría SEO
guardada con una copia descargada mediante el CLI. El análisis es local y por
reglas: no consulta una tienda, no ejecuta un modelo ni modifica archivos.

## Recorrido

1. Abrir el diagnóstico SEO y pulsar **Relacionar hallazgos con la plantilla**,
   o abrir una copia descargada y pulsar **Relacionar esta copia con una auditoría**.
2. Seleccionar la auditoría y la copia. Solo aparecen fuentes terminadas del
   mismo proyecto y dominio, con hallazgos y archivos disponibles.
3. Pulsar **Buscar archivos relacionados**. El trabajo usa la cola PostgreSQL
   existente y admite cancelación desde su pantalla de estado.
4. Abrir el resultado: cada hallazgo conserva su recomendación, URL y vínculo
   a la auditoría. Los candidatos muestran ruta, línea, fragmento y una guía de
   revisión. Los hallazgos sin correspondencia permanecen visibles.
5. Un administrador o colaborador puede abrir **Preparar propuesta de código**,
   editar el contenido propuesto y explicar la corrección. El sistema conserva
   el original y prepara la comparación antes/después.
6. Revisar las diferencias, marcar esa versión como revisada o descartarla.
   Editar el código o la explicación crea otra revisión y retira la anterior.

El editor se inicia con el contenido original; no genera una reescritura
automática. La guía depende de la regla del hallazgo. La corrección concreta se
escribe o se pega antes de guardarla como propuesta. No se admiten propuestas
vacías o sin una modificación del archivo.

## Qué demuestra una coincidencia

Las coincidencias son léxicas, no un análisis completo de Twig ni un grafo de
ejecución. Se localizan títulos, descripciones, encabezados, imágenes, enlaces,
canonical, datos estructurados y señales de idioma. Para la regla de enlaces
con `{url}`, se busca el marcador literal en lugar de cualquier enlace.

El orden favorece plantillas HTML/Twig y rutas compatibles con el tipo de página;
no acredita que un archivo intervenga en esa URL. Una copia descargada puede
ser diferente de la plantilla publicada durante el rastreo. No se ejecutan
Twig, JavaScript, el renderer de Tiendanube ni validadores externos.

Los problemas de descarga, HTTP, robots y las diferencias de metadatos con el
catálogo no se asignan a archivos por suposición. Las guías de metadatos
distinguen las reglas del tema de datos que requieren el administrador/CMS.
El resultado no declara una causa confirmada, una corrección aplicada ni una
mejora de indexación, accesibilidad o rendimiento.

## Límites y procedencia

- Hasta 600 archivos y 16 MiB de texto analizado por trabajo.
- Hasta 300 hallazgos, ordenados por prioridad, y tres candidatos por hallazgo.
- El lector existente admite texto UTF-8 de hasta 512 KiB por archivo y rechaza
  archivos ocultos, rutas externas, enlaces simbólicos y binarios.
- Las omisiones, límites y cobertura parcial quedan guardados en el resultado.
- Se conservan la versión de las reglas (`source-links-1.0`), la auditoría, la
  copia, sus fechas, las huellas de evidencia y el SHA-256 del archivo candidato.
- El editor de propuestas admite 128 KiB y 5000 líneas por archivo. La vista de
  diferencias se acota a 200 000 caracteres y avisa si queda truncada. El límite
  local es de 100 propuestas por proyecto; no hay eliminación automática.

## Seguridad y revisión

Las fuentes y propuestas se consultan dentro de los permisos del proyecto. Los
miembros con lectura pueden consultar los resultados; crear o revisar propuestas
requiere administrar la organización o tener acceso de colaborador al proyecto.
Las operaciones de escritura en la aplicación usan POST y CSRF.

La evidencia se firma al encolar. El trabajador comprueba fuentes, dominio,
permisos y cancelación durante el recorrido, y vuelve a comprobar la evidencia
antes de completar el resultado. Cambiar la evidencia durante ese trabajo impide
dar la relación por lista.

Cada propuesta queda ligada a la evidencia y al hash del archivo. Antes de crear,
editar o revisar, se verifica que ambas fuentes sigan siendo compatibles. Las
revisiones usan el hash de la versión mostrada: una pestaña vieja no puede
aprobar una propuesta editada. Las decisiones conservan autor y fecha, y quedan
registradas en la actividad de la organización.

Marcar como revisada es una decisión sobre el texto propuesto. No aplica un
parche, no cambia la copia ni el repositorio de una tienda, no inicia watch y no
publica. No se ejecuta el código propuesto. Se requiere una comprobación de
renderizado y del resultado real para demostrar una corrección. Los datos y el
código no se añaden a reportes públicos o al MCP por esta función.

## Verificación

- Pruebas del motor y servicios en `tests/test_source_links.py`: procedencia,
  límites, coincidencias literales, permisos, CSRF, cambios de fuentes, revisión
  obsoleta, HTML escapado y conservación del original.
- Prueba de navegador con una base temporal y un trabajador real: formulario,
  cola, relación, propuesta, diferencias, revisión y retirada de revisión al
  editar. Pantallas comprobadas a 320, 390, 768 y 1440 píxeles, y lectura sin
  JavaScript. 22 comprobaciones aprobadas; archivo original sin cambios.
- La prueba de navegador utiliza contenido sintético. No acredita la causa de
  un hallazgo de una tienda ni la validez SEO de una propuesta.
- Suite completa: 312 pruebas ejecutadas, 311 aprobadas y una opcional omitida.
  Verificación final del módulo de origen y CLI: 42 pruebas aprobadas.
- Comprobación con fuentes reales ya guardadas de Damar: 339 archivos, 2 654 077
  bytes de texto y tres hallazgos revisados. Un hallazgo de descripción obtuvo
  tres archivos candidatos; los dos límites de captura no se atribuyeron al tema.
  No se creó una corrección automática ni se modificó un archivo de la tienda.

Referencia de concurrencia: documentación Django 5.2 consultada con Context7
el 6 de diciembre de 2026; bloqueo explícito de la propuesta dentro de una
transacción y validación de su revisión actual. La versión local es Django
5.2.20; la documentación recuperada corresponde a la rama 5.2 (5.2.18).

[Documentación oficial de select_for_update](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update).
