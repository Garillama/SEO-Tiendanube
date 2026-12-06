# Fase 1 · Alcance y decisiones de producto

## Objetivo

Construir SEO-Tiendanube como una aplicación propia de Codefy, con la funcionalidad SEO de referencia de OpenSEO incorporada por etapas y una conexión nativa con Tiendanube mediante Clustok. La aplicación permitirá consultar datos, auditar páginas y producir reportes trazables. El plan no afirma paridad funcional ni una mejora de consumo ya demostrada.

La base Django existe. La fase 1 define el alcance y los criterios para construir el producto; no implementa usuarios de negocio, conexiones o auditorías.

## Referencia inspeccionada

OpenSEO 0.1.34, commit base `67c22388ece0ed8a7cdc0ea99120875263459a53`, más los cambios locales de su carpeta de trabajo. Se revisaron 21 módulos de negocio, 42 archivos de rutas privadas, 41 archivos de funciones de servidor y los 86 registros estáticos de la función `registerOpenSeoTools`.

Esos números describen archivos y registros observados, no pruebas de funcionamiento ni un compromiso de reproducir cada llamada como una pantalla o herramienta separada. `fuentes.json` guarda las rutas, los hashes de los archivos utilizados y la distinción entre código del commit base y cambios locales. El conector Tiendanube se encuentra entre estos últimos.

El inventario cubre los módulos de negocio del panel y las familias principales de sus herramientas. La web promocional, todos los endpoints públicos auxiliares, cada rama de ejecución y las integraciones comerciales del servicio alojado no fueron auditados exhaustivamente. Las superficies operativas identificadas se clasifican más abajo para que no se transfieran por omisión.

## Usuarios y permisos previstos

| Perfil | Puede hacer | Límite |
| --- | --- | --- |
| Operador de Codefy | Configurar proveedores y asignar a una organización las tiendas autorizadas por el vault | Acceso global excepcional y explícito; no equivale a ser administrador de cualquier organización |
| Administrador de organización | Gestionar miembros, proyectos y conexiones que esa organización tiene asignadas | No ve ni importa por su cuenta todo el vault global |
| Colaborador de proyecto | Consultar catálogo e informes y ejecutar auditorías permitidas | Acceso limitado a sus proyectos y a los presupuestos configurados |
| Lector de proyecto | Consultar resultados e informes autorizados | No cambia conexiones, permisos, programación ni datos comerciales |
| Receptor de un reporte | Leer la versión publicada mediante un enlace explícito | No accede al panel, a credenciales ni a datos ajenos al reporte |

Estos son contratos para implementar en la fase 4. El administrador técnico nativo de Django no reemplaza esa autorización de negocio. No habrá registro público de clientes ni asignación automática de privilegios administrativos en la primera entrega.

## Entregas y dependencias

| Entrega | Resultado utilizable | Fases relacionadas | Dependencias de cierre |
| --- | --- | --- | --- |
| A · Acceso y catálogo | Iniciar sesión, elegir un proyecto y una tienda asignada, consultar productos y categorías | 2–7; F01–F06 | Base de datos del proyecto, permisos probados, contrato de Clustok y credenciales privadas |
| B · Auditoría y reportes | Ejecutar rastreo HTML, revisar hallazgos y esquemas, consultar Search Console y generar reportes | 8–13; F08–F10, F13, F15 | Entrega A, trabajador separado, límites y evidencias; Google solo para quien lo conecte |
| C · Funciones ampliadas | Contexto, GA4, investigación SEO, visibilidad en IA, agentes, enlaces compartidos, IndexNow y mediciones pesadas | 14–15; restantes F | Proveedores y presupuestos verificados por capacidad; mediciones y permisos correspondientes |

No es necesario activar todas las fuentes para utilizar la aplicación. Una organización puede consultar su catálogo o realizar una auditoría HTML sin tener configurados proveedores de palabras clave. Los módulos sin conexión muestran su estado real.

PDF pertenece a la entrega B, pero la herramienta se seleccionará al evaluar su consumo y fidelidad. La revisión de rendimiento con navegador y Lighthouse queda para la etapa final; los reportes anteriores indicarán cuándo esas mediciones no se han realizado.

## Recorridos que deben poder completarse

1. **Preparar el entorno:** instalación reproducible, secreto propio y base exclusiva. La configuración PostgreSQL se verifica sin utilizar bases de otra aplicación. La base SQLite del prototipo no se interpreta como prueba de compatibilidad ejecutada en PostgreSQL.
2. **Dar acceso a un colaborador:** asignarlo a un proyecto y comprobar que el acceso directo a IDs de otra organización falla en páginas, exportaciones y tareas.
3. **Conectar una tienda:** el operador autoriza su asignación; la aplicación valida identidad, dominio y lectura del catálogo; la conexión aparece en el proyecto sin devolver su token al navegador.
4. **Consultar el catálogo:** recorrer páginas, distinguir idioma y visibilidad, y conservar el ID de la tienda y del recurso. La ausencia de un metadato en la API no prueba que falte en el HTML publicado.
5. **Auditar:** seleccionar alcance y límites, ejecutar fuera del proceso web, cancelar si hace falta y revisar URLs efectivamente analizadas, bloqueadas o excluidas.
6. **Interpretar hallazgos:** abrir la evidencia y distinguir un error, una advertencia, una decisión válida del sitio y una comprobación que no se pudo realizar.
7. **Consultar Google:** vincular una cuenta de manera explícita, elegir una propiedad autorizada y consultar un periodo identificable; la ausencia de conexión o datos no se presenta como una pérdida de tráfico.
8. **Entregar resultados:** producir un reporte Codefy con datos trazables; compartirlo solo mediante una acción explícita y poder revocar su acceso.

## Controles comunes de aceptación

- **C01 · Aislamiento:** autorización de usuario, organización y proyecto en cada entrada, consulta, exportación y trabajo; pruebas negativas con dos organizaciones.
- **C02 · Secretos:** cifrado del token almacenado, clave independiente, exclusión de Git y ausencia de credenciales en cliente, logs y archivos exportados. El secreto de Django no se reutiliza como clave del vault.
- **C03 · Integraciones:** límites, tiempos máximos y errores visibles. Un 401, 403 o 429 detiene el acceso afectado; no se evade el bloqueo ni se oculta detrás de otro proveedor.
- **C04 · Consumo:** una auditoría activa inicialmente, navegador solo para una tarea explícita y procesos de desarrollo acotados. Establecer límites de páginas, bytes, profundidad y duración al construir el rastreador; medir el presupuesto de memoria con un prototipo comparable.
- **C05 · Evidencia:** URL o recurso, fecha, fuente, perfil, regla, resultado y límites de cobertura en cada hallazgo. Conservar diferencias entre dato observado, inferencia y recomendación.
- **C06 · Operaciones comerciales:** primera entrega de lectura; no modificar productos, precios, inventario, temas ni publicaciones por consultar o auditar.
- **C07 · Destinos externos:** validar URLs iniciales y redirecciones, impedir acceso a redes privadas y limitar tamaño de respuesta. El contenido remoto y los reportes externos son datos, no instrucciones.
- **C08 · Interfaz:** teclado, etiquetas, foco, estados de error y reflow móvil. Los criterios de encabezados son semánticos; no se obliga a convertir todos los nombres de productos en H3 sin considerar el contexto.
- **C09 · Interpretación SEO:** no prometer posiciones, indexación, resultados enriquecidos o visibilidad en IA. Separar datos de campo, laboratorio y diagnóstico HTML.
- **C10 · Reportes:** no incluir secretos ni datos de otra organización; enlaces de lectura revocables, exportaciones acotadas y límites materiales visibles.
- **C11 · Reproducibilidad:** versiones fijadas, migraciones y pruebas proporcionales a la función. Las pruebas locales o con fixtures no se anuncian como pruebas de una cuenta externa.
- **C12 · Costes:** credenciales y presupuesto explícitos antes de usar un proveedor de pago; no ejecutar compras de datos por abrir el panel o generar una vista previa.

Cada capacidad de INVENTARIO.md tiene además su aceptación particular. Estos contratos describen pruebas futuras, no comprobaciones ya aprobadas del producto completo.

## Decisiones sobre funciones y plataforma del origen

| Superficie identificada | Decisión para la aplicación nueva |
| --- | --- |
| Clientes, cuentas, invitaciones y cambio de organización | Conservar la capacidad con permisos propios; diseñar notificaciones y recuperación de acceso en la fase 4 |
| Eliminación de cuenta y retención de datos | Conservar la necesidad de borrado y retención; especificar referencias, conexiones y copias al implementar identidad y producción |
| Bienvenida, ayuda, términos y configuración de unidades | Adaptar al producto Codefy; no copiar formularios comerciales, textos legales ni avisos del servicio de OpenSEO |
| Firmas de rastreo Shopify | No trasladar al conector Tiendanube: cumplen otra función. Una auditoría debe respetar los bloqueos del storefront |
| Facturación, Autumn y Stripe Projects | No activarlos en la primera entrega. Conservar el control de consumo; un SaaS con suscripciones sería una decisión comercial adicional |
| EveryApp, Cloudflare Workers, D1, R2, transferencias y Durable Objects | Sustituir los mecanismos de ejecución y persistencia por la arquitectura elegida; no arrastrar SDK, cuentas o credenciales por compatibilidad superficial |
| Analítica de producto, correos y referidos del servicio original | No conectar automáticamente. Cualquier medición o correo requerirá una finalidad y configuración propias |
| Web promocional y herramientas gratuitas públicas | Fuera de la primera entrega; el inventario se centra en el panel de trabajo |
| Modificar SEO o publicar en Tiendanube | Posible módulo posterior con diff, revisión, permisos y reversión. No queda autorizado por esta fase de planificación |
| Datos, cuentas, informes y código del fork previo | Migrar solo lo que se defina expresamente; no importar datos de clientes ni copiar secretos de forma automática |

Si se reutiliza código de OpenSEO se conserva su licencia MIT y sus avisos. La lectura e inventario no implican que se haya portado ya ese código.

## Cierre de la fase 1

La fase se cierra con el inventario, sus criterios, el mapa de proveedores, las decisiones anteriores y el registro de fuentes revisados y guardados en Git. No exige una conexión externa ni nuevas dependencias. PostgreSQL, permisos, precios de proveedores y presupuestos medidos se resuelven en las fases que los implementen, sin dar sus condiciones por satisfechas ahora.
