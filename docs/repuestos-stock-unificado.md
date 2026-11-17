# Repuestos y stock unificado SEPID

Cada ficha tiene un **tipo de artículo**:

- **Nuevo**: el stock legal está en Bejerman (SEPID, depósitos VAL y SAR) y NEXORA lo
  lee. NEXORA conserva la clasificación oficial, las reservas de presupuestos y los
  movimientos pendientes por separado. VAL es el depósito predeterminado de cada
  compra y renglón de presupuesto.
- **Usado**: el stock existe sólo en NEXORA, en el depósito **Taller**. No se vincula
  con Bejerman (el sincronizador de catálogo nunca lo enlaza) y no se compra.

Categoría, ubicación en depósito y fecha de vencimiento manual ya no se cargan; las
columnas se conservan en la base sin uso. La fecha del último conteo la completa el
conteo.

## Uso

- **Registrar compra** permite cargar varios artículos del mismo comprobante y
  depósito. Preparar y validar conserva un borrador; registrar utiliza el circuito
  COMPRAS RT/MC existente. Si la respuesta es incierta, corresponde verificar el
  mismo ingreso. Nunca crear otro comprobante para resolver un timeout.
- Las compras cargadas en Bejerman se importan al historial por documento y renglón
  remotos. Importarlas no suma stock ni cambia el costo comercial del catálogo.
- **Registrar conteo** ajusta el stock (desde el 30/10/2026; antes era sólo una
  observación):
  - Nuevo: la diferencia contra lo esperado se encola como ENT (sobrante) o SAL
    (faltante) con la causa de conteo físico (`DS`, «Difer. Stock»). Lo esperado es el
    último saldo sincronizado de Bejerman, menos los consumos de NEXORA que todavía no
    salieron, más los ajustes y devoluciones pendientes; así un consumo aprobado no se
    descuenta dos veces. Saldo y pendientes se leen en una sola sentencia, sin consultar
    Bejerman en vivo (desde producción una lectura de depósito tarda 15-60 s), y el
    conteo se rechaza si esa lectura tiene más de 10 minutos o si hay un movimiento sin
    confirmar del artículo.
  - Con partida: se carga la cantidad de cada partida; las que quedan vacías no se
    ajustan y una partida no registrada entra como ENT. Si hay consumos pendientes sin
    partida en ese depósito, primero hay que asignarla.
  - Artículos que en Bejerman no controlan stock: el conteo queda registrado sin
    movimiento. Artículos con factor de conversión distinto de 1 (125 del rubro 12):
    se rechaza, porque el emisor informa UM2 = UM1.
  - Usado: la cantidad contada pasa a ser el stock del taller, con su movimiento local.
  - Un ajuste bloqueado (sin saldo, emisión apagada) se puede descartar desde
    «Movimientos pendientes»; el conteo queda registrado.
- **Fecha de lote**: cada partida con saldo muestra `StockPar.stp_FechVtoIng`, que
  Bejerman usa como vencimiento o, si no se cargó, como fecha de ingreso. Las partidas
  se ordenan de la más antigua a la más nueva y la primera con disponible se marca
  «Usar primero» (también en el selector de partida del presupuesto).
- **Movimientos**: una sola tabla para la ficha y el listado general, con tipo,
  depósito, partida, cantidad con signo, estado (confirmado, pendiente, bloqueado, a
  verificar, taller, histórico) y comprobante o referencia.
- Las fichas nuevas son provisorias. Vincular requiere un artículo único de SEPID;
  un código ocupado por otra ficha requiere revisión, sin fusionar historiales.
  El código local usa los cuatro dígitos del subrubro y tres dígitos consecutivos
  disponibles. Es provisional: si coincide con un artículo de Bejerman, la
  sincronización informa el conflicto y la vinculación debe hacerse explícitamente.
- Los filtros distinguen falta de datos, falta de vínculo y disponibilidad cero.
  El disponible parte del disponible de Bejerman y descuenta reservas NEXORA y
  consumos pendientes que todavía no están reflejados en la lectura legal.

## Presupuestos y movimientos

Los renglones guardados de la última versión pendiente o emitida reservan cantidades
positivas. Las versiones históricas, descuentos negativos, artículos sin control de
stock y órdenes cerradas no reservan. Rechazar o marcar No aplica libera la reserva;
anular copia los renglones y transfiere la reserva a la nueva versión.

Aprobar por NEXORA, por el portal o con Marcar para reparar registra un consumo único
en la misma transacción local. No bloquea la aprobación si falta stock, vínculo o
partida. El panel de movimientos pendientes permite completar las asignaciones.

Los renglones de usados siempre reservan y consumen del Taller: al aprobar se
descuentan en la misma transacción (sin Bejerman) y al anular se reponen, una sola vez
por presupuesto (índice único sobre el movimiento local).

El worker conserva un payload inmutable antes de enviar SAL/ENT, con un IdOrigen
estable. Confirma una cabecera y todos los artículos, depósitos, partidas y cantidades
de ambas unidades mediante lectura posterior. Un resultado incierto queda para
verificación sin reemisión automática. La anulación devuelve únicamente las salidas
propias confirmadas. No se generan salidas ni devoluciones de presupuestos históricos
por instalar esta funcionalidad.

## Configuración y procesos

El servicio Compose `repuestos-sync` ejecuta `run_repuestos_bejerman_sync`.
Consulta stock cada 60 segundos, compras cada 300 segundos y catálogo/subrubros cada
21600 segundos. La lectura completa de compras también concilia modificaciones,
documentos retrofechados y desapariciones; no depende del límite del listado SDK.
Las compras confirmadas solicitan una actualización inmediata.

Variables de desarrollo, exclusivamente para Bejerman TEST:

```dotenv
BEJERMAN_REPUESTOS_SYNC_ENABLED=1
BEJERMAN_REPUESTOS_SQL_ENV=TEST
BEJERMAN_REPUESTOS_SQL_DATABASE=SBDPSEP
BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED=0
```

El WSDL debe ser `Bejerman-SDK-WS-TEST`. El lector rechaza la combinación TEST con
la base legal SBDASEP. Los comandos de prueba usan la base Django descartable;
no se ejecutan pruebas contra producción.

Para desplegar en producción, configurar explícitamente `SQL_ENV=PROD` y
`SQL_DATABASE=SBDASEP` con los nombres completos anteriores. La emisión de consumos
requiere `BEJERMAN_REPUESTOS_MOVEMENTS_ENABLED=1`; la de ajustes por conteo tiene su
propio interruptor, `BEJERMAN_REPUESTOS_CONTEO_EMISSION_ENABLED=1`; la emisión de
compras conserva su habilitación independiente `BEJERMAN_PURCHASE_EMISSION_ENABLED`.
Las causas se configuran con `BEJERMAN_REPUESTOS_CAUSA_EMISION` (REP por defecto, para
consumos) y `BEJERMAN_REPUESTOS_CAUSA_CONTEO` (DS por defecto). Las fechas de lote se
releen cada `BEJERMAN_REPUESTOS_PARTIDAS_SECONDS` (600). El despliegue no cambia las
credenciales ni el WSDL existente.

**Causa de emisión en STOCK.** El importador de movimientos de stock lee la causa de
la clave `Comprobante_CausaEmisión` (con tilde, según el manual del SDK). La clave
`Comprobante_CodigoCausaEmision` es la de ventas y compras: en stock se ignora sin error
y `MovStock.mstcem_Cod` queda vacío. Por eso, hasta el 30/10/2026 ningún movimiento
importado por NEXORA guardó causa (tampoco las bajas `DES`, las altas `ALQ` ni las
correcciones `ERR` de `bejerman_sync.py` y `bejerman_stock_corrections.py`, que siguen
usando la clave de ventas). Repuestos ya usa la clave correcta.

## Esquema y verificación

`apply_repuestos_bejerman_schema` está incluido en `prepare_production_schema`.
Su SQL se distribuye dentro del backend y también está reflejado en `sql/schema.sql`.
La aplicación verifica las tablas, el índice único y las columnas de presupuestos.
No ejecutar el comando histórico de repuestos para reemplazar el maestro: sus semillas
ahora solo completan códigos ausentes.

```powershell
docker compose -f docker-compose.yml exec -T api python manage.py apply_repuestos_bejerman_schema
docker compose -f docker-compose.yml exec -T api python manage.py run_repuestos_bejerman_sync --dry-run
```

La conciliación inicial conserva un reporte de vínculos, conflictos y saldos anteriores.
Si falla una lectura o hay operaciones con resultado incierto, se conserva el último
saldo coherente y se muestra su antigüedad. La cola de equipos y el RSS de entrega del
equipo continúan separados de los consumos de repuestos.

## Aceptación del 22/10/2026

- Compilación de la interfaz y cuatro pruebas de filtros aprobadas.
- 171 pruebas de backend aprobadas sobre una base local `test_` con el esquema real.
- Lecturas y sincronización inicial desde SBDPSEP TEST verificadas.
- Ensayo real de STOCK con el artículo de prueba NXTNPRT en VAL: SAL 98549692 de
  una unidad y ENT 93616155 de una unidad. Ambas cabeceras y sus renglones fueron
  verificados por IdOrigen; el saldo inicial y final fue una unidad.
- La evidencia está en `docs/reportes/repuestos_aceptacion_test_20261022.json`.
- No hubo pruebas ni emisiones en producción. La emisión automática en desarrollo
  permanece deshabilitada; el ensayo utilizó exclusivamente el destino TEST.
- La sesión no contó con navegador automatizable para una inspección visual; se
  verificaron la compilación, los componentes y las respuestas autenticadas de API.

## Nuevos, usados y conteos: aceptación del 30/10/2026

- Ensayo real en Bejerman TEST (SBDPSEP) con el código nuevo, sobre la base local
  `test_nexora_repuestos_validation`: NXTNPRT 1 → 2 → 1 (ENT y SAL por conteo) y MO001
  con una partida existente 1 → 0 (SAL) y una nueva 0 → 1 (ENT), restituidas después.
  Los seis comprobantes quedaron confirmados por IdOrigen, con **causa DS** en
  `MovStock.mstcem_Cod` y sin errores de importación en el log del SDK. La partida
  nueva tomó como fecha de lote la del día (fecha de ingreso). Quedan en SBDPSEP las
  partidas `NXT-CONTEO-144543` y `NXT-CONTEO-144947` de MO001 en VAL con saldo 0. Evidencia:
  `docs/reportes/repuestos_conteo_aceptacion_test_20261030.json`.
- Un primer ensayo con la clave `Comprobante_CodigoCausaEmision` dejó la causa vacía;
  de ahí la corrección de la clave descrita en «Configuración y procesos».
- Migración probada sobre una copia de las tablas de producción (dump del 30/10, 01:30)
  en un Postgres descartable: idempotente, 1031 fichas quedan nuevas y 2 usadas (las
  que decían «usado»), los textos anteriores de tipo se guardan en una fila de
  `repuestos_conciliaciones`, los 50 conteos pasan a `observacion`.
- Sobre esa copia: lectura real de fechas de lote en SBDASEP (971 partidas, todas con
  fecha, 1,5 s), proyección de 734 fichas en 0,13 s, conteo sin partida, por partida y
  de taller, consumo y devolución de un usado en un presupuesto e historial de 500
  movimientos.
- Conteos cargados el 27 y 28/10 (Excel MoviVac, VAL):
  `manage.py ajustar_conteos_historicos_repuestos` (simula por defecto; `--apply`
  encola). Sobre la copia: 35 artículos se ajustan con una única ENT de 49.682,5
  unidades; 11 no controlan stock en Bejerman; 2 conteos duplicados quedan
  reemplazados; 2 artículos quedan para recontar (1409035 batería gel 6V 4AH y 1408001
  vacuómetro) porque tienen consumos de presupuestos pendientes (OS 29869, 29870 y
  29862) que el conteo anterior no consideraba.
- Tests: `test_repuestos_conteos`, `test_repuestos_movimientos` y las clases sin base
  de `test_repuestos_stock_unificado` (45 pruebas) aprobadas. Los módulos con base
  (`test_repuestos_historial`, `test_repuestos_presupuestos` y la clase de foto de
  `test_repuestos_stock_unificado`) se actualizaron pero no se ejecutaron en esta PC;
  el mismo SQL se ejercitó sobre la copia de producción.
- Vista previa de la pantalla (Vite + API simulada) sin errores de consola.
