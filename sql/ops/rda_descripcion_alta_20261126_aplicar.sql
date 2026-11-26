-- ============================================================================
-- Bajas de alquiler con otra descripción que su alta  (Bejerman SEPID, SBDASEP)
-- ----------------------------------------------------------------------------
-- La consulta de cobranzas de equipos en alquiler suma SegDetV.sdv_CantUM1 de
-- los comprobantes con operación ALQ y agrupa por cliente, artículo,
-- DESCRIPCIÓN DEL RENGLÓN y partida. Estos 8 renglones de baja (RDA) llevan un
-- texto distinto al del alta, así que el +1 y el -1 quedan en dos filas y el
-- equipo sigue figurando en poder del cliente.
--
-- Origen: desde el 19/10/2026 NEXORA armaba la descripción del RDA con su
-- propio rótulo (tipo + marca + modelo) en vez de copiar la del alta.
-- Barrido histórico completo del 26/11/2026: son los únicos 8 casos en las dos
-- empresas (MGBIO: ninguno).
--
-- Qué hace: copia en cada renglón de baja la descripción literal de su renglón
-- de alta (sin pasar texto por el canal: se copia dentro de SQL). En el RDA
-- 00004-00005503 (DIA, P129902751147) además corrige el signo: quedó en +1 y
-- la devolución va en -1. Ese RDA no generó movimiento de stock (el stock lo
-- puso el ENT 00029889), así que el signo no toca stock.
--
-- Revierte: rda_descripcion_alta_20261126_revertir.sql
-- ============================================================================
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @map TABLE (
  dst_scv INT, dst_reng INT,      -- renglón de baja (RDA)
  src_scv INT, src_reng INT,      -- renglón de alta (RTA/RTN) del que se copia
  fix_sign BIT
);
INSERT INTO @map VALUES
  (21171, 3, 18365, 3, 0),   -- BRAHIM   D9#1806      RDA 00001-00026573 <- RTA 00004-00004931
  (21171, 5, 18365, 2, 0),   -- BRAHIM   D1-1450      RDA 00001-00026573 <- RTA 00004-00004931
  (21171, 7, 18536, 5, 0),   -- BRAHIM   D9#1810      RDA 00001-00026573 <- RTA 00004-00004970
  (21171, 9, 18536, 2, 0),   -- BRAHIM   D9#1809      RDA 00001-00026573 <- RTA 00004-00004970
  (21118, 3, 18866, 2, 0),   -- OXIHC    B3CBE407167  RDA 00001-00026571 <- RTA 00001-00026390
  (22407, 4,  8540, 2, 0),   -- DAMI     T9026269     RDA 00004-00005746 <- RTN 00001-00024367
  (22407,10,  6555, 2, 0),   -- DAMI     CSX1881K184  RDA 00004-00005746 <- RTN 00001-00023880
  (20826, 9,  6640,74, 1);   -- DIA      P129902751147 RDA 00004-00005503 <- RTN 00001-00023839

DECLARE @ok INT;
SELECT @ok = COUNT(*)
  FROM @map m
  JOIN dbo.SegDetV  dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=m.dst_scv AND dd.sdv_NReng=m.dst_reng
  JOIN dbo.SegCabV  cd ON cd.scvemp_Codigo=dd.sdvemp_Codigo AND cd.scvsuc_Cod=dd.sdvsuc_Cod AND cd.scv_ID=dd.sdvscv_ID
  JOIN dbo.SegTiposV td ON td.spvemp_Codigo=cd.scvemp_Codigo AND td.spvsuc_Cod=cd.scvsuc_Cod AND td.spvscv_ID=cd.scv_ID
  JOIN dbo.SegDetV  ds ON ds.sdvemp_Codigo='SEP' AND ds.sdvsuc_Cod='' AND ds.sdvscv_ID=m.src_scv AND ds.sdv_NReng=m.src_reng
  JOIN dbo.SegCabV  cs ON cs.scvemp_Codigo=ds.sdvemp_Codigo AND cs.scvsuc_Cod=ds.sdvsuc_Cod AND cs.scv_ID=ds.sdvscv_ID
 WHERE td.spvtco_Cod = 'RDA'
   AND cd.scvtop_Cod = 'ALQ' AND cs.scvtop_Cod = 'ALQ'
   AND dd.sdv_TipoIt = 'A' AND ds.sdv_TipoIt = 'A'
   AND LTRIM(RTRIM(cd.scvcli_Cod))     = LTRIM(RTRIM(cs.scvcli_Cod))
   AND LTRIM(RTRIM(dd.sdvart_CodGen))  = LTRIM(RTRIM(ds.sdvart_CodGen))
   AND LTRIM(RTRIM(dd.sdvstp_Partida)) = LTRIM(RTRIM(ds.sdvstp_Partida))
   AND ds.sdv_CantUM1 > 0
   AND dd.sdv_Desc <> ds.sdv_Desc
   AND ((m.fix_sign = 0 AND dd.sdv_CantUM1 = -1)
     OR (m.fix_sign = 1 AND dd.sdv_CantUM1 = 1 AND dd.sdv_CantUM2 = 1));

IF @ok <> 8
  THROW 50001, 'Preflight: no son exactamente 8 renglones en el estado esperado. No se modificó nada.', 1;

BEGIN TRANSACTION;

UPDATE dd
   SET sdv_Desc = ds.sdv_Desc
  FROM @map m
  JOIN dbo.SegDetV dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=m.dst_scv AND dd.sdv_NReng=m.dst_reng
  JOIN dbo.SegDetV ds ON ds.sdvemp_Codigo='SEP' AND ds.sdvsuc_Cod='' AND ds.sdvscv_ID=m.src_scv AND ds.sdv_NReng=m.src_reng;

IF @@ROWCOUNT <> 8
  THROW 50002, 'Se esperaban 8 descripciones actualizadas.', 1;

UPDATE dd
   SET sdv_CantUM1 = -1, sdv_CantUM2 = -1
  FROM @map m
  JOIN dbo.SegDetV dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=m.dst_scv AND dd.sdv_NReng=m.dst_reng
 WHERE m.fix_sign = 1 AND dd.sdv_CantUM1 = 1 AND dd.sdv_CantUM2 = 1;

IF @@ROWCOUNT <> 1
  THROW 50003, 'Se esperaba 1 signo corregido.', 1;

COMMIT TRANSACTION;
