# Fase 1 · Alcance e inventario

El inventario documenta **28 capacidades** y su orden de incorporación. Es una especificación del trabajo previsto, basada en lectura de código; no una declaración de funciones terminadas.

- [Alcance, perfiles, entregas y controles comunes](ALCANCE.md).
- [Inventario funcional con aceptación y evidencia por capacidad](INVENTARIO.md).
- [Proveedores, dependencias e instalaciones por etapa](DEPENDENCIAS.md).
- [Inventario en formato estructurado](inventario.json).
- [Registro de fuentes, hashes y cobertura de la inspección](fuentes.json).
- [Plan general de implementación](../PLAN.md).

La referencia es OpenSEO 0.1.34 y los cambios locales identificados en el registro de fuentes. La aplicación nueva conserva la base Django; esta fase añade documentación y no activa proveedores, instalaciones, auditorías o escrituras sobre tiendas.

## Verificación del cierre

Se comprobaron los 28 identificadores y criterios de aceptación, las decisiones para los 21 módulos, la existencia y huella SHA-256 de las 75 fuentes citadas y los enlaces internos de la documentación. El registro identifica 42 rutas privadas, 41 archivos de funciones de servidor y 86 registros MCP estáticos.

No se ejecutó la aplicación ni se hicieron llamadas a proveedores para aprobar este inventario. La inspección documentada tiene los límites descritos en [alcance](ALCANCE.md); las pruebas funcionales se incorporarán al implementar cada módulo.
