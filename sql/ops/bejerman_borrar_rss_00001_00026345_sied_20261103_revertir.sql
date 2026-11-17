-- Reversión de bejerman_borrar_rss_00001_00026345_sied_20261103.sql.
--
-- Vuelve a crear en SEPID el RSS R 00001-00026345 de SIED (SegCabV 21100, CabMovS 19357)
-- desde las tablas NEXORA_BKP_20261103_RSS26345_* y saca otra vez B8-0906 de STC.
--
-- Sólo sirve mientras el número 26345 siga libre: una vez registrado el RSS de RVRDS con
-- ese número, esta reversión aborta (no puede haber dos comprobantes con el mismo número).
-- Es un ensayo por defecto (@Apply = 0). Va por el canal corto scripts/samtronic_sql.py.

SET XACT_ABORT ON;
SET NOCOUNT ON;

DECLARE @Apply bit = 0;
DECLARE @ScvId int = 21100;
DECLARE @CmsId int = 19357;
DECLARE @Articulo varchar(20) = '1101003';
DECLARE @Partida varchar(26) = 'B8-0906';
DECLARE @Ahora datetime = CONVERT(datetime, CONVERT(char(19), GETDATE(), 120));

DECLARE @Respaldos int = (
  SELECT COUNT(*) FROM sys.tables
   WHERE name IN (
     'NEXORA_BKP_20261103_RSS26345_SegCabV', 'NEXORA_BKP_20261103_RSS26345_SegCabVAux',
     'NEXORA_BKP_20261103_RSS26345_SegCuoV', 'NEXORA_BKP_20261103_RSS26345_SegTotV',
     'NEXORA_BKP_20261103_RSS26345_SegTiposV', 'NEXORA_BKP_20261103_RSS26345_SegDetV',
     'NEXORA_BKP_20261103_RSS26345_CabMovS', 'NEXORA_BKP_20261103_RSS26345_MovStock'
   )
);
DECLARE @NumeroOcupado int = (
  SELECT COUNT(*) FROM dbo.SegTiposV
   WHERE LTRIM(RTRIM(spvtco_Cod)) = 'RSS' AND LTRIM(RTRIM(spv_Letra)) = 'R'
     AND LTRIM(RTRIM(spv_CodPvt)) = '00001' AND LTRIM(RTRIM(spv_Nro)) = '00026345'
);
DECLARE @IdsOcupados int = (SELECT COUNT(*) FROM dbo.SegCabV WHERE scv_ID = @ScvId)
                         + (SELECT COUNT(*) FROM dbo.CabMovS WHERE cms_ID = @CmsId);
DECLARE @StockParStc decimal(18, 4) = (
  SELECT stp_CantUM1 FROM dbo.StockPar
   WHERE LTRIM(RTRIM(stpart_CodGen)) = @Articulo AND LTRIM(RTRIM(stpdep_Cod)) = 'STC'
     AND LTRIM(RTRIM(stp_Partida)) = @Partida
);

IF @Apply = 0
BEGIN
  SELECT
    CASE
      WHEN @Respaldos = 8 AND @NumeroOcupado = 0 AND @IdsOcupados = 0 AND @StockParStc = 1 THEN 'ENSAYO CORRECTO'
      ELSE 'NO SE PUEDE REVERTIR'
    END AS resultado,
    @Respaldos AS respaldos, @NumeroOcupado AS numero_ocupado, @IdsOcupados AS ids_ocupados,
    @StockParStc AS stockpar_stc;
  RETURN;
END;

IF NOT (@Respaldos = 8 AND @NumeroOcupado = 0 AND @IdsOcupados = 0 AND @StockParStc = 1)
  THROW 51010, N'No se puede revertir: faltan respaldos, el número 26345 ya está usado o B8-0906 no está en STC.', 1;

DECLARE @Tablas TABLE (orden int, tabla sysname, identidad bit);
INSERT INTO @Tablas VALUES
  (1, 'CabMovS', 1), (2, 'MovStock', 1), (3, 'SegCabV', 1), (4, 'SegTiposV', 0),
  (5, 'SegTotV', 0), (6, 'SegCuoV', 0), (7, 'SegCabVAux', 0), (8, 'SegDetV', 1);

BEGIN TRY
  BEGIN TRANSACTION;

  DECLARE @Orden int, @Tabla sysname, @Identidad bit, @Columnas nvarchar(max), @Sql nvarchar(max);
  DECLARE tablas CURSOR LOCAL FAST_FORWARD FOR SELECT orden, tabla, identidad FROM @Tablas ORDER BY orden;
  OPEN tablas;
  FETCH NEXT FROM tablas INTO @Orden, @Tabla, @Identidad;
  WHILE @@FETCH_STATUS = 0
  BEGIN
    SELECT @Columnas = STUFF((
      SELECT ',' + QUOTENAME(c.name)
        FROM sys.columns c
       WHERE c.object_id = OBJECT_ID(N'dbo.' + @Tabla) AND c.is_computed = 0
         AND TYPE_NAME(c.system_type_id) <> 'timestamp'
       ORDER BY c.column_id
         FOR XML PATH(''), TYPE
    ).value('.', 'nvarchar(max)'), 1, 1, '');
    SET @Sql = CASE WHEN @Identidad = 1 THEN N'SET IDENTITY_INSERT dbo.' + QUOTENAME(@Tabla) + N' ON; ' ELSE N'' END
             + N'INSERT INTO dbo.' + QUOTENAME(@Tabla) + N' (' + @Columnas + N') SELECT ' + @Columnas
             + N' FROM dbo.' + QUOTENAME(N'NEXORA_BKP_20261103_RSS26345_' + @Tabla) + N';'
             + CASE WHEN @Identidad = 1 THEN N' SET IDENTITY_INSERT dbo.' + QUOTENAME(@Tabla) + N' OFF;' ELSE N'' END;
    EXEC sp_executesql @Sql;
    FETCH NEXT FROM tablas INTO @Orden, @Tabla, @Identidad;
  END;
  CLOSE tablas;
  DEALLOCATE tablas;

  UPDATE dbo.StockPar
     SET stp_CantUM1 = stp_CantUM1 - 1, stp_CantUM2 = stp_CantUM2 - 1, stp_FecMod = @Ahora
   WHERE LTRIM(RTRIM(stpart_CodGen)) = @Articulo AND LTRIM(RTRIM(stpdep_Cod)) = 'STC'
     AND LTRIM(RTRIM(stp_Partida)) = @Partida;
  UPDATE dbo.Stock
     SET stk_CantUM1 = stk_CantUM1 - 1, stk_CantUM2 = stk_CantUM2 - 1, stk_FecMod = @Ahora
   WHERE LTRIM(RTRIM(stkart_CodGen)) = @Articulo AND LTRIM(RTRIM(stkdep_Cod)) = 'STC';

  IF (SELECT COUNT(*) FROM dbo.SegCabV WHERE scv_ID = @ScvId) <> 1
     OR (SELECT COUNT(*) FROM dbo.SegDetV WHERE sdvscv_ID = @ScvId) <> 2
     OR (SELECT COUNT(*) FROM dbo.MovStock WHERE mstcms_ID = @CmsId) <> 1
     OR (SELECT stp_CantUM1 FROM dbo.StockPar
          WHERE LTRIM(RTRIM(stpart_CodGen)) = @Articulo AND LTRIM(RTRIM(stpdep_Cod)) = 'STC'
            AND LTRIM(RTRIM(stp_Partida)) = @Partida) <> 0
    THROW 51011, N'La verificación interna de la reversión no dio lo esperado. Se revierte todo.', 1;

  COMMIT TRANSACTION;
END TRY
BEGIN CATCH
  IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
  THROW;
END CATCH;
