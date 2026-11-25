# AGENTS.md

## Reglas permanentes de trabajo

1. Si una modificación impacta la base de datos (tablas, columnas, índices, constraints, tipos, triggers, etc.), **siempre** ejecutar el comando `apply` correspondiente en el entorno activo para materializar el cambio.
2. Todo cambio de estructura de base de datos debe quedar reflejado también en `sql/schema.sql` dentro del mismo trabajo.
3. No cerrar una tarea con cambios de DB sin validar que el objeto exista/esté aplicado (por ejemplo, comprobando tabla/índice/campo en PostgreSQL).
4. Si no existe un `apply_*_schema` para el cambio requerido, crear el mecanismo equivalente (migración o comando de esquema) y ejecutarlo igualmente.
5. Tenés que trabajar siempre en UTF-8, tenés prohibido introducir mojibakes de caracteres y no podés tener faltas de ortografía. Tiene que estar todo escrito correctamente en español.
6. Regla obligatoria y sin excepción: cada cambio que afecte DB exige dos acciones en la misma tarea: (a) ejecutar su `apply` y (b) actualizar `sql/schema.sql`.

## Commits al terminar una tarea

- Al terminar una tarea que dejó cambios en el repositorio, preguntar al usuario si quiere commitearlos antes de pasar a otro tema. No commitear sin su respuesta.
- Al preguntar, mostrar qué archivos entrarían en el commit y el mensaje propuesto. Incluir solamente los cambios de esa tarea: en `main` suele haber trabajo de otros temas sin commitear, que tiene que quedar afuera.
- Commitear no autoriza a hacer push ni a deployar: cada una de esas acciones requiere un permiso aparte.

## Novedades de cada actualización

- Cada actualización con cambios visibles para los usuarios debe incluir su mensaje en `web/src/data/release-notes.js`, dentro del mismo trabajo.
- Agregar la nueva entrada al principio de `RELEASE_NOTES`, con un `id` único y nuevo y la fecha de la actualización. Conservar las entradas anteriores y no reutilizar sus identificadores.
- Redactar el título, la introducción y las secciones en español claro: explicar qué cambió, dónde encontrarlo y cómo afecta el trabajo cotidiano. Evitar nombres de archivos, funciones, endpoints y otros detalles de implementación.
- Incluir solamente cambios que formen parte de esa actualización. No anunciar trabajo pendiente ni correcciones operativas particulares de clientes o equipos.
- El aviso se publica con el frontend y aparece después de iniciar sesión o cargar la versión instalada. Su lectura se guarda por usuario y navegador; el botón «Novedades» permite volver a consultarlo.
