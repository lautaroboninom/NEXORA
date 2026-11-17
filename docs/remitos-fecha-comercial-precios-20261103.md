# Fecha, comercial y precios de remitos

La carga de remitos manuales nuevos del punto de venta `00001` solicita la fecha
impresa en cada comprobante. Para ventas y cambios de equipos también solicita
el vendedor comercial. La fecha de registro en NEXORA se conserva como dato de
auditoría y no reemplaza la fecha del comprobante enviado a Bejerman.

La asociación de remitos ya emitidos en Bejerman (`00004` y `00007`) mantiene el
comprobante existente. Los reintentos de cargas parciales conservan los remitos
que ya se registraron y sus asignaciones, sin emitirlos otra vez.

La acción **Corregir precio/plazo** sincroniza los precios y descuentos con el
remito de Bejerman antes de confirmar y notificar a Cobranzas. Se verifica la
empresa, el cliente, el comprobante y la correspondencia de cada renglón. Si
el remito está facturado, la distribución es ambigua o la actualización no se
confirma, se devuelve un error y se revierte la corrección local.

La sincronización modifica los importes del comprobante existente y recalcula
sus totales; no reemite el remito ni genera movimientos de stock. Conserva el
tratamiento de IVA de Bejerman y deja información de respaldo y verificación.

El plazo comercial sigue siendo texto libre en NEXORA. No se transforma
automáticamente en un código de condición de venta de Bejerman. La pantalla y
los avisos a Cobranzas distinguen este alcance.

Actualización del 12/11/2026: la corrección también modifica el TC, en un campo
propio. El TC tampoco viaja al remito de Bejerman (el comprobante se emite con
cotización 0), así que NEXORA es la referencia para facturar: el detalle del
remito pendiente en Facturación muestra el plazo comercial, el TC vigente y la
fecha y el autor de la última corrección comercial, y recarga la orden al
abrirse. En órdenes en dólares el TC debe ser un número mayor que cero. El aviso
y el correo a Cobranzas informan el TC anterior y el nuevo cuando alguno existe.
No requiere cambios de estructura en PostgreSQL.

Este cambio no regulariza automáticamente comprobantes históricos: para
corregir una fecha o un vendedor anterior hace falta conocer sus valores reales.
No requiere cambios de estructura en PostgreSQL.

## Validación en desarrollo

- 120 pruebas de backend correctas: metadatos manuales, payloads, precios,
  permisos, avisos, reversión local ante errores y reintentos sin duplicación.
- 20 pruebas de frontend correctas y `npm.cmd run build` satisfactorio.
- Backend ejecutado con fuente actualizada en contenedores locales temporales,
  PostgreSQL exclusivo de pruebas y red interna sin acceso a integraciones.
- Regresión de redondeos comparada con el constructor del SDK para clientes
  con IVA discriminado e incluido, sin conexión a base de datos.
- Consulta de simulación (`apply=False`) correcta en las copias Bejerman TEST
  `SBDPSEP` y `SBDPMGBI`. Evidencia en
  `reportes/remitos_cobranzas_dryrun_20261103.json`.
- Actualización real ensayada en ambas copias TEST dentro de una transacción
  externa, con reversión obligatoria. Se verificaron precios, descuentos y
  totales; después de revertir se confirmó la restauración exacta de todas las
  columnas de cabecera, detalle y totales, sin cambios de stock ni respaldos
  persistentes. Evidencia en
  `reportes/remitos_cobranzas_apply_rollback_test_20261103.json`.
- Sin pruebas ni despliegue en producción. No se modificaron remitos históricos.
