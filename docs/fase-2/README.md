# Fase 2 · Base del proyecto verificada

La base de desarrollo queda preparada con Python 3.12, Django 5.2 LTS, un entorno `.venv` exclusivo y dependencias fijadas en `uv.lock`. Esta entrega corresponde al prototipo SQLite. No se anuncia como validación de PostgreSQL o preparación de producción.

## Qué se completó

- `scripts/setup.sh` sincroniza el entorno con el lockfile, conserva la configuración existente, verifica Django y aplica las migraciones de la base seleccionada.
- `scripts/check.sh` comprueba entorno y dependencias, configuración de Django, migraciones pendientes y pruebas. No instala paquetes, aplica migraciones ni arranca el servidor.
- El instalador respeta `.python-version`. Se retiró `--python python3`, porque esa solicitud podía escoger otro intérprete administrado y pasar por alto el pin del proyecto.
- La configuración generada tiene una clave aleatoria, archivo privado y directorio local excluido de Git. Repetir la preparación no reemplaza la clave ni los ajustes existentes.
- Se añadieron pruebas de preparación y de los límites HTTP de la aplicación, junto con las pruebas de configuración existentes.
- El comando de desarrollo mantiene un solo proceso servidor sin recarga automática ni atención paralela de peticiones. No inicia rastreadores o navegadores.

No se añadieron dependencias en esta etapa: se utilizan las ya instaladas en la base inicial. Los módulos de auditoría, HTML dinámico, exportación y proveedores se incorporarán cuando les corresponda en el plan.

## Verificación ejecutada

| Comprobación | Resultado |
| --- | --- |
| Entorno actual conforme a `uv.lock` | Sin cambios necesarios; dependencias compatibles |
| Pruebas de configuración | Se detiene ante clave ausente, backend desconocido o selección PostgreSQL sin base y usuario |
| Preparación local | Genera una configuración privada sin imprimir la clave y conserva el archivo al repetirse |
| Límites HTTP | Liveness sin acceso a base, administrador protegido por autenticación y host no configurado rechazado |
| Suite completa | 8 pruebas aprobadas; no se preparó una base de pruebas porque los casos no acceden a datos |
| Copia limpia | Se copiaron fuentes sin `.env`, `.venv` ni `var/`; se creó un entorno independiente |
| Instalación desconectada | Correcta con distribuciones disponibles en la caché; no modificó el lockfile |
| Intérprete de la copia | Python 3.12, conforme a `.python-version` |
| Migraciones locales | Aplicadas en una base SQLite nueva dentro de la copia |
| Segunda preparación | Conservó la configuración y la clave generadas en la copia |
| Arranque real | Página inicial, `/health/` y CSS respondieron HTTP 200; cabeceras de seguridad comprobadas |
| Cierre | Se detuvo el servidor y se eliminó la copia temporal al terminar |

En la muestra del arranque básico, el proceso Django registró unos 46 MiB de RSS y el gestor uv unos 26 MiB. Es una lectura puntual del prototipo, sin auditorías, navegador ni integraciones; no permite extrapolar el consumo del producto completo o compararlo directamente con todas las funciones de OpenSEO.

Los logs operativos y el resumen de esta ejecución se conservan localmente en `.logs/`, fuera de Git. Las pruebas de configuración, preparación y límites HTTP sí forman parte del repositorio y pueden repetirse con `bash scripts/check.sh`.

## Alcance y siguiente dependencia

El cierre comprueba la base de desarrollo. El endpoint de salud es liveness, no una prueba de conectividad de PostgreSQL ni de un proveedor. El administrador nativo no representa todavía usuarios, organizaciones o permisos del producto.

La fase 3 requiere una base PostgreSQL y credenciales exclusivas, con prueba de conexión y migraciones sobre ese servidor. No se cambiaron usuarios, permisos o bases PostgreSQL para cerrar esta fase.

Consulta [el plan general](../PLAN.md) y [las instrucciones de desarrollo](../DESARROLLO.md).
