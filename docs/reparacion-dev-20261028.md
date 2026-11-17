# Reparación de desarrollo — 28/10/2026

## Alcance

Implementación y verificaciones en Docker Desktop, proyecto `nexora-dev`, base operativa
`servicio_tecnico-dev` y base descartable `test_nexora_repair_20261028`.
Los Compose y la configuración de producción conservaron sus hashes iniciales.
No se emitieron comprobantes ni se ejecutaron pruebas contra producción.

## Cambios

- La API espera PostgreSQL, prepara el esquema con `--strict` bajo el bloqueo central y
  recién después inicia Gunicorn. Los cuatro workers y el frontend esperan su healthcheck.
  Los workers dejaron de ejecutar appliers duplicados durante el arranque.
- Se actualizaron las pruebas del circuito de parte de pago y de órdenes de cambio.
  Los registros históricos se crean con fixtures explícitos. Se verifican permisos,
  conservación patrimonial, idempotencia, rollback y reintento después del RT.
- Node 22.23.4 con imagen y digest fijados; Vite 6.4.5, plugin React 4.7.0,
  PostCSS 8.5.32 y React Router DOM 7.18.4. La migración a Router 7 fue autorizada
  después de que la auditoría encontrara vulnerabilidades sin corrección en la rama 6.
- Se eliminó SheetJS. XLSX y CSV se procesan en el navegador con ExcelJS 4.4.0 y
  Papa Parse 5.7.0. Las plantillas mantienen identificadores en formato Texto y las
  exportaciones de Repuestos conservan los valores numéricos.
- El bundle de ExcelJS se genera desde sus fuentes con esbuild y UUID 11.1.1.
  No se utiliza el `dist` precompilado del proveedor. Los metadatos generados en
  `web/.vite/exceljs-browser.meta.json` verifican versiones, fuentes y SHA-256.
  Las APIs de disco, protección criptográfica y CSV propias de ExcelJS no se utilizan;
  su invocación en este bundle devuelve un error explícito.
- `npm ci` instala el lockfile; el arranque de `web` no reinstala dependencias.
- `chardet==5.2.0` elimina la advertencia de Requests y `xlrd==2.0.2` lee XLS.
- Se corrigieron escapes inválidos en comandos históricos. Se comprobó mediante AST
  que todos sus literales SQL conservan exactamente el mismo valor. No se ejecutaron
  esos comandos de regularización de datos.

## API de lectura de XLS

`POST /api/planillas/xls/leer/`, multipart con `file` y `contexto`:

| Contexto | Permiso efectivo obligatorio |
| --- | --- |
| `alta_equipos` | `action.devices_preventivos.create_own` |
| `partidas` | `action.delivery_order.assign_articles` |

Devuelve `{ "filas": [["N/S", "MG"], ["00123", "MG 0001"]] }` con las dos primeras
columnas de la primera hoja. Conserva filas vacías, texto, tildes y máscaras simples de
ceros. Los números que Excel ya pudo redondear conservan la advertencia de notación
científica. No evalúa fórmulas ni realiza escrituras en DB.

Límites inclusivos: 5 MiB y 5.000 filas físicas. Los archivos se procesan en memoria,
sin archivos temporales persistidos. Archivos dañados, cifrados y DATEMODE inválido
devuelven errores controlados; el exceso de tamaño devuelve 413. Los permisos se
exigen incluso con la bandera de transición de permisos desactivada.

No se introdujeron cambios estructurales de DB; `sql/schema.sql` conserva su hash.
Los appliers existentes se ejecutaron mediante el preparador central en desarrollo.

## Evidencia de validación

- 288 pruebas del frontend aprobadas en Node 22, incluidas 13 del adaptador y del
  bundle de navegador de ExcelJS.
- 198 casos backend distintos aprobados en las tandas de integración y regresión;
  las tandas comparten casos de cambios de equipo y no deben sumarse directamente.
- Compilación con Vite correcta y `npm audit`: cero vulnerabilidades conocidas.
- `pip check` correcto; importar Requests con advertencias como errores no falla.
- Compilación completa de Python con advertencias tratadas como errores, correcta.
- Nueve consultas HTTP autenticadas respondieron 200. XLS real respondió 200;
  XLS con DATEMODE inválido respondió 400 y la solicitud sin autenticación, 401.
- Dos arranques conjuntos completados: API saludable, cero reinicios y ningún
  `tuple concurrently updated`. El volumen de PostgreSQL se conservó.
- Tablas, índices, trigger y latido vigente del worker PDF comprobados mediante
  consultas de solo lectura.

La comprobación visual se completó con Playwright 1.64.1 y Microsoft Edge instalado
en el equipo, versión 156.0.4314.42, en modo sin ventana y con una sesión aislada.
Se usó el canal `msedge`, sin instalar otro navegador ni abrir el perfil habitual.
Todas las solicitudes se limitaron a localhost. Las únicas solicitudes POST permitidas
fueron las dos lecturas XLS; no se guardaron equipos u órdenes ni se emitieron remitos.

Las seis comprobaciones pasaron: acceso y redirección sin sesión; Equipos; cargas
CSV/XLSX/XLS y plantilla de alta propia; órdenes y carga masiva de partidas; pantalla
y exportación de Repuestos; redirecciones e historial de navegación con Router 7.
No hubo errores de JavaScript ni respuestas HTTP 500. Se revisaron las capturas de
los formularios y del inventario ya cargado.

Las descargas generadas por Edge se abrieron además con openpyxl: las plantillas
conservan sus anchos y columnas de Texto hasta las filas 100 y 500, respectivamente;
la exportación real de Repuestos contiene 173 filas y 1.004 celdas numéricas.
XLSX y CSV se verificaron con valores distintos para evitar que el contenido de una
carga anterior produjera un resultado de prueba falso.

Los registros de las pruebas y los estados de ambos arranques se conservaron en la
carpeta temporal de Windows, con prefijo `nexora-repair-` o `nexora-dev-repair-`.
El informe de Edge, las capturas y las descargas están en
`%TEMP%\nexora-edge-check-20261028`. Las credenciales temporales se eliminaron al cerrar.
