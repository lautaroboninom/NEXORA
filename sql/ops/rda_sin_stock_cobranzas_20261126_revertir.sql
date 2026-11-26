-- ============================================================================
-- Revierte rda_sin_stock_cobranzas_20261126_aplicar.sql  (Bejerman SEPID, SBDASEP)
-- ----------------------------------------------------------------------------
-- Vuelve a marcar los 4 RDA como «sin stock» y devuelve a los 3 renglones su
-- partida y descripción del 26/11/2026. Sólo actúa si todo está exactamente como
-- lo deja el script de aplicar. Literales con prefijo N; archivo en UTF-8.
-- ============================================================================
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @flip TABLE (scv INT);
INSERT INTO @flip VALUES (21118), (21171), (20826), (21281);

DECLARE @ln TABLE (dst_scv INT, dst_reng INT, cur_par VARCHAR(30), old_par VARCHAR(30), old_desc VARCHAR(50));
INSERT INTO @ln VALUES
  (21281, 3, 'N5136295', '5136295', N'Concentrador de oxígeno AirSep NewLife Elite 5L'),
  (21281, 5, '51403',    'S 1403',  N'Concentrador de oxígeno AirSep NewLife Elite 5L'),
  (21117, 4, 'N5157539', '5157539', N'Concentrador de oxígeno AirSep NewLife Elite 5L');

DECLARE @ok_flip INT, @ok_ln INT;
SELECT @ok_flip = COUNT(*) FROM @flip f
  JOIN dbo.SegCabV c ON c.scvemp_Codigo='SEP' AND c.scvsuc_Cod='' AND c.scv_ID=f.scv
 WHERE c.scv_ActStock = 1 AND c.scvtop_Cod = 'ALQ';
SELECT @ok_ln = COUNT(*) FROM @ln l
  JOIN dbo.SegDetV dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=l.dst_scv AND dd.sdv_NReng=l.dst_reng
 WHERE LTRIM(RTRIM(dd.sdvstp_Partida)) = l.cur_par;

IF @ok_flip <> 4 OR @ok_ln <> 3
  THROW 50031, 'Preflight: no está en el estado que deja el script de aplicar. No se modificó nada.', 1;

BEGIN TRANSACTION;

UPDATE dd
   SET sdvstp_Partida = l.old_par,
       sdv_Desc       = l.old_desc
  FROM @ln l
  JOIN dbo.SegDetV dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=l.dst_scv AND dd.sdv_NReng=l.dst_reng
 WHERE LTRIM(RTRIM(dd.sdvstp_Partida)) = l.cur_par;
IF @@ROWCOUNT <> 3 THROW 50032, 'Se esperaban 3 renglones revertidos.', 1;

UPDATE c SET scv_ActStock = 0
  FROM @flip f
  JOIN dbo.SegCabV c ON c.scvemp_Codigo='SEP' AND c.scvsuc_Cod='' AND c.scv_ID=f.scv
 WHERE c.scv_ActStock = 1;
IF @@ROWCOUNT <> 4 THROW 50033, 'Se esperaban 4 comprobantes revertidos.', 1;

COMMIT TRANSACTION;
