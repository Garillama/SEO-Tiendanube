# Plantillas mediante el CLI local

La aplicación admite dos conexiones independientes: Clustok para el catálogo
privado y el CLI para consultar y descargar código de plantillas. Las auditorías
públicas siguen funcionando sin ninguna de ellas.

## Uso

1. En el proyecto, abrir **Plantillas Tiendanube** en el menú lateral o
   **Conectar CLI y explorar plantillas** en la vista general.
2. El operador consulta las credenciales locales que coinciden con el dominio
   del proyecto y vincula una tienda. La consulta de plantillas verifica el
   acceso real antes de guardar el vínculo.
3. Un administrador de organización o colaborador del proyecto puede consultar
   las plantillas y seleccionar **Descargar copia para revisar**.
4. El trabajo entra en la cola existente. Al terminar, **Explorar código
   descargado** permite buscar y abrir los archivos de texto.

Si falta una credencial, ejecutar `tiendanube auth login --no-link` en la misma
computadora donde corre Django, completar la autorización en la terminal y
volver a consultar las tiendas. El formulario no solicita ni recibe tokens.
La autorización de otra computadora o la de Clustok no crea una sesión del CLI.

El CLI debe ser versión 3 y estar en PATH. `TIENDANUBE_CLI_BIN` permite indicar
su ejecutable instalado. No se instala ni actualiza una dependencia global.

## Alcance y permisos

- Solo el operador enumera y vincula credenciales globales del CLI.
- Se exige coincidencia exacta del dominio informado por el CLI y el proyecto.
  No se utiliza una coincidencia parcial ni se presupone equivalencia con www.
- Una tienda vinculada no se asigna a otra organización desde esta integración.
- Cada descarga verifica otra vez tienda y plantilla y captura la fecha del
  vínculo. Cambiar dominio, permisos, conexión o solicitar cancelación impide
  guardar el resultado como una descarga completada.
- Los miembros con acceso de lectura al proyecto pueden consultar sus copias
  completadas. No pueden solicitar una descarga ni enumerar credenciales.
- Desvincular retira la asociación en la aplicación; conserva la autorización
  del CLI. Los archivos ya descargados son capturas históricas.
- No hay edición, push, watch, fork ni publicación en este módulo. El visor es
  de solo lectura. La integración no añade permisos de escritura al catálogo.

## Ejecución y almacenamiento

Se reutilizan la cola PostgreSQL y el único trabajador existente, sin añadir
Redis ni un servidor Node persistente. Node se ejecuta únicamente al invocar el
CLI. Los comandos tienen argumentos fijos y no pasan por un shell.

Las copias se guardan en `var/theme-cli/<UUID del trabajo>/`, ignorado por Git,
bajo una carpeta privada. Nunca se descarga sobre el repositorio de una tienda
ni se sobrescribe una copia anterior. Las descargas interrumpidas permanecen
privadas y no se muestran como capturas completas. No hay retención automática;
el almacenamiento debe supervisarse.

El trabajador comprueba cancelación y permisos aproximadamente cada segundo.
La ejecución de pull tiene un máximo de 240 segundos, salida acotada a 1 MiB
por canal y un límite local de 10 000 archivos o 256 MiB por descarga. El límite
de archivos se comprueba periódicamente; no constituye una cuota del sistema
de archivos. Se detiene el grupo de procesos al cancelar o agotar el tiempo.

Solo se conserva como resultado del trabajo un inventario de rutas y tamaños.
Los archivos ocultos y las credenciales conocidas se excluyen del visor. El
visor rechaza rutas externas, recorrido de directorios, enlaces simbólicos,
binarios y texto superior a 512 KiB. El HTML del archivo se presenta escapado.

Los stdout/stderr del CLI no se publican ni se persisten en logs. El proceso
recibe un entorno mínimo y no recibe las claves de Django, Clustok, Google o
cifrado de la aplicación. El CLI conserva sus propias credenciales en su
ubicación habitual de esta computadora.

## Verificación de esta implementación

- CLI instalado: 3.1.0; comandos y opciones comprobados con su ayuda local.
- Consulta real: una credencial API coincidente con Damar y cinco plantillas.
- Pull real de lectura: plantilla 14748767, 339 archivos de texto inventariados;
  copia temporal eliminada después de verificar. Sin cambios remotos.
- Pruebas automatizadas en `tests/test_theme_cli.py`: permisos por organización,
  dominio e identidad; CSRF; cola; invalidación; cancelación de proceso; rutas,
  secretos y presentación escapada. Los escenarios de aplicación usan un CLI
  simulado; la consulta y descarga anteriores corresponden al CLI real.

- Suite completa: 288 pruebas, 287 aprobadas y una prueba opcional omitida.
- Navegador: nueve comprobaciones sobre conexión y visor en anchos de 320,
  390, 768 y 1440 píxeles, y consulta sin JavaScript. Sin errores de página ni
  desbordamiento horizontal observado.

## Referencias

### Apertura de la pantalla

Corrección del 6 de diciembre de 2026: abrir la pantalla no inicia procesos del
CLI. La instalación se consulta con **Comprobar instalación del CLI**, y las
operaciones de tiendas y plantillas realizan sus verificaciones al solicitarlas.
El historial tampoco carga los inventarios de archivos; estos se consultan al
abrir una copia.

Medición HTTP autenticada en el servidor local: antes, apertura de 1,854 s, con
1,657 s dedicados a `--version`. Después, seis aperturas entre 0,040 y 0,323 s
(primera apertura tras recargar: 0,323 s; repeticiones: 0,040–0,051 s). Estas
mediciones corresponden a la respuesta HTML local, no a una prueba Lighthouse.
Se aprobaron 25 pruebas de los módulos de CLI y panel, incluidas regresiones que
impiden iniciar el CLI durante un GET, exigen permisos para la comprobación
explícita y permiten desvincular aunque el ejecutable no esté disponible.

Documentación consultada mediante Context7 el 6 de diciembre de 2026:

- [Primeros pasos del CLI](https://tiendanube.dev/es-AR/themes/developer-tools/cli/getting-started).
- [Desarrollo de plantillas y operaciones de descarga/sincronización](https://tiendanube.dev/es-AR/themes/developer-tools/cli/sectionable-theme-development).
- [Credenciales y alias](https://tiendanube.dev/es-AR/themes/developer-tools/cli/troubleshooting).

La versión instalada y las pruebas locales determinan las opciones utilizadas;
la documentación no sustituye una autorización de publicación.
