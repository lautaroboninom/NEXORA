# Investigación del stock 1409059

Fecha de investigación: 29/10/2026. Entorno: producción, mediante consultas de solo lectura a NEXORA en SERVERDATA y a Bejerman SEPID (SBDASEP). No se ejecutaron pruebas, sincronizaciones forzadas, ajustes ni escrituras en las bases de datos.

Artículo: **1409059 — Compresor MOVIVAC - Mod. WA70DCB12V (chino)**. Identificador local NEXORA: **9312**.

## Resultado

Las **448 unidades** mostradas por NEXORA coinciden con Bejerman: **SAR = 448**, **VAL = 0**, comprometido Bejerman = 0, reservas NEXORA = 0, consumo pendiente = 0 y disponible = 448. SAR corresponde a Sarmiento, Domingo Faustino Sarmiento 4220; VAL corresponde a Valdenegro 4578.

La lectura de NEXORA se verificó con su evidencia de la respuesta SDK del 29/10/2026 a las 12:29:08, hora argentina. La consulta independiente a la tabla Stock de Bejerman confirmó los mismos saldos. La última modificación de stock en Bejerman es del 29/06/2026 a las 12:48:05, usuario SPADM.

## Origen documental

| Fecha | Documento | Registro | Efecto sobre el stock |
| --- | --- | --- | --- |
| 10/05/2026 | FCI 25070306 | Proveedor YLKTEC, Wuhan YLK Technology Co.,Ltd; 500 unidades | No actualiza stock |
| 05/06/2026 | OC 00002-00001471 | Mismo proveedor; 500 unidades | No actualiza stock |
| 29/06/2026, 12:40:35 | RT X 00001-00000535 | Ingreso de 500 unidades en VAL | VAL +500 |
| 29/06/2026, 12:46:57 | TRA 00001539 | Traslado de las 500 unidades de VAL a SAR | VAL -500; SAR +500 |
| 29/06/2026, 12:48:05 | SAL 00000269 | Salida de 52 unidades desde SAR | SAR -52 |

Los horarios corresponden a la modificación registrada de cada comprobante; su fecha de comprobante es el 29/06/2026. Los tres comprobantes de stock figuran con usuario **SPADM**.

**Conciliación: VAL = 500 - 500 = 0. SAR = 500 - 52 = 448. Total = 448.**

En MovStock hay cuatro renglones del artículo, correspondientes únicamente a esos tres comprobantes. No se encontraron movimientos posteriores bajo este código. El artículo no controla partidas ni números de serie y tiene factor de conversión 1.

La factura, la orden de compra y el remito documentan cantidades de 500, pero solamente el remito actualiza existencias. No son tres ingresos de stock.

## Incorporación a NEXORA

La ficha local se creó el **27/10/2026 a las 11:06:13**, hora argentina. El registro de alta la identifica como parte de un alta de producción MoviVac del 27/10/2026.

La conciliación inicial del **27/10/2026 a las 11:09:13** importó VAL = 0 y SAR = 448. Por lo tanto, las 448 unidades ya estaban registradas en Bejerman antes de la incorporación de esta ficha a NEXORA.

No se encontraron presupuestos, movimientos locales de stock, consumos pendientes ni conteos físicos vinculados a esta ficha. La consulta de operaciones se realizó tanto por código de artículo como por identificador local.

## Punto pendiente de respaldo

La salida **SAL 00000269**, cabecera **14540**, renglón **100917**, descuenta 52 unidades. El campo de causa está vacío; la cabecera no identifica cliente ni proveedor. No se encontró un documento de venta vinculado a esa cabecera en SegCabV ni un identificador de importación en CabMovSImport.

Estos datos acreditan la salida registrada, pero no permiten determinar si las 52 unidades se consumieron, se ajustaron por inventario o tuvieron otro destino. Tampoco identifican una OS receptora. La falta de identificador de importación no permite atribuir por sí sola el método de carga.

El saldo registrado cierra sin diferencia entre sistemas. **La existencia física de 448 unidades requiere un conteo o respaldo operativo adicional**; no hay un conteo registrado en NEXORA para este artículo.

## Evidencia

- Stock Bejerman: Stock, artículo 1409059, depósitos VAL y SAR.
- Movimiento de ingreso: CabMovS 14537; MovStock 100912.
- Traslado: CabMovS 14539; MovStock 100915 y 100916.
- Salida: CabMovS 14540; MovStock 100917.
- Compra FCI: SegCabC 8268; SegDetC 32748.
- Orden de compra: SegCabC 8202.
- Remito de compra: SegCabC 8303; SegDetC 32835.
- NEXORA: catalogo_repuestos 9312; repuestos_cambios 631; repuestos_conciliaciones 3.
- Evidencia resumida: investigacion_stock_1409059_20261029_evidencia.json.
- Lecturas de SERVERDATA: auditoria-stock-1409059-20261029.txt y auditoria-stock-1409059-local-20261029.txt, en E:\Datos\NEXORA_Runtime\deploy_logs.
