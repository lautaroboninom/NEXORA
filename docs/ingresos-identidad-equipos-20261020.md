# Identidad de equipos en Ingresos: M15B11090004 / MG 3358

Fecha del informe: **21/10/2026**. El nombre del archivo conserva la fecha de inicio de la investigación.

## Problema identificado en el código

Antes de estos cambios, el flujo podía perder la identidad de una ficha ya encontrada:

1. El autocompletado recibía el ID del equipo, pero el envío reconstruía `equipo` con marca, modelo, serie y MG sin conservar ese ID. Recepción debía volver a deducir qué ficha correspondía.
2. El tipo se tomaba del modelo seleccionado. Una ficha histórica y su modelo podían tener el mismo tipo escrito con distinta acentuación.
3. El alta buscaba por serie y tipo con `LOWER(TRIM(...))`, sin equivalencia de tildes. `Monitor multiparamétrico` y `Monitor multiparametrico` podían no coincidir. Si tampoco llegaba un MG que identificara la ficha original, esa búsqueda podía habilitar la creación de otra ficha.
4. El preflight resolvía por coincidencia de serie **o** MG, con `ORDER BY d.id DESC LIMIT 1`. Con varias fichas coincidentes podía validar la de mayor ID, aunque recepción terminara usando otra.

La auditoría recuperada confirma una solicitud de alta con la serie correcta, sin MG ni ID de ficha y marcada como otro equipo con la misma serie. Esa solicitud es compatible con esta cadena de duplicación. No se recuperó el clic exacto de la interfaz ni una fecha de creación propia del registro `devices` que permita atribuir cada paso a una acción concreta.

Las correcciones del árbol de trabajo conservan el ID y el contexto de la ficha elegida, comparan tipos equivalentes y comparten la resolución de identidad entre alta y preflight. Si varias fichas siguen siendo posibles, se exige resolver la ambigüedad.

Referencias orientativas del código actual; las líneas pueden desplazarse:

- [Contexto, tipo y payload del equipo](../web/src/lib/ingreso-equipos.js#L23): `existingEquipmentContext`, `equipmentTypeForIngreso` y `equipmentPayloadForIngreso`.
- [Aplicación del autocompletado](../web/src/pages/NuevoIngreso.jsx#L1225) y [envío del payload](../web/src/pages/NuevoIngreso.jsx#L1977).
- [Resolución compartida de identidad](../api/service/device_identity.py#L105): `resolve_ingreso_device`.
- [Resolución en recepción](../api/service/views/ingresos_views.py#L6968) y [resolución del preflight](../api/service/bejerman_ris.py#L578).

## Evidencia histórica consultada

### Fuente Access

Archivo: `Z:\Servicio Tecnico\1_SISTEMA REPARACIONES\2025-06\Tablas2025 MG-SEPID 2.0.accdb`, equivalente a `../2025-06/Tablas2025 MG-SEPID 2.0.accdb` desde el repositorio.

La consulta filtrada de `Servicio`, vinculada a `Equipos`, devolvió una sola coincidencia:

| Campo | Valor histórico |
| --- | --- |
| `Servicio.Id` | 17095 |
| `Fecha Ingreso` | 28/09/2017 |
| `IdEquipo` / `Equipos.Equipo` | 48 / `MONITOR MULTIPARAMETRICO` |
| Marca / modelo | EDAN / M3 |
| `NumeroSerie` | `mg 3358` |
| `NdeControl` | Vacío |

No hubo coincidencias de `NumeroSerie` con `M15B11090004`. La fecha corresponde al ingreso histórico, **no a la creación de una ficha en NEXORA**. No se identificó un usuario creador; `IdEmpleado` no se interpretó como tal.

Se usó ODBC con `READONLY=TRUE` y `SQL_ATTR_ACCESS_MODE=SQL_MODE_READ_ONLY`. El archivo conservó su tamaño de 14.749.696 bytes y su fecha de modificación, 13/07/2026 a las 11:24:10, antes y después de la lectura.

Consulta reproducible, exclusivamente de lectura y limitada a esta identidad:

```sql
SELECT s.[Id], s.[Fecha Ingreso], s.[IdEquipo], e.[Equipo],
       s.[Marca], s.[Modelo], s.[NumeroSerie], s.[NdeControl]
FROM [Servicio] AS s
LEFT JOIN [Equipos] AS e ON e.[IdEquipos] = s.[IdEquipo]
WHERE s.[Id] = 17095
   OR s.[NumeroSerie] IN ('M15B11090004', 'MG 3358', 'MG3358')
   OR s.[NdeControl] IN ('MG 3358', 'MG3358', '3358')
ORDER BY s.[Id];
```

### Snapshot de NEXORA

El [informe CSV, fila 1162](reportes/os_hasta_2023_presupuesto_no_aplica_20261013.csv) registra la **OS 17095**, ingreso del 28/09/2017, con `MG 3358` y `M15B11090004`. Indica un ingreso posterior el 06/04/2026, última OS 29174 y alquiler a ALCLA.

El [SQL acompañante, líneas 13–15](../sql/ops/presupuesto_no_aplica_os_hasta_2023_aplicar_20261013.sql#L13) documenta que el informe se obtuvo el 13/10/2026 sobre el dump de producción del 12/10/2026 a las 22:30. Es evidencia de ese snapshot, no del estado actual.

El [importador histórico](../etl/sql/import_access_rest.sql#L132) asignaba `ingresos.id` y `device_id` desde el mismo `s.id`. Es compatible con la coincidencia del número 17095 entre OS y ficha, pero el código por sí solo no prueba cuándo se ejecutó ni qué modificaciones posteriores hubo.

## Evidencia de producción del 21/10/2026

Se consultó PostgreSQL del contenedor `nexora-postgres` en SERVERDATA, con `transaction_read_only=on` comprobado. El [estado consultado](reportes/ingresos_identidad_M15B11090004_20261021_readonly.json) quedó registrado a las 09:13:02 y la [auditoría filtrada](reportes/ingresos_identidad_M15B11090004_20261021_audit_readonly.json) a las 09:15:03. Los horarios siguientes corresponden a Buenos Aires, UTC−03:00.

| Fecha y hora | Evidencia | Alcance del hecho comprobado |
| --- | --- | --- |
| 10/04/2026 09:04:24 | Auditoría 28311, `PATCH /api/ingresos/29174/`, HTTP 200 | Se envió `numero_serie=M15B11090004` para esa OS. No acredita que fuera la primera asignación de la serie. |
| 13/10/2026 13:42:50 | `ingresos.fecha_creacion` de la OS 29872 | Fecha de creación de la OS, cuyo ingreso quedó fechado el 13/10/2026. No es un timestamp propio de creación de la ficha de equipo. |
| 13/10/2026 13:43:20 | Auditoría 90961, `POST /api/ingresos/nuevo/lote/`, HTTP 201 | El lote aceptado incluía la serie correcta `M15B11090004`, tipo `Monitor multiparamétrico`, marca 114, modelo 188, `numero_interno` vacío y `otro_equipo_mismo_ns=true`, sin `device_id`. |
| 20/10/2026 15:42:52, 15:43:06 y 15:46:24 | Auditorías 94037, 94038 y 94049, `POST /api/devices/merge/`, HTTP 400 | Hubo intentos rechazados de unificar las fichas 17095 y 29368, en ambos sentidos. Son compatibles con el incidente de las capturas; estos registros no contienen la respuesta detallada del error. |
| 20/10/2026 16:11:21 | Auditoría 94071, `POST /api/devices/merge/`, HTTP 200 | Se solicitó y aceptó unificar con `target_id=29368`, `source_id=17095`, serie `M15B11090004` y MG `MG 3358`. Esta investigación no ejecutó esa fusión. |
| 21/10/2026 09:13:02 | Consulta del estado actual | Sólo existe la ficha 29368 para esta identidad, con serie `M15B11090004`, `MG 3358`, EDAN M3 y tipo `Monitor multiparamétrico` tanto en ficha como en modelo. Figura sin alquiler activo. |

La consulta actual vincula a la ficha 29368 las tres OS 17095, 29174 y 29872. Sus fechas de ingreso son, respectivamente, 28/09/2017, 06/04/2026 y 13/10/2026. La desaparición de la ficha 17095 y el traslado de esas OS son coherentes con la fusión aceptada el 20/10; la **OS 17095 sigue existiendo**, aunque el equipo con ID 17095 ya no exista.

## Conclusión y límites

La serie física llegó correctamente al lote del 13/10. El dato decisivo del payload es que se declaró otro equipo con la misma serie, sin MG ni ID que fijaran la ficha histórica. La comparación anterior de tipos sin equivalencia de tildes explica cómo esa solicitud podía eludir la ficha original y habilitar una segunda. El preflight podía además elegir la coincidencia de mayor ID. Esto identifica un defecto del flujo; no demuestra qué clic produjo el indicador `otro_equipo_mismo_ns` ni quién lo accionó.

Los registros relevantes de auditoría tienen `user_id`, usuario y rol vacíos: no permiten atribuir el alta ni la fusión a una persona. La fecha exacta del `INSERT` de la ficha 29368 tampoco está disponible como metadato propio de `devices`; sí está comprobada la creación de la OS 29872 y la aceptación de su lote.

La fuente Access conserva el alias `mg 3358`; la auditoría de abril y el snapshot posterior ya contienen la serie física. No se ha probado la primera operación que estableció el vínculo MG → N/S. No debe confundirse el equipo #29368 con una OS que tenga el mismo número.

Este informe y las correcciones del árbol de trabajo no acreditan un despliegue. La investigación realizó lecturas, no unificó fichas ni modificó datos de producción o Access. No se incluyen credenciales.

La [consulta de auditoría](../sql/ops/ingresos_identidad_auditoria_20261021.sql) comienza con `BEGIN TRANSACTION READ ONLY` y finaliza con `ROLLBACK`. Los archivos JSON enlazados conservan la evidencia pertinente, sin comentarios de reparación ni equipos ajenos del lote.

## Verificación de las correcciones

Pasaron 107 pruebas del backend con configuración explícita, base de datos dummy y consultas simuladas, y 100 pruebas del frontend relacionadas con identidad, carga y selección de equipos. La compilación local de Vite también terminó correctamente, con salida temporal y sin regenerar el service worker del repositorio. No se ejecutaron pruebas de aplicación en producción ni se desplegó desde esta investigación.
