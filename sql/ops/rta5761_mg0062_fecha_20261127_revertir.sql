-- ============================================================================
-- Revierte rta5761_mg0062_fecha_20261127_aplicar.sql  (Bejerman SEPID, SBDASEP)
-- ----------------------------------------------------------------------------
-- Devuelve el RTA R 00004-00005761 a como lo dejó la emisión del 26/11/2026:
-- fecha 26/11 en cabecera, renglones, totales, cuota y comprobante de stock; las 3
-- leyendas originales (con los 3 blancos finales con que las guardó el SDK); el
-- mensaje de la cabecera; y borra las leyendas 5 a 7. Sólo actúa si todo está
-- exactamente como lo deja el script de aplicar. Archivo en UTF-8.
-- ============================================================================
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @scv INT = 22435, @cms INT = 20886;
DECLARE @fecha DATETIME = '20261118';
DECLARE @emitida DATETIME = '20261126';

DECLARE @ley TABLE (reng SMALLINT, actual NVARCHAR(50) COLLATE DATABASE_DEFAULT, original NVARCHAR(50) COLLATE DATABASE_DEFAULT);
INSERT INTO @ley VALUES
  (1, N'Este RTA no existía: se emitió el 26/11/2026',       N'Se entrega en Alquiler   '),
  (2, N'solo como compensación, sin entrega física,',        N'Regulariza la entrega del 27/10/2026   '),
  (3, N'para no anular la devolución que sí existió.',       N'hecha con el RSS 00004-00005546.   '),
  (5, N'El equipo salió el 27/10/2026 con el RSS',           NULL),
  (6, N'00004-00005546 (reparación), sin alta de alquiler.', NULL),
  (7, N'Devolución: RDA 00004-00005712 del 18/11/2026.',     NULL);

DECLARE @ok_cab INT, @ok_det INT, @ok_ley INT, @ok_tot INT, @ok_cuo INT, @ok_cms INT;

SELECT @ok_cab = COUNT(*) FROM dbo.SegCabV
 WHERE scvemp_Codigo = 'SEP' AND scvsuc_Cod = '' AND scv_ID = @scv AND scvcms_ID = @cms
   AND scv_FEmision = @fecha AND scv_FContab = @fecha AND scv_FIngreso = @fecha AND scv_FEntrega = @fecha
   AND scv_Mens = N'Compensación de alta de alquiler MG 0062';
SELECT @ok_det = COUNT(*) FROM dbo.SegDetV
 WHERE sdvemp_Codigo = 'SEP' AND sdvsuc_Cod = '' AND sdvscv_ID = @scv AND sdv_FContab = @fecha AND sdv_FEntrega = @fecha;
SELECT @ok_ley = COUNT(*) FROM @ley l
  JOIN dbo.SegDetV d ON d.sdvemp_Codigo = 'SEP' AND d.sdvsuc_Cod = '' AND d.sdvscv_ID = @scv AND d.sdv_NReng = l.reng
 WHERE d.sdv_TipoIt = 'L' AND RTRIM(d.sdv_Desc) = l.actual;
SELECT @ok_tot = COUNT(*) FROM dbo.SegTotV
 WHERE stvemp_Codigo = 'SEP' AND stvsuc_Cod = '' AND stvscv_ID = @scv AND stv_FContab = @fecha;
SELECT @ok_cuo = COUNT(*) FROM dbo.SegCuoV
 WHERE sovemp_Codigo = 'SEP' AND sovsuc_Cod = '' AND sovscv_ID = @scv AND sov_FechaVto = @fecha;
SELECT @ok_cms = COUNT(*) FROM dbo.CabMovS
 WHERE cmsemp_Codigo = 'SEP' AND cmssuc_Cod = '' AND cms_ID = @cms AND cms_FComp = @fecha AND cms_FContab = @fecha;

IF @ok_cab <> 1 OR @ok_det <> 7 OR @ok_ley <> 6 OR @ok_tot <> 1 OR @ok_cuo <> 1 OR @ok_cms <> 1
  THROW 50051, 'Preflight: no está en el estado que deja el script de aplicar. No se modificó nada.', 1;

BEGIN TRANSACTION;

DELETE d
  FROM @ley l
  JOIN dbo.SegDetV d ON d.sdvemp_Codigo = 'SEP' AND d.sdvsuc_Cod = '' AND d.sdvscv_ID = @scv AND d.sdv_NReng = l.reng
 WHERE l.original IS NULL AND d.sdv_TipoIt = 'L' AND RTRIM(d.sdv_Desc) = l.actual;
IF @@ROWCOUNT <> 3 THROW 50052, 'Se esperaban 3 leyendas borradas.', 1;

UPDATE d SET sdv_Desc = l.original
  FROM @ley l
  JOIN dbo.SegDetV d ON d.sdvemp_Codigo = 'SEP' AND d.sdvsuc_Cod = '' AND d.sdvscv_ID = @scv AND d.sdv_NReng = l.reng
 WHERE l.original IS NOT NULL AND d.sdv_TipoIt = 'L' AND RTRIM(d.sdv_Desc) = l.actual;
IF @@ROWCOUNT <> 3 THROW 50053, 'Se esperaban 3 leyendas restauradas.', 1;

UPDATE dbo.SegDetV SET sdv_FContab = @emitida, sdv_FEntrega = @emitida
 WHERE sdvemp_Codigo = 'SEP' AND sdvsuc_Cod = '' AND sdvscv_ID = @scv AND sdv_FContab = @fecha;
IF @@ROWCOUNT <> 4 THROW 50054, 'Se esperaban 4 renglones con fecha.', 1;

UPDATE dbo.SegCabV
   SET scv_FEmision = @emitida, scv_FContab = @emitida, scv_FIngreso = @emitida, scv_FEntrega = @emitida,
       scv_Mens = N'Regularización alta de alquiler MG 0062'
 WHERE scvemp_Codigo = 'SEP' AND scvsuc_Cod = '' AND scv_ID = @scv AND scv_FEmision = @fecha;
IF @@ROWCOUNT <> 1 THROW 50055, 'Se esperaba 1 cabecera.', 1;

UPDATE dbo.SegTotV SET stv_FContab = @emitida
 WHERE stvemp_Codigo = 'SEP' AND stvsuc_Cod = '' AND stvscv_ID = @scv AND stv_FContab = @fecha;
IF @@ROWCOUNT <> 1 THROW 50056, 'Se esperaba 1 fila de totales.', 1;

UPDATE dbo.SegCuoV SET sov_FechaVto = @emitida
 WHERE sovemp_Codigo = 'SEP' AND sovsuc_Cod = '' AND sovscv_ID = @scv AND sov_FechaVto = @fecha;
IF @@ROWCOUNT <> 1 THROW 50057, 'Se esperaba 1 cuota.', 1;

UPDATE dbo.CabMovS SET cms_FComp = @emitida, cms_FContab = @emitida
 WHERE cmsemp_Codigo = 'SEP' AND cmssuc_Cod = '' AND cms_ID = @cms AND cms_FComp = @fecha;
IF @@ROWCOUNT <> 1 THROW 50058, 'Se esperaba 1 comprobante de stock.', 1;

COMMIT TRANSACTION;
