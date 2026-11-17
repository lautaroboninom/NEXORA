-- Borra de SEPID el RSS R 00001-00026345 que NEXORA registró por error para SIED.
--
-- El 02/11/2026 a las 17:17 se usó «Cargar remito» con el número 26345 en la orden OS-29870
-- (SIED, OS 29870, Movi-vac A-550 B8-0906). Ese remito de papel es de RVRDS: la FC A
-- 00002-00000494 del 30/07/2026 dice «Por la reparación - Según RT N° 26345» con las series
-- E2123202226 / H2123218316 (OS 29669 y 29670). El registro creó en Bejerman el comprobante
-- SegCabV 21100 con su comprobante de stock CabMovS 19357 (SAL de B8-0906 en STC).
--
-- Borrar el comprobante devuelve B8-0906 a STC y libera el número para registrarlo a RVRDS.
--
-- Barrido del 03/11/2026 (columnas %scv_ID%, %cms_ID%, %sdv_ID%, %mst_ID%): las únicas filas
-- que referencian el comprobante están en SegCabV, SegCabVAux, SegCuoV, SegTotV, SegTiposV,
-- SegDetV (2), CabMovS y MovStock (1). Orden de borrado según las FK: SegDetV -> MovStock y
-- SegCabV -> CabMovS, así que primero el detalle y la cabecera de venta, después el stock.
--
-- Es un ensayo por defecto (@Apply = 0): devuelve el preflight y no escribe nada. La
-- aplicación real va por el canal corto scripts/samtronic_sql.py, con @Apply = 1 en memoria.
-- Reversión: bejerman_borrar_rss_00001_00026345_sied_20261103_revertir.sql.

SET XACT_ABORT ON;
SET NOCOUNT ON;

DECLARE @Apply bit = 0;
DECLARE @ScvId int = 21100;
DECLARE @CmsId int = 19357;
DECLARE @MstId int = 113857;
DECLARE @Articulo varchar(20) = '1101003';
DECLARE @Partida varchar(26) = 'B8-0906';
DECLARE @Ahora datetime = CONVERT(datetime, CONVERT(char(19), GETDATE(), 120));

-- ---------- PREFLIGHT ----------
DECLARE @Cabecera int = (
  SELECT COUNT(*)
    FROM dbo.SegCabV c
    JOIN dbo.SegTiposV t ON t.spvscv_ID = c.scv_ID
   WHERE c.scv_ID = @ScvId
     AND c.scvcms_ID = @CmsId
     AND LTRIM(RTRIM(t.spvtco_Cod)) = 'RSS'
     AND LTRIM(RTRIM(t.spv_Letra)) = 'R'
     AND LTRIM(RTRIM(t.spv_CodPvt)) = '00001'
     AND LTRIM(RTRIM(t.spv_Nro)) = '00026345'
     AND LTRIM(RTRIM(c.scvcli_Cod)) = 'SIED'
);
DECLARE @Renglones int = (SELECT COUNT(*) FROM dbo.SegDetV WHERE sdvscv_ID = @ScvId);
DECLARE @RenglonEquipo int = (
  SELECT COUNT(*) FROM dbo.SegDetV
   WHERE sdvscv_ID = @ScvId AND sdv_TipoIt = 'A' AND sdvmst_ID = @MstId
     AND LTRIM(RTRIM(sdvart_CodGen)) = @Articulo AND LTRIM(RTRIM(sdvstp_Partida)) = @Partida
     AND LTRIM(RTRIM(sdvdep_Cod)) = 'STC'
);
DECLARE @CabStock int = (SELECT COUNT(*) FROM dbo.CabMovS WHERE cms_ID = @CmsId);
DECLARE @Movimientos int = (SELECT COUNT(*) FROM dbo.MovStock WHERE mstcms_ID = @CmsId);
DECLARE @MovimientoEquipo int = (
  SELECT COUNT(*) FROM dbo.MovStock
   WHERE mst_ID = @MstId AND mstcms_ID = @CmsId
     AND LTRIM(RTRIM(mstart_CodGen)) = @Articulo AND LTRIM(RTRIM(mststp_Partida)) = @Partida
     AND LTRIM(RTRIM(mstdep_Cod)) = 'STC' AND mst_CantUM1 = -1 AND mst_CantUM2 = -1
);
DECLARE @Relaciones int = (
  SELECT COUNT(*) FROM dbo.SegRelDetV r
   WHERE r.srvsdv_ID IN (SELECT sdv_ID FROM dbo.SegDetV WHERE sdvscv_ID = @ScvId)
      OR r.srvsdv_IDOrig IN (SELECT sdv_ID FROM dbo.SegDetV WHERE sdvscv_ID = @ScvId)
);
DECLARE @StockParStc decimal(18, 4) = (
  SELECT stp_CantUM1 FROM dbo.StockPar
   WHERE LTRIM(RTRIM(stpart_CodGen)) = @Articulo AND LTRIM(RTRIM(stpdep_Cod)) = 'STC'
     AND LTRIM(RTRIM(stp_Partida)) = @Partida
);
DECLARE @StockStc decimal(18, 4) = (
  SELECT stk_CantUM1 FROM dbo.Stock
   WHERE LTRIM(RTRIM(stkart_CodGen)) = @Articulo AND LTRIM(RTRIM(stkdep_Cod)) = 'STC'
);

IF @Apply = 0
BEGIN
  SELECT
    CASE
      WHEN @Cabecera = 0 AND @CabStock = 0 AND @StockParStc = 1 THEN 'YA APLICADO'
      WHEN @Cabecera = 1 AND @Renglones = 2 AND @RenglonEquipo = 1 AND @CabStock = 1
           AND @Movimientos = 1 AND @MovimientoEquipo = 1 AND @Relaciones = 0
           AND @StockParStc = 0 THEN 'ENSAYO CORRECTO'
      ELSE 'PREFLIGHT INESPERADO'
    END AS resultado,
    @Cabecera AS cabecera, @Renglones AS renglones, @RenglonEquipo AS renglon_equipo,
    @CabStock AS cab_stock, @Movimientos AS movimientos, @MovimientoEquipo AS movimiento_equipo,
    @Relaciones AS relaciones, @StockParStc AS stockpar_stc, @StockStc AS stock_stc;
  RETURN;
END;

IF @Cabecera = 0 AND @CabStock = 0 AND @StockParStc = 1
  THROW 51000, N'YA APLICADO: el RSS 00001-00026345 de SIED ya no existe y B8-0906 está en STC.', 1;

IF NOT (@Cabecera = 1 AND @Renglones = 2 AND @RenglonEquipo = 1 AND @CabStock = 1
        AND @Movimientos = 1 AND @MovimientoEquipo = 1 AND @Relaciones = 0
        AND @StockParStc = 0 AND @StockStc IS NOT NULL)
  THROW 51001, N'Preflight inesperado. No se borra nada.', 1;

IF OBJECT_ID('dbo.NEXORA_BKP_20261103_RSS26345_SegCabV', 'U') IS NOT NULL
  THROW 51002, N'Ya existen las tablas NEXORA_BKP_20261103_RSS26345_*. Revisar antes de continuar.', 1;

-- ---------- RESPALDO + APLICACIÓN ----------
BEGIN TRY
  BEGIN TRANSACTION;

  IF (SELECT COUNT(*) FROM dbo.SegCabV WITH (UPDLOCK, HOLDLOCK) WHERE scv_ID = @ScvId AND scvcms_ID = @CmsId) <> 1
     OR (SELECT COUNT(*) FROM dbo.MovStock WITH (UPDLOCK, HOLDLOCK) WHERE mstcms_ID = @CmsId) <> 1
     OR (SELECT stp_CantUM1 FROM dbo.StockPar WITH (UPDLOCK, HOLDLOCK)
          WHERE LTRIM(RTRIM(stpart_CodGen)) = @Articulo AND LTRIM(RTRIM(stpdep_Cod)) = 'STC'
            AND LTRIM(RTRIM(stp_Partida)) = @Partida) <> 0
    THROW 51003, N'Los datos cambiaron después del preflight. No se borra nada.', 1;

  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_SegCabV FROM dbo.SegCabV WHERE scv_ID = @ScvId;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_SegCabVAux FROM dbo.SegCabVAux WHERE scxscv_ID = @ScvId;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_SegCuoV FROM dbo.SegCuoV WHERE sovscv_ID = @ScvId;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_SegTotV FROM dbo.SegTotV WHERE stvscv_ID = @ScvId;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_SegTiposV FROM dbo.SegTiposV WHERE spvscv_ID = @ScvId;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_SegDetV FROM dbo.SegDetV WHERE sdvscv_ID = @ScvId;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_CabMovS FROM dbo.CabMovS WHERE cms_ID = @CmsId;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_MovStock FROM dbo.MovStock WHERE mstcms_ID = @CmsId;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_StockPar FROM dbo.StockPar
   WHERE LTRIM(RTRIM(stpart_CodGen)) = @Articulo AND LTRIM(RTRIM(stpdep_Cod)) = 'STC'
     AND LTRIM(RTRIM(stp_Partida)) = @Partida;
  SELECT * INTO dbo.NEXORA_BKP_20261103_RSS26345_Stock FROM dbo.Stock
   WHERE LTRIM(RTRIM(stkart_CodGen)) = @Articulo AND LTRIM(RTRIM(stkdep_Cod)) = 'STC';

  -- La SAL dejó la partida en 0 y el total del artículo en STC un número abajo: se devuelve
  -- la unidad. FecMod sin milisegundos: con milisegundos el SDK no puede volver a tocar la fila.
  UPDATE dbo.StockPar
     SET stp_CantUM1 = stp_CantUM1 + 1, stp_CantUM2 = stp_CantUM2 + 1, stp_FecMod = @Ahora
   WHERE LTRIM(RTRIM(stpart_CodGen)) = @Articulo AND LTRIM(RTRIM(stpdep_Cod)) = 'STC'
     AND LTRIM(RTRIM(stp_Partida)) = @Partida;
  UPDATE dbo.Stock
     SET stk_CantUM1 = stk_CantUM1 + 1, stk_CantUM2 = stk_CantUM2 + 1, stk_FecMod = @Ahora
   WHERE LTRIM(RTRIM(stkart_CodGen)) = @Articulo AND LTRIM(RTRIM(stkdep_Cod)) = 'STC';

  DELETE FROM dbo.SegDetV WHERE sdvscv_ID = @ScvId;
  DELETE FROM dbo.SegCabVAux WHERE scxscv_ID = @ScvId;
  DELETE FROM dbo.SegCuoV WHERE sovscv_ID = @ScvId;
  DELETE FROM dbo.SegTotV WHERE stvscv_ID = @ScvId;
  DELETE FROM dbo.SegTiposV WHERE spvscv_ID = @ScvId;
  DELETE FROM dbo.SegCabV WHERE scv_ID = @ScvId;
  DELETE FROM dbo.MovStock WHERE mstcms_ID = @CmsId;
  DELETE FROM dbo.CabMovS WHERE cms_ID = @CmsId;

  IF (SELECT COUNT(*) FROM dbo.SegCabV WHERE scv_ID = @ScvId) <> 0
     OR (SELECT COUNT(*) FROM dbo.SegDetV WHERE sdvscv_ID = @ScvId) <> 0
     OR (SELECT COUNT(*) FROM dbo.SegTiposV WHERE spvscv_ID = @ScvId) <> 0
     OR (SELECT COUNT(*) FROM dbo.CabMovS WHERE cms_ID = @CmsId) <> 0
     OR (SELECT COUNT(*) FROM dbo.MovStock WHERE mstcms_ID = @CmsId) <> 0
     OR (SELECT COUNT(*) FROM dbo.NEXORA_BKP_20261103_RSS26345_SegDetV) <> 2
     OR (SELECT COUNT(*) FROM dbo.NEXORA_BKP_20261103_RSS26345_MovStock) <> 1
     OR (SELECT stp_CantUM1 FROM dbo.StockPar
          WHERE LTRIM(RTRIM(stpart_CodGen)) = @Articulo AND LTRIM(RTRIM(stpdep_Cod)) = 'STC'
            AND LTRIM(RTRIM(stp_Partida)) = @Partida) <> 1
     OR (SELECT stk_CantUM1 FROM dbo.Stock
          WHERE LTRIM(RTRIM(stkart_CodGen)) = @Articulo AND LTRIM(RTRIM(stkdep_Cod)) = 'STC') <> @StockStc + 1
    THROW 51004, N'La verificación interna no dio lo esperado. Se revierte toda la transacción.', 1;

  COMMIT TRANSACTION;
END TRY
BEGIN CATCH
  IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
  THROW;
END CATCH;
