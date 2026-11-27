-- ============================================================================
-- RTA R 00004-00005761 (MG 0062, DIA): fecha del RDA y aclaración  (Bejerman SEPID, SBDASEP)
-- ----------------------------------------------------------------------------
-- El 26/11/2026 se emitió este RTA para dar el alta de alquiler que nunca se hizo.
-- El equipo había salido el 27/10/2026 con el RSS 00004-00005546, que es de
-- reparación, y volvió el 18/11/2026 con el RDA 00004-00005712: sin alta, esa
-- devolución quedaba en -1 en la consulta de cobranzas. Con fecha 26/11 la
-- historia se leía al revés (la devolución antes que el alta).
--
-- Decisión del usuario (27/11/2026): llevarlo a la fecha del RDA y aclarar en las
-- leyendas que el RTA no existía y que se emitió solo como compensación, para no
-- anular la devolución que sí existió.
--
-- 1) Fecha 18/11/2026 en todas las columnas de fecha del comprobante: SegCabV
--    (emisión, contable, ingreso y entrega), sus 4 renglones (contable y entrega),
--    SegTotV, el vencimiento de la cuota (monto 0) y el comprobante de stock
--    CabMovS. Bejerman guarda sólo el día, sin hora. Mismo mes: el período de DDJJ
--    (01/11/2026) no cambia. Último cierre de stock: 10/01/2023. Las FecMod no se
--    tocan: conservan el momento real de la emisión (26/11/2026 17:40).
-- 2) Leyendas: se reescriben las 3 que van antes del renglón del equipo y se
--    agregan 3 después (renglones 5 a 7), copiando un renglón de leyenda que
--    Bejerman ya aceptó. El renglón del equipo (4) no cambia salvo sus fechas.
-- 3) Mensaje de la cabecera (40 caracteres como máximo).
--
-- Stock: el MovStock (-1 en STL) no tiene fecha propia, toma la de CabMovS. Con el
-- 18/11 STL no queda negativo: la entrada de más en STL es del 29/10.
-- Precedente: en 2026 el talonario 00004 R ya tiene 5 remitos con fecha anterior
-- a la del número previo (hasta 8 días).
--
-- Respaldo: rta5761_mg0062_fecha_20261127_backup.json
-- Revierte: rta5761_mg0062_fecha_20261127_revertir.sql
-- ============================================================================
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @scv INT = 22435, @cms INT = 20886;
DECLARE @fecha DATETIME = '20261118';
DECLARE @emitida DATETIME = '20261126';

-- NVARCHAR con la intercalación de la base: las tildes no dependen de la de tempdb.
DECLARE @ley TABLE (reng SMALLINT, viejo NVARCHAR(50) COLLATE DATABASE_DEFAULT, nuevo NVARCHAR(50) COLLATE DATABASE_DEFAULT);
INSERT INTO @ley VALUES
  (1, N'Se entrega en Alquiler',               N'Este RTA no existía: se emitió el 26/11/2026'),
  (2, N'Regulariza la entrega del 27/10/2026', N'solo como compensación, sin entrega física,'),
  (3, N'hecha con el RSS 00004-00005546.',     N'para no anular la devolución que sí existió.'),
  (5, NULL,                                    N'El equipo salió el 27/10/2026 con el RSS'),
  (6, NULL,                                    N'00004-00005546 (reparación), sin alta de alquiler.'),
  (7, NULL,                                    N'Devolución: RDA 00004-00005712 del 18/11/2026.');

DECLARE @ok_cab INT, @ok_det INT, @ok_ley INT, @ok_tot INT, @ok_cuo INT, @ok_cms INT;

SELECT @ok_cab = COUNT(*)
  FROM dbo.SegCabV c
  JOIN dbo.SegTiposV t ON t.spvemp_Codigo = c.scvemp_Codigo AND t.spvsuc_Cod = c.scvsuc_Cod AND t.spvscv_ID = c.scv_ID
 WHERE c.scvemp_Codigo = 'SEP' AND c.scvsuc_Cod = '' AND c.scv_ID = @scv
   AND t.spvtco_Cod = 'RTA' AND t.spv_Letra = 'R' AND t.spv_CodPvt = '00004' AND t.spv_Nro = '00005761'
   AND LTRIM(RTRIM(c.scvcli_Cod)) = 'DIA' AND c.scvtop_Cod = 'ALQ' AND c.scvcms_ID = @cms
   AND c.scv_FEmision = @emitida AND c.scv_FContab = @emitida AND c.scv_FIngreso = @emitida AND c.scv_FEntrega = @emitida;

SELECT @ok_det = COUNT(*)
  FROM dbo.SegDetV d
 WHERE d.sdvemp_Codigo = 'SEP' AND d.sdvsuc_Cod = '' AND d.sdvscv_ID = @scv
   AND d.sdv_FContab = @emitida AND d.sdv_FEntrega = @emitida;

SELECT @ok_ley = COUNT(*)
  FROM @ley l
  JOIN dbo.SegDetV d ON d.sdvemp_Codigo = 'SEP' AND d.sdvsuc_Cod = '' AND d.sdvscv_ID = @scv AND d.sdv_NReng = l.reng
 WHERE l.viejo IS NOT NULL AND d.sdv_TipoIt = 'L' AND RTRIM(d.sdv_Desc) = l.viejo;

-- El renglón 4 tiene que ser el equipo y no tiene que haber renglones 5 a 7.
IF @ok_det <> 4
   OR NOT EXISTS (SELECT 1 FROM dbo.SegDetV WHERE sdvemp_Codigo = 'SEP' AND sdvsuc_Cod = '' AND sdvscv_ID = @scv
                    AND sdv_NReng = 4 AND sdv_TipoIt = 'A' AND LTRIM(RTRIM(sdvstp_Partida)) = 'M003718740')
   OR EXISTS (SELECT 1 FROM dbo.SegDetV WHERE sdvemp_Codigo = 'SEP' AND sdvsuc_Cod = '' AND sdvscv_ID = @scv AND sdv_NReng > 4)
  SET @ok_det = -1;

SELECT @ok_tot = COUNT(*) FROM dbo.SegTotV
 WHERE stvemp_Codigo = 'SEP' AND stvsuc_Cod = '' AND stvscv_ID = @scv AND stv_FContab = @emitida;

SELECT @ok_cuo = COUNT(*) FROM dbo.SegCuoV
 WHERE sovemp_Codigo = 'SEP' AND sovsuc_Cod = '' AND sovscv_ID = @scv AND sov_FechaVto = @emitida AND sov_Monto = 0;

SELECT @ok_cms = COUNT(*) FROM dbo.CabMovS
 WHERE cmsemp_Codigo = 'SEP' AND cmssuc_Cod = '' AND cms_ID = @cms
   AND cmstco_Cod = 'RTA' AND cms_CodPvt = '00004' AND cms_Nro = '00005761'
   AND cms_FComp = @emitida AND cms_FContab = @emitida;

IF @ok_cab <> 1 OR @ok_det <> 4 OR @ok_ley <> 3 OR @ok_tot <> 1 OR @ok_cuo <> 1 OR @ok_cms <> 1
  THROW 50041, 'Preflight: el RTA 00004-00005761 no está en el estado esperado. No se modificó nada.', 1;

BEGIN TRANSACTION;

UPDATE dbo.SegCabV
   SET scv_FEmision = @fecha, scv_FContab = @fecha, scv_FIngreso = @fecha, scv_FEntrega = @fecha,
       scv_Mens = N'Compensación de alta de alquiler MG 0062'
 WHERE scvemp_Codigo = 'SEP' AND scvsuc_Cod = '' AND scv_ID = @scv AND scv_FEmision = @emitida;
IF @@ROWCOUNT <> 1 THROW 50042, 'Se esperaba 1 cabecera.', 1;

UPDATE dbo.SegDetV
   SET sdv_FContab = @fecha, sdv_FEntrega = @fecha
 WHERE sdvemp_Codigo = 'SEP' AND sdvsuc_Cod = '' AND sdvscv_ID = @scv AND sdv_FContab = @emitida;
IF @@ROWCOUNT <> 4 THROW 50043, 'Se esperaban 4 renglones con fecha.', 1;

UPDATE d
   SET sdv_Desc = l.nuevo
  FROM @ley l
  JOIN dbo.SegDetV d ON d.sdvemp_Codigo = 'SEP' AND d.sdvsuc_Cod = '' AND d.sdvscv_ID = @scv AND d.sdv_NReng = l.reng
 WHERE l.viejo IS NOT NULL AND d.sdv_TipoIt = 'L' AND RTRIM(d.sdv_Desc) = l.viejo;
IF @@ROWCOUNT <> 3 THROW 50044, 'Se esperaban 3 leyendas reescritas.', 1;

-- Renglones 5 a 7: copia del renglón de leyenda 3 (ya con la fecha nueva).
INSERT INTO dbo.SegDetV (
  sdvemp_Codigo, sdvsuc_Cod, sdvscv_ID, sdv_FEntrega, sdv_FContab, sdv_FDDJJ, sdv_IncluDDJJ, sdv_NReng, sdv_TipoIt,
  sdvart_CodGen, sdvart_CodEle1, sdvart_CodEle2, sdvart_CodEle3, sdvcon_Cod, sdvdfi_Cod, sdv_Desc, sdvume_Cod1,
  sdvume_Desc1, sdvume_Cod2, sdvume_Desc2, sdv_CantUM1, sdv_CantUM2, sdv_CantDim1, sdv_CantDim2, sdv_CantDim3,
  sdv_CBonUM1, sdv_CBonUM2, sdv_CRtUM1, sdv_CRtUM2, sdv_CBonRtUM1, sdv_CBonRtUM2, sdv_CFcUM1, sdv_CFcUM2,
  sdv_CBonFcUM1, sdv_CBonFcUM2, sdv_CPendRtUM1, sdv_CPendRtUM2, sdv_CBonPendRtUM1, sdv_CBonPendRtUM2,
  sdv_CPendFcUM1, sdv_CPendFcUM2, sdv_CBonPendFcUM1, sdv_CBonPendFcUM2, sdvbda_Cod, sdv_TasaBon, sdv_ImpBon,
  sdv_PrecioUn, sdvart_TipoTasaVta, sdvtiv_Cod, sdvngr_Cod, sdv_ImpNG, sdv_ImpTot, sdvstp_Partida, sdv_Serie,
  sdv_ActStock, sdv_PesoBr, sdv_CantEnv, sdvdep_Cod, sdv_FactorConv, sdv_PrModif, sdv_PrCosto, sdv_Kit,
  sdv_RengKit, sdv_PorcCalc, sdv_BUso, sdv_LlevaPart, sdv_LlevaSerie, sdvemp_CodigoMS, sdvsuc_CodMS, sdvmst_ID,
  sdvlen_ID, sdv_NoComputable, sdvepp_Codigo, sdv_Leyenda, sdvdi1_cod, sdvdi2_cod, sdv_ImporteDefi, sdv_EsPromo)
SELECT
  m.sdvemp_Codigo, m.sdvsuc_Cod, m.sdvscv_ID, m.sdv_FEntrega, m.sdv_FContab, m.sdv_FDDJJ, m.sdv_IncluDDJJ, l.reng, m.sdv_TipoIt,
  m.sdvart_CodGen, m.sdvart_CodEle1, m.sdvart_CodEle2, m.sdvart_CodEle3, m.sdvcon_Cod, m.sdvdfi_Cod, l.nuevo, m.sdvume_Cod1,
  m.sdvume_Desc1, m.sdvume_Cod2, m.sdvume_Desc2, m.sdv_CantUM1, m.sdv_CantUM2, m.sdv_CantDim1, m.sdv_CantDim2, m.sdv_CantDim3,
  m.sdv_CBonUM1, m.sdv_CBonUM2, m.sdv_CRtUM1, m.sdv_CRtUM2, m.sdv_CBonRtUM1, m.sdv_CBonRtUM2, m.sdv_CFcUM1, m.sdv_CFcUM2,
  m.sdv_CBonFcUM1, m.sdv_CBonFcUM2, m.sdv_CPendRtUM1, m.sdv_CPendRtUM2, m.sdv_CBonPendRtUM1, m.sdv_CBonPendRtUM2,
  m.sdv_CPendFcUM1, m.sdv_CPendFcUM2, m.sdv_CBonPendFcUM1, m.sdv_CBonPendFcUM2, m.sdvbda_Cod, m.sdv_TasaBon, m.sdv_ImpBon,
  m.sdv_PrecioUn, m.sdvart_TipoTasaVta, m.sdvtiv_Cod, m.sdvngr_Cod, m.sdv_ImpNG, m.sdv_ImpTot, m.sdvstp_Partida, m.sdv_Serie,
  m.sdv_ActStock, m.sdv_PesoBr, m.sdv_CantEnv, m.sdvdep_Cod, m.sdv_FactorConv, m.sdv_PrModif, m.sdv_PrCosto, m.sdv_Kit,
  m.sdv_RengKit, m.sdv_PorcCalc, m.sdv_BUso, m.sdv_LlevaPart, m.sdv_LlevaSerie, m.sdvemp_CodigoMS, m.sdvsuc_CodMS, m.sdvmst_ID,
  m.sdvlen_ID, m.sdv_NoComputable, m.sdvepp_Codigo, m.sdv_Leyenda, m.sdvdi1_cod, m.sdvdi2_cod, m.sdv_ImporteDefi, m.sdv_EsPromo
  FROM @ley l
 CROSS JOIN dbo.SegDetV m
 WHERE l.viejo IS NULL
   AND m.sdvemp_Codigo = 'SEP' AND m.sdvsuc_Cod = '' AND m.sdvscv_ID = @scv AND m.sdv_NReng = 3 AND m.sdv_TipoIt = 'L';
IF @@ROWCOUNT <> 3 THROW 50045, 'Se esperaban 3 leyendas agregadas.', 1;

UPDATE dbo.SegTotV SET stv_FContab = @fecha
 WHERE stvemp_Codigo = 'SEP' AND stvsuc_Cod = '' AND stvscv_ID = @scv AND stv_FContab = @emitida;
IF @@ROWCOUNT <> 1 THROW 50046, 'Se esperaba 1 fila de totales.', 1;

UPDATE dbo.SegCuoV SET sov_FechaVto = @fecha
 WHERE sovemp_Codigo = 'SEP' AND sovsuc_Cod = '' AND sovscv_ID = @scv AND sov_FechaVto = @emitida;
IF @@ROWCOUNT <> 1 THROW 50047, 'Se esperaba 1 cuota.', 1;

UPDATE dbo.CabMovS SET cms_FComp = @fecha, cms_FContab = @fecha
 WHERE cmsemp_Codigo = 'SEP' AND cmssuc_Cod = '' AND cms_ID = @cms AND cms_FComp = @emitida;
IF @@ROWCOUNT <> 1 THROW 50048, 'Se esperaba 1 comprobante de stock.', 1;

COMMIT TRANSACTION;
