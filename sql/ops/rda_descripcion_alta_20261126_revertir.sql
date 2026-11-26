-- ============================================================================
-- Revierte rda_descripcion_alta_20261126_aplicar.sql  (Bejerman SEPID, SBDASEP)
-- ----------------------------------------------------------------------------
-- Devuelve a los 8 renglones de baja la descripción que tenían el 26/11/2026 y
-- al renglón del RDA 00004-00005503 (DIA) su signo +1.
--
-- Guardas más estrechas que las de ida: sólo toca un renglón si hoy tiene
-- exactamente la descripción de su alta (o sea, el estado que deja el script
-- de aplicar). Si alguien lo cambió después, aborta sin modificar nada.
--
-- Los literales llevan prefijo N y el archivo va en UTF-8: el canal sube el
-- .ps1 con BOM, así que «alimentación» llega intacto.
-- ============================================================================
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @map TABLE (
  dst_scv INT, dst_reng INT, src_scv INT, src_reng INT,
  old_desc VARCHAR(50), old_cant FLOAT
);
INSERT INTO @map VALUES
  (21171, 3, 18365, 3, N'Calentador humidificador Marbel C-500A', -1),
  (21171, 5, 18365, 2, N'Calentador humidificador Marbel C-500A', -1),
  (21171, 7, 18536, 5, N'Calentador humidificador Marbel C-500A', -1),
  (21171, 9, 18536, 2, N'Calentador humidificador Marbel C-500A', -1),
  (21118, 3, 18866, 2, N'BPAP BMC BPAP G3 B30VT', -1),
  (22407, 4,  8540, 2, N'Bomba de alimentación KANGAROO 224', -1),
  (22407,10,  6555, 2, N'Calentador humidificador BMC CPAP G1 RESMART', -1),
  (20826, 9,  6640,74, N'CPAP Philips Respironics IN 171', 1);

DECLARE @ok INT;
SELECT @ok = COUNT(*)
  FROM @map m
  JOIN dbo.SegDetV dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=m.dst_scv AND dd.sdv_NReng=m.dst_reng
  JOIN dbo.SegDetV ds ON ds.sdvemp_Codigo='SEP' AND ds.sdvsuc_Cod='' AND ds.sdvscv_ID=m.src_scv AND ds.sdv_NReng=m.src_reng
 WHERE dd.sdv_Desc = ds.sdv_Desc
   AND dd.sdv_CantUM1 = -1;

IF @ok <> 8
  THROW 50011, 'Preflight: los 8 renglones no están en el estado que deja el script de aplicar. No se modificó nada.', 1;

BEGIN TRANSACTION;

UPDATE dd
   SET sdv_Desc = m.old_desc,
       -- Sólo el renglón de DIA cambió de signo; los demás conservan su cantidad.
       sdv_CantUM1 = CASE WHEN m.old_cant = 1 THEN 1 ELSE dd.sdv_CantUM1 END,
       sdv_CantUM2 = CASE WHEN m.old_cant = 1 THEN 1 ELSE dd.sdv_CantUM2 END
  FROM @map m
  JOIN dbo.SegDetV dd ON dd.sdvemp_Codigo='SEP' AND dd.sdvsuc_Cod='' AND dd.sdvscv_ID=m.dst_scv AND dd.sdv_NReng=m.dst_reng;

IF @@ROWCOUNT <> 8
  THROW 50012, 'Se esperaban 8 renglones revertidos.', 1;

COMMIT TRANSACTION;
