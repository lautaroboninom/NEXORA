# Cierre del presupuesto antes de liberar

## Incidente y criterio operativo

El 19/10/2026, la consulta de solo lectura en la API activa de SERVERDATA confirmó
que la OS 29868 de SIED estaba reparada, con presupuesto pendiente y garantía de
reparación activada. La regla anterior consideraba la garantía una excepción al
presupuesto y la incluía en «Listos para liberar». Las OS 29887 y 29888 aparecían
por el mismo motivo.

La garantía debe verificarse antes de determinar si corresponde. Cuando entra en
garantía, el circuito indicado por el usuario es emitir un presupuesto de $0 y
aprobarlo. Activar la marca de garantía no reemplaza esos pasos.

## Comportamiento corregido

- La lista y su contador exigen presupuesto cerrado: `aprobado`, `rechazado` o
  `no_aplica` registrado explícitamente para los casos en los que corresponda.
- Presupuesto pendiente, vacío, nulo, anulado, desconocido o emitido sin respuesta
  impide la primera liberación, también en garantía o en trabajos sin cargo.
- El control alcanza la reparación, el control sin defecto y la devolución sin
  reparar. Una resolución cargada anticipadamente tampoco permite saltearlo.
- La salida individual y el lote aplican el mismo control en la API. El frontend
  adelanta el motivo del bloqueo y explica el circuito de garantía por $0.
- Las salidas ya emitidas conservan su reimpresión.
- No se modifican las garantías, los presupuestos ni los estados de las OS.

La regla de septiembre documentada en `liberacion-presupuesto-20260909.md` queda
reemplazada por este criterio en cuanto a las excepciones de presupuesto.

## Verificación local

- 26 pruebas Django de presupuesto, liberación por lote y salida por venta:
  correctas. Son `SimpleTestCase`, con PostgreSQL configurado en un puerto
  inaccesible y sin crear ni usar bases de datos.
- 29 pruebas Node del flujo individual y por lote: correctas. Incluyen la OS
  29868 con presupuesto pendiente, emitido y aprobado por $0.
- Verificación de sintaxis Python, UTF-8 y `git diff --check`.
- Compilación Vite correcta, con salida temporal fuera del repositorio.

## Actualización y consulta operativa en SERVERDATA

Se reconstruyeron y actualizaron únicamente la API y el frontend. Antes de activar
las imágenes se comparó el código Python con el contenedor anterior: solo cambiaban
los archivos de esta corrección. Los cambios simultáneos de otra tarea quedaron
fuera de las imágenes desplegadas. Se conservaron las imágenes anteriores bajo
las etiquetas `nexora-backend:antes-listos-20261019` y
`nexora-frontend:antes-listos-20261019`.

La API quedó saludable; la portada y `/api/health/` respondieron HTTP 200.
Una consulta operativa posterior sobre `servicio_tecnico`, en una transacción con
`transaction_read_only=on`, devolvió únicamente la OS 29508 en la cola. Las OS
29868, 29887 y 29888 conservaron su presupuesto pendiente y quedaron excluidas.
No se aprobó ni modificó ningún presupuesto para corregir el listado.

No hay cambios de estructura de base de datos ni comandos `apply` nuevos.
No se ejecutan pruebas en producción.
