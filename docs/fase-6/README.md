# Fase 6 · Conexión Tiendanube y asignaciones de Clustok

El operador puede consultar las tiendas autorizadas de Clustok y asignarlas a una organización. Los administradores de esa organización conectan únicamente tiendas asignadas a sus proyectos. Los lectores y colaboradores no administran estas conexiones ni pueden consultar el vault global.

## Configurar y utilizar

1. Preparar la cuenta de operador como indica la fase 4.
2. Configurar `CLUSTOK_API_KEY` y `CLUSTOK_APP_SLUG` en `.env` y reiniciar el servidor. El slug debe coincidir con el del vault: en la lectura de referencia era `prueba`, no el nombre de ejemplo `clustok`.
3. Ejecutar `uv run --locked --no-sync python scripts/setup_local.py` si falta `TIENDANUBE_ENCRYPTION_KEY`. El script genera la clave sin imprimirla y conserva los ajustes existentes. El instalador habitual también prepara esa clave.
4. Abrir **Tiendas autorizadas** con la cuenta del operador, consultar el vault y verificar la asignación de un ID a una organización.
5. En el proyecto, indicar el dominio de la tienda y seleccionar su asignación. La conexión se guarda solo después de verificar identidad, dominio y lectura del catálogo.

Las credenciales del fork no se copiaron a `.env` de esta aplicación ni se importaron tiendas automáticamente. La prueba real de lectura reutilizó en memoria la credencial previamente autorizada, con resultados sanitizados. No se creó un OAuth nuevo ni se escribieron datos en Tiendanube.

## Protección y comportamiento

- El token se guarda cifrado con Fernet y una clave independiente de la de Django. El modelo de conexión no se expone en la administración técnica y el token, incluso cifrado, no se presenta en las páginas.
- Conservar la clave de cifrado: cambiarla requiere volver a conectar; un dump de la base no incluye esa clave.
- Una tienda y aplicación solo se asignan a una organización. Revocar la asignación elimina las conexiones locales relacionadas.
- Se vuelven a comprobar permisos, dominio y asignación antes de guardar el resultado de la consulta externa. Cambiar el dominio del proyecto invalida el acceso mediante la conexión anterior hasta verificarla de nuevo.
- Desconectar elimina la copia local del token. No desinstala Clustok ni revoca su autorización en Tiendanube.
- Los clientes usan orígenes fijos, solo GET, HTTPS, tiempo de espera y cuerpo acotados. No siguen redirecciones ni reintentan automáticamente 401, 403 o 429.
- Las respuestas y errores de proveedores no se imprimen completos ni se devuelven al cliente; las vistas muestran mensajes controlados.

## Verificación

42 pruebas aprobadas en PostgreSQL. Los nuevos casos cubren contratos HTTP con transporte simulado, ausencia de tokens en listados, identidad de tienda, errores y redirecciones, cifrado real, límites de respuesta, separación de organizaciones, revocación durante la verificación, invalidación por cambio de dominio y preservación de una conexión válida cuando falla su reemplazo.

En una comprobación real y acotada, el cliente encontró una tienda en el vault y verificó su identidad y acceso de lectura. Esa comprobación prueba el contrato del proveedor con la credencial utilizada; no significa que la aplicación nueva tenga ya una tienda configurada. La asignación de la organización y la conexión del proyecto se realizan en su interfaz por los usuarios autorizados.
