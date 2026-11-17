# Órdenes de producción MoviVac

La producción de los equipos A-550 (1101003) y A-220 (1101005) usa la receta y las variantes elegidas para calcular componentes. La placa 1416018 no se ofrece como equipo terminado ni admite reserva por este circuito.

## Confirmación y trazabilidad

Al confirmar, la persona técnica carga manualmente un número de serie físico por equipo. La API recibe `{ "series": ["NS1", "NS2"] }`; la cantidad debe coincidir exactamente con la orden. Se conserva la grafía del número ingresado y se usa su forma normalizada solamente para detectar duplicados del mismo artículo. La longitud máxima de la partida se consulta al maestro Bejerman; al 13/11/2026 era de 26 caracteres.

Antes de cualquier movimiento se consulta el maestro del equipo, el historial de partidas y movimientos, la disponibilidad de componentes y la existencia de los números SAL y ENT. También se comprueban las series otra vez inmediatamente antes de la entrada. Si una serie se ocupa o hay discrepancias, la orden queda para revisión y no se envía la entrada.

La confirmación prepara y guarda dos comprobantes independientes: salida SAL de componentes y entrada ENT del equipo terminado, ambos con causa FAB y depósito VAL en la empresa SEPID. La entrada incluye una línea de cantidad 1 por número de serie físico. No crea fichas de inventario de equipos en NEXORA.

El costo de entrada es **cero provisional**, conforme a la indicación del usuario, hasta implementar el costo real de los componentes. Se guarda la metadata `costo_cero_provisional` y el motivo `pendiente_calculo_costo_real_componentes` junto al comprobante; no se presenta como costo real.

La orden solo se confirma cuando los dos comprobantes coinciden con su origen, número, artículo, depósito, partida, causa y cantidades, y se verifican deltas exactos de stock real en ambas unidades. Una barrera durable protege los componentes hasta completar la conciliación. Si el SDK, la base o una lectura fallan, no se reenvía automáticamente ningún comprobante.

## Configuración

`BEJERMAN_PRODUCTION_ENABLED` es independiente de los movimientos generales de repuestos y está deshabilitado por defecto. Para habilitar explícitamente este circuito se requiere también `BEJERMAN_PRODUCTION_CAUSA=FAB`. El catálogo y el preflight informan los bloqueos antes de operar.

En SERVERDATA, el 14/11/2026 se habilitó el circuito con `BEJERMAN_PRODUCTION_ENABLED=1` y `BEJERMAN_PRODUCTION_CAUSA=FAB`. Los movimientos generales de repuestos no se habilitaron. En desarrollo la compuerta sigue apagada por defecto. El ajuste estructural se refleja en `sql/schema.sql` y se aplica mediante `python manage.py apply_production_orders_schema`; el apply comprueba tablas, índices y barreras.

## Conciliación sin reenvíos

Para una orden en `confirmando` o `requiere_revision`, ejecutar la vista previa autorizada con:

```text
python manage.py conciliar_orden_produccion <id> --actor-user-id <id>
```

La opción `--aplicar` persiste la conciliación y libera la barrera únicamente si se acreditan SAL y ENT exactas. El comando consulta y concilia; no emite ni reenvía movimientos. La prueba de recuperación debe hacerse en desarrollo o en un entorno TEST separado, nunca en producción.

## Revisión, validación y despliegue

En la base temporal local se ejecutaron `manage.py check` y `apply_production_orders_schema`. Pasaron 91 pruebas de backend, 19 escenarios de concurrencia y 362 pruebas del frontend integrado; la interfaz compiló 1792 módulos. El checkout compartido también pasó 91 pruebas de backend, 19 escenarios de concurrencia, 222 pruebas de interfaz y una compilación de 1758 módulos. Se construyeron las imágenes de backend y frontend.

El 14/11/2026 se desplegó mediante `scripts/rebuild-prod-serverdata.ps1`. El script reportó éxito, la API quedó saludable y verificó que el runtime permaneciera activo. El apply en producción confirmó las tablas de órdenes, componentes, unidades terminadas, comprobantes y barreras, con 30 triggers durables y 20 triggers de reservas activos. Después del despliegue había cero órdenes, comprobantes y unidades terminadas; no se emitieron movimientos de Bejerman.

Antes del despliegue se guardaron el código y un dump PostgreSQL verificado en `\\SERVERDATA\Datos\NEXORA_Runtime\release_backups\20261114-movivac-budget`. La compuerta está habilitada con causa `FAB`; la operación real requiere datos de receta, disponibilidad y series físicas ingresados por el usuario. No se ejecutaron pruebas funcionales en producción.

La preparación del esquema informó 17 números internos duplicados que siguen pendientes de unificación; no impidieron el release. La imagen frontend se construyó correctamente con `Dockerfile.prod`, que usa Node 20 mientras `package.json` declara Node 22.23.x; esa diferencia de versión queda pendiente de armonizar.
La revisión local también registró una advertencia de chunk principal superior a 500 KB y tres avisos moderados de npm sobre dependencias.
