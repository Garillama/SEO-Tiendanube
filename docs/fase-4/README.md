# Fase 4 · Usuarios, organizaciones y permisos

Se incorporaron inicio y cierre de sesión, organizaciones, miembros, proyectos, acceso por proyecto, invitaciones de un solo uso y un registro de acciones por organización. Las rutas privadas requieren autenticación y las operaciones de cambio utilizan POST y protección CSRF.

## Preparar las cuentas

El operador crea su cuenta mediante el comando interactivo; la contraseña se introduce en su terminal, sin guardarla en el repositorio:

```bash
uv run --locked --no-sync --env-file .env python manage.py createsuperuser
```

Después inicia el servidor con `bash scripts/dev.sh` y abre `/login/`. La cuenta de operador puede crear organizaciones y preparar otras cuentas en `/admin/`. Solo los superusuarios activos acceden a la administración técnica; ser staff no da acceso global.

No se creó una cuenta con contraseña predeterminada. No hay registro público ni envío de correo: las cuentas se preparan por el operador y los administradores generan enlaces privados para invitar a una cuenta existente.

## Permisos implementados

- El operador, identificado explícitamente como superusuario, administra organizaciones.
- El administrador de una organización gestiona sus miembros y proyectos, pero no accede a otras organizaciones.
- Un miembro ve únicamente los proyectos que tiene asignados, como colaborador o lector. Las operaciones administrativas de proyecto requieren ser administrador de la organización.
- Quitar una membresía elimina sus asignaciones. Las asignaciones inconsistentes entre organizaciones no conceden acceso, incluso si se insertan fuera del servicio.
- No se puede quitar o degradar al último administrador activo mediante la gestión del equipo.
- Archivar oculta el proyecto; restaurar recupera su acceso. Eliminar exige estar archivado y una confirmación de servidor.
- Las invitaciones caducan a las 72 horas, están ligadas a un usuario, se guardan como digest, solo se aceptan una vez y se pueden revocar. No conceden proyectos automáticamente.

El operador conserva su acceso de administración técnica para recuperación. Los roles de colaborador y lector se utilizarán para distinguir las operaciones de auditoría en las fases que las implementen; ahora ambos pueden consultar un proyecto asignado, sin administrar conexiones o permisos.

## Verificación

25 pruebas aprobadas en PostgreSQL. Los casos nuevos prueban aislamiento entre organizaciones y proyectos, cambios y revocaciones de acceso, último administrador, separación de staff y operador, invitaciones, archivado y eliminación con confirmación, CSRF y entradas inválidas de dominio. Las migraciones de `workspace` se aplicaron sobre la base local del proyecto.

La interfaz de esta fase es funcional y básica; el panel y su presentación corresponden a la fase 5. No se conectaron tiendas ni se iniciaron proveedores externos para cerrar esta fase.
