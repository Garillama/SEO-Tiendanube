# SEO-Tiendanube

Aplicación de Codefy para conectar tiendas Tiendanube, revisar su SEO y generar reportes con evidencia.

La arquitectura prevista utiliza Python y Django, una interfaz con HTML, CSS y HTMX, PostgreSQL y un proceso separado para las auditorías. La conexión con las tiendas se realizará mediante Clustok.

El desarrollo se organiza por etapas en [el plan de implementación](docs/PLAN.md). Cada etapa debe cerrar con comprobaciones concretas antes de continuar.

Este repositorio empieza como una aplicación nueva. Las funciones de auditoría e integraciones se incorporarán gradualmente. Los tokens, las bases locales y los reportes privados quedan fuera de Git.
