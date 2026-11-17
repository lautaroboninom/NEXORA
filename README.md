# NEXORA

## Documentación

- [Manual del sistema](docs/README.md): flujos, pantallas y permisos. Puede incluir descripciones históricas; contrastar con el código antes de usarlas como especificación actual.
- [Remitos y presupuestos](docs/operativa_remitos_presupuestos.md): operativa y tratamiento de errores.
- [Carga técnica de presupuestos](docs/carga-tecnica-presupuestos.md) y [despliegue de carga técnica](docs/despliegue-carga-tecnica.md).
- [Garantías](docs/TODO_garantias.md): implementación identificada y propuestas pendientes de evaluación.
- [Entorno de pruebas de Bejerman](docs/bejerman-test-environment.md).
- [Reportes y evidencias históricas](docs/reportes/): resultados de investigaciones y correcciones; sus datos describen el momento de cada relevamiento.
- [Escrituras SQL directas en Bejerman](docs/modificaciones-directas-bejerman-sql.md): registro histórico, no procedimiento vigente.

## Código y configuración

- Backend Django: `api/service/`.
- Frontend React: `web/src/`.
- Esquema de base de datos: `sql/schema.sql`; operaciones y scripts: `sql/ops/` y `scripts/`.
- Configuración de despliegue: archivos `docker-compose*.yml` y `nginx.conf`.

Respetar las reglas de [AGENTS.md](AGENTS.md), incluida la aplicación y verificación de cambios de esquema en el entorno correspondiente. No ejecutar pruebas en producción.
