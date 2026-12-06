# Desarrollo local

Python 3.12, seleccionado mediante `.python-version`, y uv gestionan un entorno `.venv` exclusivo. `uv.lock` fija las versiones resueltas. No se instalan paquetes en el Python del sistema.

El arranque `bash scripts/dev.sh` usa un solo proceso, sin recarga automática ni atención paralela de peticiones. Para aplicar cambios se reinicia manualmente. El servidor escucha únicamente en localhost y no sirve para producción. No inicia un rastreador ni un navegador automatizado.

`.env`, `var/`, bases de datos y logs están excluidos de Git. `scripts/setup_local.py` genera una clave de Django aleatoria y un archivo privado; al ejecutarse de nuevo conserva la configuración existente.

El entorno local actual utiliza una instancia PostgreSQL exclusiva del proyecto, con base y rol propios; las migraciones y pruebas ya se verificaron en ese proveedor. La instancia del sistema no fue administrada. Consulta [fase 3](fase-3/README.md) para preparar, iniciar, detener y respaldar esta base. El prototipo SQLite sigue disponible y es el valor inicial de un checkout nuevo hasta que se elige PostgreSQL de forma explícita.

`/health/` comprueba que el proceso responde; no verifica base de datos ni servicios externos. La página inicial es informativa. Las funciones de usuarios, proyectos, tiendas y auditorías se incorporarán con sus correspondientes pruebas y permisos.

Las futuras credenciales de Clustok, Google o Tiendanube se configurarán exclusivamente en el servidor. Las autorizaciones y claves del fork anterior no se copian automáticamente a esta aplicación.

Antes de publicar se revisarán host, HTTPS, cookies, cabeceras, procesos, almacenamiento y recuperación. Esta primera base no se presenta como un despliegue de producción.

## Comandos de trabajo

1. `bash scripts/setup.sh`: sincroniza el entorno con el lockfile, genera la configuración local si falta, revisa Django y aplica las migraciones de la base configurada. Las descargas e instalaciones tienen concurrencia reducida. Se puede repetir sin reemplazar `.env`.
2. `bash scripts/check.sh`: comprueba que entorno y lockfile coinciden, revisa dependencias y Django, detecta migraciones pendientes y ejecuta las pruebas. No aplica migraciones, sincroniza paquetes ni inicia un servidor. Los casos HTTP usan el cliente de pruebas de Django y no acceden a la base. Los casos del perfil PostgreSQL usan una base de pruebas separada, precreada, con `--keepdb`.
3. `bash scripts/dev.sh`: inicia el prototipo local. Detén este proceso antes de ejecutar comprobaciones más pesadas; termina con Ctrl+C.

Después de modificar dependencias se actualiza y revisa `uv.lock` de manera explícita. El comando de preparación usa `--locked` y no debe resolver versiones diferentes silenciosamente. Si no existe un Python compatible con `.python-version` o una distribución precompilada de una dependencia, la preparación se detiene con el error del gestor; se revisa ese caso antes de instalar herramientas globales.

El gestor necesita acceso al índice de paquetes durante una primera instalación sin caché. La prueba de fase 2 utilizó el lockfile y las distribuciones ya disponibles en la caché para verificar una instalación desconectada.
