-- ============================================================================
-- RDA de alquiler que la consulta de cobranzas no cuenta  (Bejerman SEPID, SBDASEP)
-- ----------------------------------------------------------------------------
-- La consulta de equipos alquilados por cliente suma SegDetV.sdv_CantUM1 de los
-- comprobantes con operación ALQ **y scv_ActStock = 1**, agrupando por cliente,
-- artículo, descripción y partida (reproducida sin diferencias contra la corrida
-- dbo.consEspec7520 del 26/11/2026 16:44).
--
-- 1) Cuatro RDA quedaron registrados con ActualizaStock=N (los del talonario 00001
--    que registra NEXORA y un RDA 00004 que salió por el camino viejo de la
--    recuperación). La consulta los ignora y el equipo sigue en poder del cliente.
--    Se marcan con scv_ActStock = 1 (decisión del usuario, 26/11/2026). El stock
--    físico ya estaba bien: lo había puesto un ENT sin cliente. No se crea ningún
--    movimiento.
--
-- 2) Tres renglones de baja llevan una partida distinta de la del alta (las
--    AirSep cargadas en 2024-2025 como N5157539 / N5136295, y «S 1403» contra
--    «51403»). Se les copia la partida y la descripción del renglón de alta, que
--    es lo que agrupa la consulta. El renglón de SIED conserva su movimiento de
--    stock con la partida real (5157539); SegDetV no tiene FK sobre la partida.
--
-- Simulado antes de aplicar: 9 grupos pasan de +1 a 0, desaparece el -1 de SIED
-- y no aparece ningún negativo nuevo.
--
-- Revierte: rda_sin_stock_cobranzas_20261126_revertir.sql
-- ============================================================================
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @flip TABLE (scv INT);
INSERT INTO @flip VALUES
  (21118),   -- RDA 00001-00026571  OXIHC   B3CBE407167
  (21171),   -- RDA 00001-00026573  BRAHIM  D9#1806, D1-1450, D9#1810, D9#1809
  (20826),   -- RDA 00004-00005503  DIA     P129902751147
  (21281);   -- RDA 00001-00026770  SIMPLE  5136295, S 1403

DECLARE @ln TABLE (dst_scv INT, dst_reng INT, old_par VARCHAR(30), src_scv INT, src_reng INT);
INSERT INTO @ln VALUES
  (21281, 3, '5136295', 14218,  4),   -- SIMPLE  <- RTN 00001-00025673  N5136295
  (21281, 5, 'S 1403',  14258,  9),   -- SIMPLE  <- RTN 00001-00025703  51403
  (21117, 4, '5157539',  6544, 56);   -- SIED    <- RTN 00001-00023864  N5157539

DECLARE @ok_flip INT, @ok_ln INT;

SELECT @ok_flip = COUNT(*)
  FROM @flip f
  JOIN dbo.SegCabV c   ON c.scvemp_Codigo='SEP' AND c.scvsuc_Cod='' AND c.scv_ID=f.scv
  JOIN dbo.SegTiposV t ON t.spvemp_Codigo=c.scvemp_Codigo AND t.spvsuc_Cod=c.scvsuc_Cod AND t.spvscv_ID=c.scv_ID
 WHERE t.spvtco_Cod='RDA' AND c.scvtop_Cod='ALQ' AND c.scv_ActStock=0;

SELECT @ok_ln = COUNT(*)
  FROM @ln l
  JOIN dbo.SegDetV dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=l.dst_scv AND dd.sdv_NReng=l.dst_reng
  JOIN dbo.SegCabV cd ON cd.scvemp_Codigo=dd.sdvemp_Codigo AND cd.scvsuc_Cod=dd.sdvsuc_Cod AND cd.scv_ID=dd.sdvscv_ID
  JOIN dbo.SegDetV ds ON ds.sdvemp_Codigo='SEP' AND ds.sdvsuc_Cod='' AND ds.sdvscv_ID=l.src_scv AND ds.sdv_NReng=l.src_reng
  JOIN dbo.SegCabV cs ON cs.scvemp_Codigo=ds.sdvemp_Codigo AND cs.scvsuc_Cod=ds.sdvsuc_Cod AND cs.scv_ID=ds.sdvscv_ID
 WHERE cd.scvtop_Cod='ALQ' AND cs.scvtop_Cod='ALQ' AND cs.scv_ActStock=1
   AND dd.sdv_TipoIt='A' AND ds.sdv_TipoIt='A'
   AND LTRIM(RTRIM(cd.scvcli_Cod))    = LTRIM(RTRIM(cs.scvcli_Cod))
   AND LTRIM(RTRIM(dd.sdvart_CodGen)) = LTRIM(RTRIM(ds.sdvart_CodGen))
   AND LTRIM(RTRIM(dd.sdvstp_Partida)) = l.old_par
   AND dd.sdv_CantUM1 = -1 AND ds.sdv_CantUM1 > 0;

IF @ok_flip <> 4 OR @ok_ln <> 3
  THROW 50021, 'Preflight: los comprobantes no están en el estado esperado. No se modificó nada.', 1;

BEGIN TRANSACTION;

UPDATE dd
   SET sdvstp_Partida = ds.sdvstp_Partida,
       sdv_Desc       = ds.sdv_Desc
  FROM @ln l
  JOIN dbo.SegDetV dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=l.dst_scv AND dd.sdv_NReng=l.dst_reng
  JOIN dbo.SegDetV ds ON ds.sdvemp_Codigo='SEP' AND ds.sdvsuc_Cod='' AND ds.sdvscv_ID=l.src_scv AND ds.sdv_NReng=l.src_reng
 WHERE LTRIM(RTRIM(dd.sdvstp_Partida)) = l.old_par;

IF @@ROWCOUNT <> 3
  THROW 50022, 'Se esperaban 3 renglones con la partida del alta.', 1;

UPDATE c
   SET scv_ActStock = 1
  FROM @flip f
  JOIN dbo.SegCabV c ON c.scvemp_Codigo='SEP' AND c.scvsuc_Cod='' AND c.scv_ID=f.scv
 WHERE c.scv_ActStock = 0 AND c.scvtop_Cod = 'ALQ';

IF @@ROWCOUNT <> 4
  THROW 50023, 'Se esperaban 4 comprobantes marcados con stock.', 1;

COMMIT TRANSACTION;
