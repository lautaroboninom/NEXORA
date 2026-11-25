-- Maestro de códigos (Z:\Servicio Tecnico\MAESTRO DE CODIGOS .xlsx, 27/01/2026): NEXORA consistente con Bejerman y con el maestro. 19/11/2026.
-- Pedido del jefe el 19/11/2026: «solucionalo todo, dejalo consistente con Bejerman y con lo que te pasé en el Excel; hacelo
-- retroactivo donde sea necesario». Sigue a presupuestos_viejos_reasignar_20261119_aplicar.sql.
--
-- Qué hace (sólo NEXORA; en Bejerman no se toca nada acá):
--   1) Fichas duplicadas de un mismo artículo de Bejerman: la ficha local pasa toda su historia (presupuestos, cargas,
--      movimientos, proveedores, fotos técnicas y consumos bloqueados) a la ficha vinculada y se da de baja:
--      ME-061→ME061, ME-087→ME087, ME-086, MP-047→MP047, PS-062→PS052, SC-108→SW001, PS-025→1514001, ME-020→1514010,
--      ME-075 (pila CR1632)→ME097, 1517003→RD001 y 1517004→RD002 (rodamientos de biela), FI-002→1208008.
--   2) Fichas unidas por código a otro artículo de Bejerman: la pieza de NEXORA pasa a su artículo verdadero o a un código
--      propio, y el artículo de Bejerman queda en su ficha con su nombre, stock y compras. Filtro externo JAY-5Q (1208002
--      era el HME Besmed → 1208014), placa Longfian (1502011 era la del BMC 5A → 1502023), placa G2 T-25T (1502010 →
--      1502027), prolongador Magnamed (1218009 → 1218012), y las SP de Inogen (SP507, SP516, SP701, SP709, SP802, SP805,
--      SP814, SP816, SP817), sensores 1212005/1212025/1212026, filtro Konsung (1517002 → 1208056) y cable 1409037.
--   3) Fichas con un código del maestro que eran otra pieza: la pieza cambia a un código con el criterio de Bejerman
--      (subrubro + número libre en NEXORA, SEPID y MG BIO) y el código del maestro queda para su pieza.
--   4) Labio y flapper de la bomba de vacío MOTORCOM: 1421001/1420001 (subrubros que no existen) → 1514022/1514023.
--   5) Artículos «mal creados» de Bejerman: se dan de baja en NEXORA (sin uso).
--   Los presupuestos cerrados conservan su descripción y su precio; los movidos cambian de ficha y de código. A las cargas
--   tocadas se les sube «revision» (no «scope_revision»).
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: maestro_codigos_20261119_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  malas text;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Maestro de códigos 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF to_regclass('public.ops_bkp_20261119_maestro') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo ops_bkp_20261119_maestro.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Presupuestos viejos reasignados 19/11/2026%') <> 2 THEN
    RAISE EXCEPTION 'Falta la corrección anterior (presupuestos_viejos_reasignar_20261119_aplicar.sql).';
  END IF;
  IF (SELECT dolar_ars FROM repuestos_config ORDER BY id LIMIT 1) IS DISTINCT FROM 1520 THEN
    RAISE EXCEPTION 'El dólar de repuestos_config ya no es 1.520.';
  END IF;
  SELECT string_agg(e.id::text, ', ') INTO malas
    FROM (VALUES
      (8405, 'ME-061', TRUE, NULL, 'BATERIA GEL 12V 2,9 A'),
      (9269, 'ME061', TRUE, 'ME061', 'Bateria de gel 12V 2,9A'),
      (194, 'ME-081', TRUE, NULL, 'BATERIA 6V 2,9 A/H'),
      (8380, 'ME-087', TRUE, NULL, 'BATERIA GEL 12V 1,3 AH'),
      (9272, 'ME087', TRUE, 'ME087', 'Batería gel 12V 1,3AH'),
      (8210, 'ME-086', TRUE, NULL, 'BATERIA GEL 6V 1,2 AH'),
      (9271, 'ME086', TRUE, 'ME086', 'Batería gel 6V 1,2AH'),
      (2193, 'MP-047', TRUE, NULL, 'SOPORTE PLASTICO EN 3D VALVULA REG. DE VACIO(REPARACION)'),
      (9288, 'MP047', TRUE, 'MP047', 'Soporte Valvula de Vacio Movi Vac(Reparacion)'),
      (4185, 'PS-062', TRUE, NULL, 'SOPORTE RUEDAS LONGFIAN JAY-5'),
      (9289, 'PS052', TRUE, 'PS052', 'Soporte ruedas JAY-5'),
      (124, 'SC-108', FALSE, NULL, 'LLAVE ENCENDIDO LONGFIAN JA5-5/JAY-5Q'),
      (9294, 'SW001', TRUE, 'SW001', 'Llave de encendido Concentrador LONGFIAN'),
      (135, 'PS-025', FALSE, NULL, 'COMPRESOR COMPLETO LONGFIAN JAY-5Q'),
      (567, '1514001', TRUE, '1514001', 'Compresor LONGFIAN JAY-5Q / JAY-5AW'),
      (136, 'ME-020', FALSE, NULL, 'COMPRESOR COMPLETO LONGFIAN JAY-5'),
      (9250, '1514010', TRUE, '1514010', 'Compresor LONGFIAN JAY-5'),
      (193, 'ME-075', TRUE, NULL, 'CR1632 POLYWACH'),
      (9282, 'ME097', TRUE, 'ME097', 'PILA LITIO CR-1632'),
      (9275, 'ME090', TRUE, 'ME090', 'Pila botón CR1220'),
      (8915, '1517003', TRUE, NULL, 'RODAMIENTO BIELA LONGFIAN JAY-5/JAY-10'),
      (9290, 'RD001', TRUE, 'RD001', 'Rodamiento 30 x 55 SKF'),
      (8916, '1517004', TRUE, NULL, 'RODAMIENTO BIELA LONGFIAN JAY-5Q'),
      (9291, 'RD002', TRUE, 'RD002', 'Rodamiento 26x9x8'),
      (8920, '1208002', TRUE, '1208002', 'FILTRO EXTERNO LONGFIAN JAY-5Q/KONSUNG'),
      (8262, '1208014', FALSE, '1208014', 'Filtro de aire externo JAY5Q / KSOC5'),
      (9141, '1502011', TRUE, '1502011', 'PLACA CONTROL JAY-5/5Q'),
      (7861, '1502023', TRUE, NULL, 'PLACA CONTROL LONGFIAN JAY5/5Q'),
      (87, 'SP516', TRUE, 'SP516', 'FILTRO CPAP  BPAP BMC'),
      (495, '1208010', TRUE, '1208010', 'Filtro de aire CPAP/BPAP GI BMC Genérico'),
      (68, 'FI-002', TRUE, NULL, 'FILTRO CONCENTRADOR EVERFLOW ORIGINAL'),
      (2113, '1208008', TRUE, '1208008', 'Filtro de aire interno EVERFLO original 1038831'),
      (205, 'SP701', TRUE, 'SP701', 'Fuente de alimentación de AC Inogen G4'),
      (641, '1213044', TRUE, '1213044', 'Fuente de alimentación de AC Inogen G4 BA-401'),
      (204, 'SP816', TRUE, 'SP816', 'Fuente de alimentación DC Inogen One G3, G4, G5'),
      (554, '1213043', TRUE, '1213043', 'Fuente de aliment. DC Inogen One G3'),
      (210, 'SP709', TRUE, 'SP709', 'Kit de compresor p/Inogen At Home'),
      (593, '1510002', TRUE, '1510002', 'Kit de compresor p/Inogen At Home SP-615'),
      (212, 'SP805', TRUE, 'SP805', 'Kit de interfaz de usuario compatible c/conc. G4'),
      (4306, 'SP719', TRUE, 'SP719', 'Interfaz de usuario G4'),
      (2217, 'SP802', TRUE, 'SP802', 'FILTRO CPAP SERIE M (KIT 2 FILTROS)'),
      (83, 'SP817', TRUE, 'SP817', 'FILTRO CPAP SERIE M (KIT 2 FILTROS)'),
      (8913, '1517002', TRUE, '1517002', 'filtro konsung'),
      (8698, '1208054', FALSE, '1208054', 'Filtro interno p/concentrador KSOC-5'),
      (64, '1409037', TRUE, '1409037', 'CABLE DOBLE8'),
      (3825, '1508001', TRUE, '1508001', 'Cable de alimentación 220v tipo 8'),
      (9280, 'ME095', TRUE, 'ME095', 'Cable interlock tipo "8"  2x075'),
      (3345, '1201034', FALSE, '1201034', 'Para reutilizar'),
      (7899, '1218009', TRUE, '1218009', 'PROLONGADOR DE SENSOR DE FLUJO/PRESIÓN MAGNAMED'),
      (7863, '1502010', TRUE, '1502010', 'PLACA PRINCIPAL G2 T-25T PARA BMC'),
      (517, '1208042', FALSE, '1208042', 'FILTRO SILENCIADOR P/CONCENTRADOR EVER FLO'),
      (82, 'SP507', TRUE, 'SP507', 'FILTRO PART.MEDIAS CONC.REPIRONICS MILLENIUM (EXTERNO)'),
      (33, 'SP814', TRUE, 'SP814', 'PLACA DE CONTROL B-25S G2S'),
      (7892, '1212025', TRUE, '1212025', 'SENSOR O2% ALTO FLUJO'),
      (7872, '1212026', TRUE, '1212026', 'SENSOR DISTAL MAGNAMED'),
      (3579, '1212005', TRUE, '1212005', 'Sensor de sat. c/broche NELLCOR pediátrico 315P'),
      (7, 'SC-101', TRUE, NULL, 'PLACA PRINCIPAL BPAP 25A & 25T'),
      (8, 'SC-104', TRUE, NULL, 'PLACA PRINCIPAL BPAP 30T'),
      (2198, 'MP-013', TRUE, NULL, 'PLACA DE CONTROL'),
      (157, 'PS-050', TRUE, NULL, 'CAMISAS COMPRESOR THOMAS 2619/2669 X 2 UNIDADES'),
      (158, 'PS-051', TRUE, NULL, 'CAMISAS COMPRESOR THOMAS 2650 X 2 UNIDADES'),
      (8701, '1421001', TRUE, NULL, 'LABIO DE BOMBA DE VACIO MOTORCOM'),
      (2183, '1420001', TRUE, NULL, 'FLAPPER BOMBA DE VACIO MOVI VAC'),
      (122, 'MP-016', TRUE, NULL, 'BASE CONCENTRADOR LONGFIAN JAY 5-Q'),
      (2200, 'MP-015', TRUE, NULL, 'GUIA CALIBRACION'),
      (190, 'MP-042', TRUE, NULL, 'MANIJA VOLCABLE P/VALVULA SUPERIOR CON ESPINA'),
      (149, 'PS-021', TRUE, NULL, 'TRABA SOPORTE DE MASTIL'),
      (2202, 'PM-003', TRUE, NULL, 'SOPORTE MARBEL PARA MASTIL'),
      (9264, 'FL001', TRUE, 'FL001', 'Articulo mal creado'),
      (9267, 'LA003', TRUE, 'LA003', 'Articulo mal creado'),
      (9279, 'ME094', TRUE, 'ME094', 'Articulo mal creado'),
      (4177, 'PS054', TRUE, 'PS054', 'Articulo cabiado de codigo'),
      (8914, '1514004', TRUE, '1514004', 'Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW'),
      (9320, '1416025', TRUE, '1416025', 'CABLEADO LLAVE DE ENCENDIDO'),
      (9312, '1409059', TRUE, '1409059', 'Compresor MOVIVAC - Mod. WA70DCB12V (chino)')
    ) AS e(id, codigo, activo, bej, nombre)
    LEFT JOIN catalogo_repuestos c ON c.id = e.id
   WHERE c.id IS NULL OR c.codigo <> e.codigo OR c.activo <> e.activo OR c.bejerman_codigo IS DISTINCT FROM e.bej OR c.nombre <> e.nombre;
  IF malas IS NOT NULL THEN
    RAISE EXCEPTION 'Estas fichas cambiaron desde el relevamiento: %', malas;
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3911,3989,4005,4019,4100,4104,4122,4236,4255,4282,4280,4342,4333,4345,4336,4338,4383,4385,4387,4472,4535,4651) AND repuesto_id = 8405) <> 22 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 8405.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8405 AND id NOT IN (3911,3989,4005,4019,4100,4104,4122,4236,4255,4282,4280,4342,4333,4345,4336,4338,4383,4385,4387,4472,4535,4651)) THEN
    RAISE EXCEPTION 'La ficha 8405 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE id IN (188,521,858,907,919) AND repuesto_id = 8405) <> 5 THEN
    RAISE EXCEPTION 'Cambiaron las filas de technical_intervention_items de la ficha 8405.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8405 AND id NOT IN (188,521,858,907,919)) THEN
    RAISE EXCEPTION 'La ficha 8405 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (231,296,303,332,353,356,369,370,371,432,469,470,471,472,478,479,480,484,485,486,488,542,563) AND repuesto_id = 8405) <> 23 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 8405.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8405 AND id NOT IN (231,296,303,332,353,356,369,370,371,432,469,470,471,472,478,479,480,484,485,486,488,542,563)) THEN
    RAISE EXCEPTION 'La ficha 8405 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3736) AND repuesto_id = 194) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 194.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (1) AND repuesto_id = 194) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 194.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3770,3932,3948,3943,4150,4590,4600,4837) AND repuesto_id = 8380) <> 8 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 8380.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8380 AND id NOT IN (3770,3932,3948,3943,4150,4590,4600,4837)) THEN
    RAISE EXCEPTION 'La ficha 8380 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE id IN (213,518,523,1157) AND repuesto_id = 8380) <> 4 THEN
    RAISE EXCEPTION 'Cambiaron las filas de technical_intervention_items de la ficha 8380.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8380 AND id NOT IN (213,518,523,1157)) THEN
    RAISE EXCEPTION 'La ficha 8380 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (166,230,252,253,254,288,290,374,545) AND repuesto_id = 8380) <> 9 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 8380.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8380 AND id NOT IN (166,230,252,253,254,288,290,374,545)) THEN
    RAISE EXCEPTION 'La ficha 8380 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3813,3820,3883,4518) AND repuesto_id = 2193) <> 4 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 2193.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 2193 AND id NOT IN (3813,3820,3883,4518)) THEN
    RAISE EXCEPTION 'La ficha 2193 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 2193) THEN
    RAISE EXCEPTION 'La ficha 2193 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (196,203,243,508) AND repuesto_id = 2193) <> 4 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 2193.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 2193 AND id NOT IN (196,203,243,508)) THEN
    RAISE EXCEPTION 'La ficha 2193 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 4185) THEN
    RAISE EXCEPTION 'La ficha 4185 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 4185) THEN
    RAISE EXCEPTION 'La ficha 4185 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 4185) THEN
    RAISE EXCEPTION 'La ficha 4185 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_proveedores WHERE id IN (577) AND repuesto_id = 4185) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_proveedores de la ficha 4185.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3830,4013) AND repuesto_id = 124) <> 2 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 124.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 124 AND id NOT IN (3830,4013)) THEN
    RAISE EXCEPTION 'La ficha 124 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 124) THEN
    RAISE EXCEPTION 'La ficha 124 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (76,154,326,502) AND repuesto_id = 124) <> 4 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 124.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 124 AND id NOT IN (76,154,326,502)) THEN
    RAISE EXCEPTION 'La ficha 124 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (4372,4179,4615,4622) AND repuesto_id = 135) <> 4 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 135.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 135 AND id NOT IN (4372,4179,4615,4622)) THEN
    RAISE EXCEPTION 'La ficha 135 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 135) THEN
    RAISE EXCEPTION 'La ficha 135 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (388,561) AND repuesto_id = 135) <> 2 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 135.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 135 AND id NOT IN (388,561)) THEN
    RAISE EXCEPTION 'La ficha 135 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (4155) AND repuesto_id = 136) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 136.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 136 AND id NOT IN (4155)) THEN
    RAISE EXCEPTION 'La ficha 136 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 136) THEN
    RAISE EXCEPTION 'La ficha 136 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (52) AND repuesto_id = 136) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 136.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 136 AND id NOT IN (52)) THEN
    RAISE EXCEPTION 'La ficha 136 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3922,4627) AND repuesto_id = 193) <> 2 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 193.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 193 AND id NOT IN (3922,4627)) THEN
    RAISE EXCEPTION 'La ficha 193 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 193) THEN
    RAISE EXCEPTION 'La ficha 193 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 193) THEN
    RAISE EXCEPTION 'La ficha 193 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3764,3829,4060,4055,4435,4331,4444,4431,4812,4885) AND repuesto_id = 8915) <> 10 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 8915.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8915 AND id NOT IN (3764,3829,4060,4055,4435,4331,4444,4431,4812,4885)) THEN
    RAISE EXCEPTION 'La ficha 8915 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE id IN (63,113,132,250,329,369,393,404,420,427,450,557,612,715,764,774,789,798,1090,1147) AND repuesto_id = 8915) <> 20 THEN
    RAISE EXCEPTION 'Cambiaron las filas de technical_intervention_items de la ficha 8915.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8915 AND id NOT IN (63,113,132,250,329,369,393,404,420,427,450,557,612,715,764,774,789,798,1090,1147)) THEN
    RAISE EXCEPTION 'La ficha 8915 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (165,233,330,334,337,495,539) AND repuesto_id = 8915) <> 7 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 8915.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8915 AND id NOT IN (165,233,330,334,337,495,539)) THEN
    RAISE EXCEPTION 'La ficha 8915 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_proveedores WHERE id IN (959) AND repuesto_id = 8915) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_proveedores de la ficha 8915.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (4588) AND repuesto_id = 8916) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 8916.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8916 AND id NOT IN (4588)) THEN
    RAISE EXCEPTION 'La ficha 8916 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE id IN (492,639,739,833) AND repuesto_id = 8916) <> 4 THEN
    RAISE EXCEPTION 'Cambiaron las filas de technical_intervention_items de la ficha 8916.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8916 AND id NOT IN (492,639,739,833)) THEN
    RAISE EXCEPTION 'La ficha 8916 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (544) AND repuesto_id = 8916) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 8916.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8916 AND id NOT IN (544)) THEN
    RAISE EXCEPTION 'La ficha 8916 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (4924) AND repuesto_id = 8920) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 8920.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8920 AND id NOT IN (4924)) THEN
    RAISE EXCEPTION 'La ficha 8920 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE id IN (126,172,176,211,257,364,386,436,442,476,495,501,507,527,547,633,641,669,674,693,698,741,803,809,814,817,821,835,895,947,954,1189) AND repuesto_id = 8920) <> 32 THEN
    RAISE EXCEPTION 'Cambiaron las filas de technical_intervention_items de la ficha 8920.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8920 AND id NOT IN (126,172,176,211,257,364,386,436,442,476,495,501,507,527,547,633,641,669,674,693,698,741,803,809,814,817,821,835,895,947,954,1189)) THEN
    RAISE EXCEPTION 'La ficha 8920 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8920) THEN
    RAISE EXCEPTION 'La ficha 8920 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3613) AND repuesto_id = 9141) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 9141.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 9141 AND id NOT IN (3613)) THEN
    RAISE EXCEPTION 'La ficha 9141 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE id IN (241,748) AND repuesto_id = 9141) <> 2 THEN
    RAISE EXCEPTION 'Cambiaron las filas de technical_intervention_items de la ficha 9141.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 9141 AND id NOT IN (241,748)) THEN
    RAISE EXCEPTION 'La ficha 9141 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 9141) THEN
    RAISE EXCEPTION 'La ficha 9141 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE id IN (3929) AND repuesto_id = 87) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de quote_items de la ficha 87.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 87 AND id NOT IN (3929)) THEN
    RAISE EXCEPTION 'La ficha 87 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 87) THEN
    RAISE EXCEPTION 'La ficha 87 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (284) AND repuesto_id = 87) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 87.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 87 AND id NOT IN (284)) THEN
    RAISE EXCEPTION 'La ficha 87 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 68) THEN
    RAISE EXCEPTION 'La ficha 68 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 68) THEN
    RAISE EXCEPTION 'La ficha 68 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (170) AND repuesto_id = 68) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 68.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 68 AND id NOT IN (170)) THEN
    RAISE EXCEPTION 'La ficha 68 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 205) THEN
    RAISE EXCEPTION 'La ficha 205 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 205) THEN
    RAISE EXCEPTION 'La ficha 205 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (135,136) AND repuesto_id = 205) <> 2 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 205.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 205 AND id NOT IN (135,136)) THEN
    RAISE EXCEPTION 'La ficha 205 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 204) THEN
    RAISE EXCEPTION 'La ficha 204 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 204) THEN
    RAISE EXCEPTION 'La ficha 204 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (93) AND repuesto_id = 204) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 204.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 204 AND id NOT IN (93)) THEN
    RAISE EXCEPTION 'La ficha 204 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 210) THEN
    RAISE EXCEPTION 'La ficha 210 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 210) THEN
    RAISE EXCEPTION 'La ficha 210 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (82) AND repuesto_id = 210) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 210.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 210 AND id NOT IN (82)) THEN
    RAISE EXCEPTION 'La ficha 210 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 212) THEN
    RAISE EXCEPTION 'La ficha 212 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 212) THEN
    RAISE EXCEPTION 'La ficha 212 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (132) AND repuesto_id = 212) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 212.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 212 AND id NOT IN (132)) THEN
    RAISE EXCEPTION 'La ficha 212 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 2217) THEN
    RAISE EXCEPTION 'La ficha 2217 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 2217) THEN
    RAISE EXCEPTION 'La ficha 2217 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_movimientos WHERE id IN (141) AND repuesto_id = 2217) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de repuestos_movimientos de la ficha 2217.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 2217 AND id NOT IN (141)) THEN
    RAISE EXCEPTION 'La ficha 2217 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8913) THEN
    RAISE EXCEPTION 'La ficha 8913 tiene filas nuevas en quote_items: relevar de nuevo.';
  END IF;
  IF (SELECT COUNT(*) FROM technical_intervention_items WHERE id IN (697) AND repuesto_id = 8913) <> 1 THEN
    RAISE EXCEPTION 'Cambiaron las filas de technical_intervention_items de la ficha 8913.';
  END IF;
  IF EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8913 AND id NOT IN (697)) THEN
    RAISE EXCEPTION 'La ficha 8913 tiene filas nuevas en technical_intervention_items: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8913) THEN
    RAISE EXCEPTION 'La ficha 8913 tiene filas nuevas en repuestos_movimientos: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(COALESCE(q.technical_snapshot->'items','[]'::jsonb)) e
              WHERE e->>'repuesto_id' IN ('68','87','124','135','136','193','204','205','210','212','2193','2217','4185','8380','8405','8913','8915','8916','8920','9141') AND q.id NOT IN (16105,16115,16109,16120)) THEN
    RAISE EXCEPTION 'Hay otra foto técnica con alguna de las fichas que se vacían: relevar de nuevo.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(q.technical_snapshot->'items') e
                  WHERE q.id = 16105 AND jsonb_typeof(q.technical_snapshot->'items') = 'array' AND e->>'repuesto_id' = '8915') THEN
    RAISE EXCEPTION 'La foto técnica del presupuesto 16105 cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(q.technical_snapshot->'items') e
                  WHERE q.id = 16115 AND jsonb_typeof(q.technical_snapshot->'items') = 'array' AND e->>'repuesto_id' = '8915') THEN
    RAISE EXCEPTION 'La foto técnica del presupuesto 16115 cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(q.technical_snapshot->'items') e
                  WHERE q.id = 16109 AND jsonb_typeof(q.technical_snapshot->'items') = 'array' AND e->>'repuesto_id' = '8380') THEN
    RAISE EXCEPTION 'La foto técnica del presupuesto 16109 cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(q.technical_snapshot->'items') e
                  WHERE q.id = 16120 AND jsonb_typeof(q.technical_snapshot->'items') = 'array' AND e->>'repuesto_id' = '8920') THEN
    RAISE EXCEPTION 'La foto técnica del presupuesto 16120 cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o
                  WHERE o.id = 8 AND o.quote_id = 16001 AND o.tipo = 'consumo' AND o.estado = 'blocked'
                    AND jsonb_array_length(o.request_payload->'items') = 1
                    AND (o.request_payload->'items'->0->>'repuesto_id')::int = 193
                    AND COALESCE((o.request_payload->'items'->0->>'vinculado')::boolean, FALSE) = FALSE
                    AND NOT EXISTS (SELECT 1 FROM jsonb_each(COALESCE(o.response_payload->'documents','{}'::jsonb)) d
                                     WHERE d.value->>'status' IN ('sending','uncertain','confirmed'))) THEN
    RAISE EXCEPTION 'El consumo 8 del presupuesto 16001 cambió.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o
                  WHERE o.id = 21 AND o.quote_id = 16109 AND o.tipo = 'consumo' AND o.estado = 'blocked'
                    AND jsonb_array_length(o.request_payload->'items') = 1
                    AND (o.request_payload->'items'->0->>'repuesto_id')::int = 8380
                    AND COALESCE((o.request_payload->'items'->0->>'vinculado')::boolean, FALSE) = FALSE
                    AND NOT EXISTS (SELECT 1 FROM jsonb_each(COALESCE(o.response_payload->'documents','{}'::jsonb)) d
                                     WHERE d.value->>'status' IN ('sending','uncertain','confirmed'))) THEN
    RAISE EXCEPTION 'El consumo 21 del presupuesto 16109 cambió.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o, jsonb_array_elements(COALESCE(o.request_payload->'items','[]'::jsonb)) e
              WHERE o.estado NOT IN ('succeeded','cancelled') AND o.id NOT IN (8,21, 22)
                AND e->>'repuesto_id' IN ('7','8','33','68','82','83','87','122','124','135','136','149','157','158','190','193','204','205','210','212','517','2183','2193','2198','2200','2202','2217','3579','4185','7863','7872','7892','7899','8380','8405','8701','8913','8915','8916','8920','9141')) THEN
    RAISE EXCEPTION 'Hay otro movimiento de stock pendiente con alguna de estas fichas: revisarlo antes.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE UPPER(BTRIM(codigo)) IN ('1218012','1502027','1208067','1208065','1208066','1502028','1212029','1212030','1212031','1502029','1502030','1502031','1514020','1514021','1514022','1514023','1517016','1517017','1517018','1517019','1517020','1208056')
                OR UPPER(BTRIM(COALESCE(bejerman_codigo,''))) IN ('1218012','1502027','1208067','1208065','1208066','1502028','1212029','1212030','1212031','1502029','1502030','1502031','1514020','1514021','1514022','1514023','1517016','1517017','1517018','1517019','1517020','1208056')) THEN
    RAISE EXCEPTION 'Algún código nuevo ya está usado.';
  END IF;
  IF (SELECT string_agg(codigo || '=' || id, ',' ORDER BY codigo) FROM catalogo_repuestos WHERE codigo IN ('1208042','1218009','1502010'))
     IS DISTINCT FROM '1208042=517,1218009=7899,1502010=7863' THEN
    RAISE EXCEPTION 'Los códigos 1208042, 1218009 o 1502010 los tiene otra ficha.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE codigo IN ('MP-013','MP-015','MP-016','MP-042','PS-021','PS-050','PS-051','PM-003','SC-104')) <> 9
     OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE codigo IN ('MP-013','MP-015','MP-016','MP-042','PS-021','PS-050','PS-051','PM-003','SC-104') AND id NOT IN (2198,2200,122,190,149,157,158,2202,8)) THEN
    RAISE EXCEPTION 'Los códigos del maestro que se liberan los tiene otra ficha.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_stock_bejerman WHERE repuesto_id = 7899) <> 32
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7899 AND partida = '') <> 30
     OR (SELECT COUNT(*) FROM repuestos_stock_bejerman WHERE repuesto_id = 7863) <> 3
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7863 AND partida = '') <> 3
     OR (SELECT COUNT(*) FROM repuestos_stock_bejerman WHERE repuesto_id = 517) <> 2
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 517 AND partida = '') <> 2
     OR (SELECT COUNT(*) FROM repuestos_partidas_bejerman WHERE repuesto_id = 7899) <> 30
     OR (SELECT COUNT(*) FROM repuestos_partidas_bejerman WHERE repuesto_id = 7863) <> 1
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 7899 AND article_code = '1218009') <> 31
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 7863 AND article_code = '1502010') <> 2
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id = 517 AND article_code = '1208042') <> 2
     OR EXISTS (SELECT 1 FROM repuestos_compras_historial WHERE repuesto_id IN (7899, 7863, 517, 82, 83, 33, 7892, 7872, 3579)
                 AND article_code NOT IN ('1218009','1502010','1208042'))
     OR EXISTS (SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id IN (82, 83, 33, 7892, 7872, 3579) AND stock_real <> 0)
     OR EXISTS (SELECT 1 FROM repuestos_partidas_bejerman WHERE repuesto_id IN (82, 83, 33, 7892, 7872, 3579)) THEN
    RAISE EXCEPTION 'El stock, las partidas o las compras de Bejerman de las fichas que se desvinculan cambiaron.';
  END IF;
  IF EXISTS (SELECT 1 FROM production_component_guards WHERE order_id IS NOT NULL) THEN
    RAISE EXCEPTION 'Hay componentes de producción en revisión: esperar a que se liberen.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM technical_catalog_requests WHERE id = 81 AND resolved_catalog_id = 68) THEN
    RAISE EXCEPTION 'La solicitud 81 cambió.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_stock_local WHERE repuesto_id IN (8405,194,8380,2193,124,135,136,193,8915,8916,8920,9141,87,68,205,204,210,212,2217,8913)) THEN
    RAISE EXCEPTION 'Alguna ficha que se vacía tiene stock local por depósito: revisarlo antes.';
  END IF;
END
$$;

-- Respaldo de las filas tal como estaban, para la reversión exacta.
CREATE TABLE ops_bkp_20261119_maestro (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261119_maestro
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c WHERE id IN (7,8,33,64,68,82,83,87,122,124,135,136,149,157,158,190,193,194,204,205,210,212,495,517,554,567,593,641,2113,2183,2193,2198,2200,2202,2217,3345,3579,3825,4177,4185,4306,7861,7863,7872,7892,7899,8210,8262,8380,8405,8698,8701,8913,8914,8915,8916,8920,9141,9250,9264,9267,9269,9271,9272,9275,9279,9280,9282,9288,9289,9290,9291,9294,9312,9320)
UNION ALL
SELECT 'quote_items', id, to_jsonb(t) FROM quote_items t WHERE id IN (3613,3736,3764,3770,3813,3820,3829,3830,3883,3911,3922,3929,3932,3943,3948,3989,4005,4013,4019,4055,4060,4100,4104,4122,4150,4155,4179,4236,4255,4280,4282,4331,4333,4336,4338,4342,4345,4372,4383,4385,4387,4431,4435,4444,4472,4518,4535,4588,4590,4600,4615,4622,4627,4651,4812,4837,4885,4924)
UNION ALL
SELECT 'technical_intervention_items', id, to_jsonb(t) FROM technical_intervention_items t WHERE id IN (63,113,126,132,172,176,188,211,213,241,250,257,329,364,369,386,393,404,420,427,436,442,450,476,492,495,501,507,518,521,523,527,547,557,612,633,639,641,669,674,693,697,698,715,739,741,748,764,774,789,798,803,809,814,817,821,833,835,858,895,907,919,947,954,1090,1147,1157,1189)
UNION ALL
SELECT 'repuestos_movimientos', id, to_jsonb(t) FROM repuestos_movimientos t WHERE id IN (1,52,76,82,93,132,135,136,141,154,165,166,170,196,203,230,231,233,243,252,253,254,284,288,290,296,303,326,330,332,334,337,353,356,369,370,371,374,388,432,469,470,471,472,478,479,480,484,485,486,488,495,502,508,539,542,544,545,561,563)
UNION ALL
SELECT 'repuestos_proveedores', id, to_jsonb(t) FROM repuestos_proveedores t WHERE id IN (568,569,577,959)
UNION ALL
SELECT 'quotes', id, jsonb_build_object('id', id, 'technical_snapshot', technical_snapshot) FROM quotes WHERE id IN (16105,16115,16109,16120)
UNION ALL
SELECT 'repuestos_presupuesto_operaciones', id, to_jsonb(t) FROM repuestos_presupuesto_operaciones t WHERE id IN (8,21)
UNION ALL
SELECT 'technical_catalog_requests', id, to_jsonb(t) FROM technical_catalog_requests t WHERE id = 81
UNION ALL
SELECT 'technical_interventions', ingreso_id, jsonb_build_object('revision', revision)
  FROM technical_interventions WHERE ingreso_id IN (SELECT DISTINCT ingreso_id FROM technical_intervention_items WHERE id IN (63,113,126,132,172,176,188,211,213,241,250,257,329,364,369,386,393,404,420,427,436,442,450,476,492,495,501,507,518,521,523,527,547,557,612,633,639,641,669,674,693,697,698,715,739,741,748,764,774,789,798,803,809,814,817,821,833,835,858,895,907,919,947,954,1090,1147,1157,1189))
UNION ALL
SELECT 'repuestos_stock_bejerman', ROW_NUMBER() OVER (ORDER BY repuesto_id, deposito, partida), to_jsonb(s)
  FROM repuestos_stock_bejerman s WHERE repuesto_id IN (7899, 7863, 517, 82,83,33,7892,7872,3579)
UNION ALL
SELECT 'repuestos_partidas_bejerman', ROW_NUMBER() OVER (ORDER BY repuesto_id, deposito, partida), to_jsonb(p)
  FROM repuestos_partidas_bejerman p WHERE repuesto_id IN (7899, 7863)
UNION ALL
SELECT 'repuestos_compras_historial', ROW_NUMBER() OVER (ORDER BY remote_document_id, remote_line_id), to_jsonb(h)
  FROM repuestos_compras_historial h WHERE repuesto_id IN (7899, 7863, 517);

-- 1) Recodificaciones en el lugar: la ficha conserva su historia; las que estaban unidas a otro artículo se desvinculan.
UPDATE catalogo_repuestos SET codigo = '1218012', subrubro_codigo = '1218', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1218009 a 1218012 el 19/11/2026: el 1218009 de Bejerman es el prolongador de SpO2 Konsung CS01 (con sus 30 en stock y sus compras, ahora en su propia ficha). Este prolongador Magnamed no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 7899 AND codigo = '1218009';
UPDATE catalogo_repuestos SET codigo = '1502027', subrubro_codigo = '1502', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = -3, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1502010 a 1502027 el 19/11/2026: el 1502010 de Bejerman es la placa base del concentrador BMC S01 5B (sus 3 en stock y sus compras pasaron a su propia ficha). Esta placa del BPAP G2 T-25T no tiene artículo en Bejerman. Stock local -3, el saldo de sus egresos.', updated_at = NOW() WHERE id = 7863 AND codigo = '1502010';
UPDATE catalogo_repuestos SET codigo = '1208067', subrubro_codigo = '1208', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1208042 a 1208067 el 19/11/2026: el 1208042 de Bejerman es la carcasa del cuerpo del filtro del compresor Inogen G3 (SP-516), que ahora tiene su propia ficha con sus 2 en stock y sus compras. Este filtro silenciador Everflo no tiene artículo en Bejerman y sigue dado de baja.', updated_at = NOW() WHERE id = 517 AND codigo = '1208042';
UPDATE catalogo_repuestos SET codigo = '1208065', subrubro_codigo = '1208', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de SP507 a 1208065 el 19/11/2026: SP507 es en Bejerman el filtro del compresor del Inogen G3. Este filtro de partículas medias del Millennium no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 82 AND codigo = 'SP507';
UPDATE catalogo_repuestos SET codigo = '1208066', subrubro_codigo = '1208', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = 10, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de SP817 a 1208066 el 19/11/2026: SP817 es en Bejerman un repuesto del Inogen G5. Este kit de filtros del CPAP Philips Respironics serie M no tiene artículo en Bejerman. Reúne a la ficha duplicada SP802 (id 2217), que tenía el mismo nombre: su ajuste de +10 del 26/01/2026 pasó acá. Stock local 10, el saldo de sus movimientos.', updated_at = NOW() WHERE id = 83 AND codigo = 'SP817';
UPDATE catalogo_repuestos SET codigo = '1502028', subrubro_codigo = '1502', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de SP814 a 1502028 el 19/11/2026: SP814 es en Bejerman la placa base del Inogen G5. Esta placa del BPAP G2S B-25S no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 33 AND codigo = 'SP814';
UPDATE catalogo_repuestos SET codigo = '1212029', subrubro_codigo = '1212', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1212025 a 1212029 el 19/11/2026: el 1212025 de Bejerman es el micrófono de ronquido de polígrafo. Este sensor de O2 de alto flujo no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 7892 AND codigo = '1212025';
UPDATE catalogo_repuestos SET codigo = '1212030', subrubro_codigo = '1212', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = -1, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1212026 a 1212030 el 19/11/2026: el 1212026 de Bejerman es el sensor de flujo por termistor de polígrafo. Este sensor distal Magnamed no tiene artículo en Bejerman. Stock local -1, el saldo de su ajuste.', updated_at = NOW() WHERE id = 7872 AND codigo = '1212026';
UPDATE catalogo_repuestos SET codigo = '1212031', subrubro_codigo = '1212', bejerman_codigo = NULL, bejerman_descripcion = NULL, bejerman_controla_stock = NULL, bejerman_controla_partida = NULL, bejerman_factor_conversion = NULL, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1212005 a 1212031 el 19/11/2026: el 1212005 de Bejerman es el sensor de conexión directa al Nellcor N395. Este sensor pediátrico 315P no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 3579 AND codigo = '1212005';
UPDATE catalogo_repuestos SET codigo = '1502029', subrubro_codigo = '1502', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de SC-101 a 1502029 el 19/11/2026: en el maestro de códigos SC-101 es la placa electrónica del MoviVac (en Bejerman, 1416018). Esta placa BPAP no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 7 AND codigo = 'SC-101';
UPDATE catalogo_repuestos SET codigo = '1502030', subrubro_codigo = '1502', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de SC-104 a 1502030 el 19/11/2026: en el maestro de códigos SC-104 es la placa de la llave de encendido del A-550. Esta placa BPAP no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 8 AND codigo = 'SC-104';
UPDATE catalogo_repuestos SET codigo = '1502031', subrubro_codigo = '1502', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de MP-013 a 1502031 el 19/11/2026: en el maestro de códigos MP-013 es la carcasa superior de la base Marbel 320. Ficha genérica: se usó para placas de MoviVac A-500 y de Konsung KSOC-5; conviene separarla por equipo.', updated_at = NOW() WHERE id = 2198 AND codigo = 'MP-013';
UPDATE catalogo_repuestos SET codigo = '1514020', subrubro_codigo = '1514', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de PS-050 a 1514020 el 19/11/2026: en el maestro de códigos PS-050 es el soporte superior del compresor del A-220. Estas camisas Thomas no tienen artículo en Bejerman.', updated_at = NOW() WHERE id = 157 AND codigo = 'PS-050';
UPDATE catalogo_repuestos SET codigo = '1514021', subrubro_codigo = '1514', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de PS-051 a 1514021 el 19/11/2026: en el maestro de códigos PS-051 es el soporte inferior del compresor del A-220. Estas camisas Thomas no tienen artículo en Bejerman.', updated_at = NOW() WHERE id = 158 AND codigo = 'PS-051';
UPDATE catalogo_repuestos SET codigo = '1514022', subrubro_codigo = '1514', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1421001 a 1514022 el 19/11/2026: el subrubro 1421 no existe en Bejerman. En el maestro de códigos es el LA-003; su artículo LA003 de Bejerman quedó como «Articulo mal creado». Va junto a los demás labios de compresor (1514) y se da de alta en Bejerman con este código.', updated_at = NOW() WHERE id = 8701 AND codigo = '1421001';
UPDATE catalogo_repuestos SET codigo = '1514023', subrubro_codigo = '1514', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1420001 a 1514023 el 19/11/2026: el subrubro 1420 no existe en Bejerman. En el maestro de códigos es el FL-001; su artículo FL001 de Bejerman quedó como «Articulo mal creado». Va junto a las piezas internas de compresor (1514) y se da de alta en Bejerman con este código. Multiplicador 3 por ser pieza interna de la bomba (regla del jefe, 19/11/2026).', updated_at = NOW() WHERE id = 2183 AND codigo = '1420001';
UPDATE catalogo_repuestos SET codigo = '1517016', subrubro_codigo = '1517', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de MP-016 a 1517016 el 19/11/2026: en el maestro de códigos MP-016 es la carcasa inferior de la base Marbel grande. Esta base Longfian no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 122 AND codigo = 'MP-016';
UPDATE catalogo_repuestos SET codigo = '1517017', subrubro_codigo = '1517', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de MP-015 a 1517017 el 19/11/2026: en el maestro de códigos MP-015 es la carcasa superior de la base Marbel grande. Esta pieza no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 2200 AND codigo = 'MP-015';
UPDATE catalogo_repuestos SET codigo = '1517018', subrubro_codigo = '1517', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de MP-042 a 1517018 el 19/11/2026: en el maestro de códigos MP-042 es la carcasa superior del C-600. Esta manija no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 190 AND codigo = 'MP-042';
UPDATE catalogo_repuestos SET codigo = '1517019', subrubro_codigo = '1517', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de PS-021 a 1517019 el 19/11/2026: en el maestro de códigos PS-021 es el soporte base del A-600. Esta traba no tiene artículo en Bejerman.', updated_at = NOW() WHERE id = 149 AND codigo = 'PS-021';
UPDATE catalogo_repuestos SET codigo = '1517020', subrubro_codigo = '1517', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de PM-003 a 1517020 el 19/11/2026: en el maestro de códigos PM-003 es la grampa soporte para respirador del C-500. Confirmar si este soporte es el «SOPORTE MASTIL PLEGADO COMPLETO» (1419001) o el SC-010.', updated_at = NOW() WHERE id = 2202 AND codigo = 'PM-003';
DELETE FROM repuestos_stock_bejerman WHERE repuesto_id IN (82,83,33,7892,7872,3579) AND stock_real = 0;

-- 2) Fichas de los artículos de Bejerman que estaban unidos a otra pieza.
INSERT INTO catalogo_repuestos
  (codigo, nombre, bejerman_codigo, bejerman_descripcion, bejerman_controla_stock, bejerman_controla_partida,
   bejerman_factor_conversion, subrubro_codigo, tipo_articulo, estado, costo_moneda, costo_usd, costo_neto,
   stock_on_hand, stock_min, activo, notas, updated_at)
VALUES
  ('1218009', 'Prolongador de SpO2 KONSUNG CS01', '1218009', 'Prolongador de spo2 Konsung CS01', TRUE, TRUE, 1.000000, '1218', 'nuevo', NULL, 'USD', NULL, 0, (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7899 AND partida = ''), 0, TRUE, 'Ficha del artículo 1218009 de Bejerman, que hasta el 19/11/2026 estaba unida al prolongador de sensor de flujo Magnamed (ahora 1218012). Se le pasaron su stock, sus partidas y sus compras.', NOW()),
  ('1502010', 'Placa base para concentrador BMC S01 5B', '1502010', 'Placa base para concentrador BMC SO1 5B', TRUE, TRUE, 1.000000, '1502', 'nuevo', NULL, 'USD', NULL, 0, (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 7863 AND partida = ''), 0, TRUE, 'Ficha del artículo 1502010 de Bejerman, que hasta el 19/11/2026 estaba unida a la placa del BPAP G2 T-25T (ahora 1502027). Se le pasaron su stock, su partida y sus compras.', NOW()),
  ('1208042', 'Carcasa del cuerpo del filtro del compresor Inogen G3 SP-516', '1208042', 'Carcaza cuerpo filtro comp. conc. G3 SP-516', TRUE, FALSE, 1.000000, '1208', 'nuevo', NULL, 'USD', NULL, 0, (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE repuesto_id = 517 AND partida = ''), 0, TRUE, 'Ficha del artículo 1208042 de Bejerman, que hasta el 19/11/2026 estaba unida al filtro silenciador Everflo dado de baja (ahora 1208067). Se le pasaron su stock y sus compras. Es la misma pieza que el SP516 de Bejerman.', NOW()),
  ('1208056', 'Filtro interno KONSUNG KSOC-5', '1208056', 'Filtro interno p/KSOC-5 KONSUNG', TRUE, FALSE, 1.000000, '1208', 'nuevo', 'Konsung | KSOC-5', 'USD', NULL, 0, 0, 0, TRUE, 'Ficha del artículo 1208056 de Bejerman (el que se compra ahora). Creada el 19/11/2026 con el «filtro konsung» que estaba unido a la tapa de filtro BMC G2S (1517002). En Bejerman la 1208054 es el mismo filtro: se unifica en el inventario. El stock lo trae la próxima sincronización.', NOW());
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1218009') WHERE repuesto_id = 7899;
UPDATE repuestos_partidas_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1218009') WHERE repuesto_id = 7899;
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1218009') WHERE repuesto_id = 7899 AND article_code = '1218009';
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1502010') WHERE repuesto_id = 7863;
UPDATE repuestos_partidas_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1502010') WHERE repuesto_id = 7863;
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1502010') WHERE repuesto_id = 7863 AND article_code = '1502010';
UPDATE repuestos_stock_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1208042') WHERE repuesto_id = 517;
UPDATE repuestos_partidas_bejerman SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1208042') WHERE repuesto_id = 517;
UPDATE repuestos_compras_historial SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1208042') WHERE repuesto_id = 517 AND article_code = '1208042';

-- 3) Historia de las fichas duplicadas o unidas a otro artículo: pasa a la ficha de la misma pieza.
UPDATE quote_items SET repuesto_id = 9269, repuesto_codigo = 'ME061' WHERE id IN (3911,3989,4005,4019,4100,4104,4122,4236,4255,4282,4280,4342,4333,4345,4336,4338,4383,4385,4387,4472,4535,4651) AND repuesto_id = 8405;
UPDATE technical_intervention_items SET repuesto_id = 9269 WHERE id IN (188,521,858,907,919) AND repuesto_id = 8405;
UPDATE repuestos_movimientos SET repuesto_id = 9269 WHERE id IN (231,296,303,332,353,356,369,370,371,432,469,470,471,472,478,479,480,484,485,486,488,542,563) AND repuesto_id = 8405;
UPDATE quote_items SET repuesto_id = 9269, repuesto_codigo = 'ME061' WHERE id IN (3736) AND repuesto_id = 194;
UPDATE repuestos_movimientos SET repuesto_id = 9269 WHERE id IN (1) AND repuesto_id = 194;
UPDATE quote_items SET repuesto_id = 9272, repuesto_codigo = 'ME087' WHERE id IN (3770,3932,3948,3943,4150,4590,4600,4837) AND repuesto_id = 8380;
UPDATE technical_intervention_items SET repuesto_id = 9272 WHERE id IN (213,518,523,1157) AND repuesto_id = 8380;
UPDATE repuestos_movimientos SET repuesto_id = 9272 WHERE id IN (166,230,252,253,254,288,290,374,545) AND repuesto_id = 8380;
UPDATE quote_items SET repuesto_id = 9288, repuesto_codigo = 'MP047' WHERE id IN (3813,3820,3883,4518) AND repuesto_id = 2193;
UPDATE repuestos_movimientos SET repuesto_id = 9288 WHERE id IN (196,203,243,508) AND repuesto_id = 2193;
UPDATE repuestos_proveedores SET repuesto_id = 9289, updated_at = NOW() WHERE id IN (577) AND repuesto_id = 4185;
UPDATE quote_items SET repuesto_id = 9294, repuesto_codigo = 'SW001' WHERE id IN (3830,4013) AND repuesto_id = 124;
UPDATE repuestos_movimientos SET repuesto_id = 9294 WHERE id IN (76,154,326,502) AND repuesto_id = 124;
UPDATE quote_items SET repuesto_id = 567, repuesto_codigo = '1514001' WHERE id IN (4372,4179,4615,4622) AND repuesto_id = 135;
UPDATE repuestos_movimientos SET repuesto_id = 567 WHERE id IN (388,561) AND repuesto_id = 135;
UPDATE quote_items SET repuesto_id = 9250, repuesto_codigo = '1514010' WHERE id IN (4155) AND repuesto_id = 136;
UPDATE repuestos_movimientos SET repuesto_id = 9250 WHERE id IN (52) AND repuesto_id = 136;
UPDATE quote_items SET repuesto_id = 9282, repuesto_codigo = 'ME097' WHERE id IN (3922,4627) AND repuesto_id = 193;
UPDATE quote_items SET repuesto_id = 9290, repuesto_codigo = 'RD001' WHERE id IN (3764,3829,4060,4055,4435,4331,4444,4431,4812,4885) AND repuesto_id = 8915;
UPDATE technical_intervention_items SET repuesto_id = 9290 WHERE id IN (63,113,132,250,329,369,393,404,420,427,450,557,612,715,764,774,789,798,1090,1147) AND repuesto_id = 8915;
UPDATE repuestos_movimientos SET repuesto_id = 9290 WHERE id IN (165,233,330,334,337,495,539) AND repuesto_id = 8915;
UPDATE repuestos_proveedores SET repuesto_id = 9290, updated_at = NOW() WHERE id IN (959) AND repuesto_id = 8915;
UPDATE quote_items SET repuesto_id = 9291, repuesto_codigo = 'RD002' WHERE id IN (4588) AND repuesto_id = 8916;
UPDATE technical_intervention_items SET repuesto_id = 9291 WHERE id IN (492,639,739,833) AND repuesto_id = 8916;
UPDATE repuestos_movimientos SET repuesto_id = 9291 WHERE id IN (544) AND repuesto_id = 8916;
UPDATE quote_items SET repuesto_id = 8262, repuesto_codigo = '1208014' WHERE id IN (4924) AND repuesto_id = 8920;
UPDATE technical_intervention_items SET repuesto_id = 8262 WHERE id IN (126,172,176,211,257,364,386,436,442,476,495,501,507,527,547,633,641,669,674,693,698,741,803,809,814,817,821,835,895,947,954,1189) AND repuesto_id = 8920;
UPDATE quote_items SET repuesto_id = 7861, repuesto_codigo = '1502023' WHERE id IN (3613) AND repuesto_id = 9141;
UPDATE technical_intervention_items SET repuesto_id = 7861 WHERE id IN (241,748) AND repuesto_id = 9141;
UPDATE quote_items SET repuesto_id = 495, repuesto_codigo = '1208010' WHERE id IN (3929) AND repuesto_id = 87;
UPDATE repuestos_movimientos SET repuesto_id = 495 WHERE id IN (284) AND repuesto_id = 87;
UPDATE repuestos_movimientos SET repuesto_id = 2113 WHERE id IN (170) AND repuesto_id = 68;
UPDATE repuestos_movimientos SET repuesto_id = 641 WHERE id IN (135,136) AND repuesto_id = 205;
UPDATE repuestos_movimientos SET repuesto_id = 554 WHERE id IN (93) AND repuesto_id = 204;
UPDATE repuestos_movimientos SET repuesto_id = 593 WHERE id IN (82) AND repuesto_id = 210;
UPDATE repuestos_movimientos SET repuesto_id = 4306 WHERE id IN (132) AND repuesto_id = 212;
UPDATE repuestos_movimientos SET repuesto_id = 83 WHERE id IN (141) AND repuesto_id = 2217;
UPDATE technical_intervention_items SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1208056') WHERE id IN (697) AND repuesto_id = 8913;
UPDATE technical_catalog_requests SET resolved_catalog_id = 2113 WHERE id = 81 AND resolved_catalog_id = 68;
UPDATE quotes q
   SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '8915'
                                         THEN e || jsonb_build_object('repuesto_id', 9290, 'codigo', 'RD001') ELSE e END ORDER BY x.ord), '[]'::jsonb)
            FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE q.id = 16105 AND jsonb_typeof(q.technical_snapshot->'items') = 'array';
UPDATE quotes q
   SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '8915'
                                         THEN e || jsonb_build_object('repuesto_id', 9290, 'codigo', 'RD001') ELSE e END ORDER BY x.ord), '[]'::jsonb)
            FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE q.id = 16115 AND jsonb_typeof(q.technical_snapshot->'items') = 'array';
UPDATE quotes q
   SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '8380'
                                         THEN e || jsonb_build_object('repuesto_id', 9272, 'codigo', 'ME087') ELSE e END ORDER BY x.ord), '[]'::jsonb)
            FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE q.id = 16109 AND jsonb_typeof(q.technical_snapshot->'items') = 'array';
UPDATE quotes q
   SET technical_snapshot = jsonb_set(q.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '8920'
                                         THEN e || jsonb_build_object('repuesto_id', 8262, 'codigo', '1208014') ELSE e END ORDER BY x.ord), '[]'::jsonb)
            FROM jsonb_array_elements(q.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE q.id = 16120 AND jsonb_typeof(q.technical_snapshot->'items') = 'array';

-- Consumos bloqueados: el renglón pasa a la ficha vinculada, igual que «Resolver» en la pantalla (no controla stock en Bejerman).
INSERT INTO repuestos_conciliaciones (tipo, detalle, created_by)
SELECT 'asignacion_operacion', jsonb_build_object('operacion_id', o.id, 'antes', o.request_payload, 'despues', jsonb_set(o.request_payload, '{items}', (SELECT jsonb_agg(CASE WHEN (e->>'repuesto_id')::int = 193 THEN e || jsonb_build_object('repuesto_id', 9282, 'codigo', 'ME097', 'vinculado', TRUE, 'controla_stock', FALSE, 'controla_partida', FALSE, 'partida', NULL) ELSE e END ORDER BY x.ord) FROM jsonb_array_elements(o.request_payload->'items') WITH ORDINALITY x(e, ord))), 'nota', 'Maestro de códigos 19/11/2026'), NULL
  FROM repuestos_presupuesto_operaciones o WHERE o.id = 8;
UPDATE repuestos_presupuesto_operaciones o
   SET request_payload = jsonb_set(o.request_payload, '{items}', (SELECT jsonb_agg(CASE WHEN (e->>'repuesto_id')::int = 193 THEN e || jsonb_build_object('repuesto_id', 9282, 'codigo', 'ME097', 'vinculado', TRUE, 'controla_stock', FALSE, 'controla_partida', FALSE, 'partida', NULL) ELSE e END ORDER BY x.ord) FROM jsonb_array_elements(o.request_payload->'items') WITH ORDINALITY x(e, ord))), estado = 'pending', last_error = NULL, updated_at = NOW()
 WHERE o.id = 8 AND o.estado = 'blocked';
INSERT INTO repuestos_conciliaciones (tipo, detalle, created_by)
SELECT 'asignacion_operacion', jsonb_build_object('operacion_id', o.id, 'antes', o.request_payload, 'despues', jsonb_set(o.request_payload, '{items}', (SELECT jsonb_agg(CASE WHEN (e->>'repuesto_id')::int = 8380 THEN e || jsonb_build_object('repuesto_id', 9272, 'codigo', 'ME087', 'vinculado', TRUE, 'controla_stock', FALSE, 'controla_partida', FALSE, 'partida', NULL) ELSE e END ORDER BY x.ord) FROM jsonb_array_elements(o.request_payload->'items') WITH ORDINALITY x(e, ord))), 'nota', 'Maestro de códigos 19/11/2026'), NULL
  FROM repuestos_presupuesto_operaciones o WHERE o.id = 21;
UPDATE repuestos_presupuesto_operaciones o
   SET request_payload = jsonb_set(o.request_payload, '{items}', (SELECT jsonb_agg(CASE WHEN (e->>'repuesto_id')::int = 8380 THEN e || jsonb_build_object('repuesto_id', 9272, 'codigo', 'ME087', 'vinculado', TRUE, 'controla_stock', FALSE, 'controla_partida', FALSE, 'partida', NULL) ELSE e END ORDER BY x.ord) FROM jsonb_array_elements(o.request_payload->'items') WITH ORDINALITY x(e, ord))), estado = 'pending', last_error = NULL, updated_at = NOW()
 WHERE o.id = 21 AND o.estado = 'blocked';
UPDATE repuestos_sync_estado SET requested = TRUE WHERE company_key = 'SEPID';
UPDATE technical_interventions SET revision = revision + 1
 WHERE ingreso_id IN (SELECT DISTINCT ingreso_id FROM technical_intervention_items WHERE id IN (63,113,126,132,172,176,188,211,213,241,250,257,329,364,369,386,393,404,420,427,436,442,450,476,492,495,501,507,518,521,523,527,547,557,612,633,639,641,669,674,693,697,698,715,739,741,748,764,774,789,798,803,809,814,817,821,833,835,858,895,907,919,947,954,1090,1147,1157,1189));

-- 4) Fichas: bajas, nombres, costos, equipos y notas.
UPDATE catalogo_repuestos SET activo = FALSE, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Duplicada de la ME061 (ficha 9269, artículo de Bejerman). Dada de baja el 19/11/2026: sus 22 renglones de presupuesto, 5 de cargas y 23 movimientos pasaron a la ME061. Su saldo local (-10) quedó con esos movimientos.', updated_at = NOW() WHERE id = 8405;
UPDATE catalogo_repuestos SET activo = FALSE, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Duplicada de la ME087 (ficha 9272, artículo de Bejerman). Dada de baja el 19/11/2026: sus 8 renglones de presupuesto, 4 de cargas, 9 movimientos y el consumo bloqueado de la OS 29954 pasaron a la ME087.', updated_at = NOW() WHERE id = 8380;
UPDATE catalogo_repuestos SET activo = FALSE, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Duplicada de la ME086 (ficha 9271, artículo de Bejerman), sin uso. Dada de baja el 19/11/2026.', updated_at = NOW() WHERE id = 8210;
UPDATE catalogo_repuestos SET activo = FALSE, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Duplicada de la MP047 (ficha 9288, artículo de Bejerman). Dada de baja el 19/11/2026: sus 4 renglones de presupuesto y 4 movimientos pasaron a la MP047. Su saldo local (-4) quedó con esos movimientos.', updated_at = NOW() WHERE id = 2193;
UPDATE catalogo_repuestos SET activo = FALSE, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Duplicada de la PS052 (ficha 9289), sin uso: en Bejerman el soporte de ruedas del JAY-5 es el PS052 (en el maestro de códigos es PS-062; el PS-052 del maestro es el soporte tomagoma, 1413023). Su proveedor pasó a la PS052. Dada de baja el 19/11/2026.', updated_at = NOW() WHERE id = 4185;
UPDATE catalogo_repuestos SET activo = FALSE, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Duplicada del RD001 de Bejerman (ficha 9290, «Rodamiento 30 x 55 SKF»; en el maestro de códigos, RD-001 del JAY-5). Dada de baja el 19/11/2026: sus 10 renglones de presupuesto, 20 de cargas, 7 movimientos y su proveedor pasaron al RD001, con el costo, el multiplicador y los equipos. Su saldo local (1) pasó al RD001.', updated_at = NOW() WHERE id = 8915;
UPDATE catalogo_repuestos SET activo = FALSE, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Duplicada del RD002 de Bejerman (ficha 9291, «Rodamiento 26x9x8»; en el maestro de códigos, RD-002 del JAY-5AW). Dada de baja el 19/11/2026: su renglón de presupuesto, sus 4 de cargas y su movimiento pasaron al RD002, con el costo, el multiplicador y los equipos. Su saldo local (5) pasó al RD002.', updated_at = NOW() WHERE id = 8916;
UPDATE catalogo_repuestos SET nombre = 'CABLEADO LLAVE DE ENCENDIDO', estado = NULL, costo_usd = NULL, costo_neto = 0, multiplicador = NULL, stock_on_hand = 0, notas = 'Código SC-108 del maestro de códigos: «CABLEADO LLAVE DE ENCENDIDO» del A-550, que en Bejerman es la 1416025 (ficha 9320). Hasta el 19/11/2026 esta ficha era la llave de encendido Longfian, duplicada del SW001 (ficha 9294): sus 2 presupuestos y sus 4 movimientos pasaron a la SW001.', updated_at = NOW() WHERE id = 124;
UPDATE catalogo_repuestos SET nombre = 'SILENT BLOCK COMPRESOR', estado = NULL, costo_usd = NULL, costo_neto = 0, multiplicador = NULL, stock_on_hand = 0, notas = 'Código PS-025 del maestro de códigos: «SILENT BLOCK COMPRESOR» del aspirador A-600, sin artículo en Bejerman. Hasta el 19/11/2026 esta ficha era el compresor LONGFIAN JAY-5Q, duplicado de la 1514001 (ficha 567): sus cargas, sus 5 presupuestos y sus 2 movimientos están en la 1514001.', updated_at = NOW() WHERE id = 135;
UPDATE catalogo_repuestos SET nombre = 'MINI COMPRESOR 12 V ORIGEN CHINO', estado = NULL, costo_usd = NULL, costo_neto = 0, multiplicador = NULL, stock_on_hand = 0, notas = 'Código ME-020 del maestro de códigos: «MINI COMPRESOR 12 V ORIGEN CHINO» del aspirador A-600 (proveedor T & T). No tiene artículo en Bejerman con este código; el compresor chino vigente de MoviVac es la 1409059. Hasta el 19/11/2026 esta ficha era el compresor LONGFIAN JAY-5, duplicado de la 1514010 (ficha 9250): su presupuesto y su ajuste de +4 pasaron a esa ficha.', updated_at = NOW() WHERE id = 136;
UPDATE catalogo_repuestos SET nombre = 'PILA BOTON 3V CR-1220', activo = FALSE, estado = NULL, marca_fabricante = NULL, costo_usd = NULL, costo_neto = 0, multiplicador = NULL, stock_on_hand = 0, notas = 'Código ME-075 del maestro de códigos: «PILA BOTON 3V CR-1220»; en Bejerman esa pila es la ME090 (ficha 9275). Hasta el 19/11/2026 esta ficha era la pila CR1632 de los PolyWatch, que en Bejerman es la ME097 (ficha 9282): sus 2 presupuestos, su consumo bloqueado, su costo y su multiplicador pasaron a esa ficha.', updated_at = NOW() WHERE id = 193;
UPDATE catalogo_repuestos SET nombre = 'FILTRO DE AIRE INCUBADORA TR-307 (PACK X 4)', activo = FALSE, estado = NULL, costo_usd = NULL, costo_neto = 0, multiplicador = NULL, stock_on_hand = 0, notas = 'Código FI-002 del maestro de códigos: filtro de aire de la incubadora Medix TR-307, sin artículo en Bejerman. Hasta el 19/11/2026 esta ficha era el filtro original del Everflo, que en Bejerman es la 1208008 (ficha 2113): su movimiento y la solicitud 81 pasaron a esa ficha.', updated_at = NOW() WHERE id = 68;
UPDATE catalogo_repuestos SET estado = E'Yuwell | 7E-G\nKonsung | 9E | B\nKonsung | 9E\nMeditech | G3G\nFiorino | 7E-D\nMeditech | G3D', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 reúne la historia de la ficha local ME-061 (id 8405) y un renglón de la ME-081 que era esta batería de 12 V (OS 28945).', updated_at = NOW() WHERE id = 9269;
UPDATE catalogo_repuestos SET estado = E'Nellcor | N-560\nDulovak | DK 720', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 reúne la historia de la ficha local ME-087 (id 8380).', updated_at = NOW() WHERE id = 9272;
UPDATE catalogo_repuestos SET estado = 'Movi-vac | A-550', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 reúne la historia de la ficha local MP-047 (id 2193).', updated_at = NOW() WHERE id = 9288;
UPDATE catalogo_repuestos SET estado = 'Longfian | JAY-5', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'En el maestro de códigos este soporte es el PS-062 (SERMETALES); el PS-052 del maestro es el soporte tomagoma, que en Bejerman es la 1413023. La ficha local PS-062 (id 4185) se dio de baja el 19/11/2026.', updated_at = NOW() WHERE id = 9289;
UPDATE catalogo_repuestos SET notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 reúne la historia de la ficha SC-108 (id 124): 2 presupuestos y 4 movimientos.', updated_at = NOW() WHERE id = 9294;
UPDATE catalogo_repuestos SET notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 también tiene los 4 presupuestos y los 2 movimientos viejos de la ficha PS-025 (id 135).', updated_at = NOW() WHERE id = 567;
UPDATE catalogo_repuestos SET notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 también tiene el presupuesto rechazado y el ajuste de +4 de la ficha ME-020 (id 136).', updated_at = NOW() WHERE id = 9250;
UPDATE catalogo_repuestos SET costo_moneda = 'USD', costo_usd = 1, costo_neto = 1520, multiplicador = 3.5, estado = E'BMC | PolyWatch YH-600B\nBMC | PolyWatch YH-600B | PRO', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Pila de los polígrafos PolyWatch. Desde el 19/11/2026 reúne los 2 presupuestos de la ficha local ME-075 (id 193), con su costo (USD 1) y su multiplicador (3,5).', updated_at = NOW() WHERE id = 9282;
UPDATE catalogo_repuestos SET nombre = 'Rodamiento de biela 30 x 55 SKF LONGFIAN JAY-5 / JAY-10', costo_moneda = 'USD', costo_usd = 6, costo_neto = 9120, multiplicador = 3, stock_on_hand = stock_on_hand + 1, estado = E'Longfian | JAY-5\nLongfian | JAY-10\nDrive DeVilbiss Healthcare | 7305 | PD', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 reúne la historia de la ficha local 1517003 «RODAMIENTO BIELA LONGFIAN JAY-5/JAY-10» (id 8915): mismo rodamiento (RD-001 del maestro de códigos, JAY-5). Costo USD 6 y multiplicador 3 por ser pieza interna de compresor (jefe, 19/11/2026).', updated_at = NOW() WHERE id = 9290;
UPDATE catalogo_repuestos SET nombre = 'Rodamiento de biela 26 x 9 x 8 SKF LONGFIAN JAY-5Q / JAY-5AW', costo_moneda = 'USD', costo_usd = 5, costo_neto = 7600, multiplicador = 3, stock_on_hand = stock_on_hand + 5, estado = E'Longfian | JAY-5Q\nLongfian | JAY-5AW', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 reúne la historia de la ficha local 1517004 «RODAMIENTO BIELA LONGFIAN JAY-5Q» (id 8916): mismo rodamiento (RD-002 del maestro de códigos, JAY-5AW). Costo USD 5 y multiplicador 3 por ser pieza interna de compresor (jefe, 19/11/2026).', updated_at = NOW() WHERE id = 9291;
UPDATE catalogo_repuestos SET activo = TRUE, nombre = 'Filtro de aire externo LONGFIAN JAY-5Q / KONSUNG KSOC-5', estado = E'Longfian | JAY-5Q\nLongfian | JAY-5AW\nKonsung | KSOC-5', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Habilitada el 19/11/2026: es el filtro externo del JAY-5Q y del KSOC-5 en Bejerman. Reúne las 32 cargas y el presupuesto abierto que estaban en la ficha 8920, unida por error al filtro HME 1208002.', updated_at = NOW() WHERE id = 8262;
UPDATE catalogo_repuestos SET costo_moneda = 'USD', costo_usd = COALESCE(costo_usd, 19), costo_neto = CASE WHEN costo_usd IS NULL THEN 28880 ELSE costo_neto END, estado = E'Longfian | JAY-5\nLongfian | JAY-5Q\nLongfian | JAY-5AW', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 reúne la historia de la ficha 9141 «PLACA CONTROL JAY-5/5Q», que estaba unida por error al artículo 1502011 de Bejerman (placa base del BMC S01 5A): un presupuesto, 2 cargas, su costo (USD 19) y sus equipos.', updated_at = NOW() WHERE id = 7861;
UPDATE catalogo_repuestos SET notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 tiene el presupuesto y el egreso del AUTO CPAP G1 de la ficha SP516 (id 87), que estaba unida por error al cuerpo del filtro del Inogen G3.', updated_at = NOW() WHERE id = 495;
UPDATE catalogo_repuestos SET notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 reúne la ficha local FI-002 «FILTRO CONCENTRADOR EVERFLOW ORIGINAL» (id 68): su egreso y la solicitud 81.', updated_at = NOW() WHERE id = 2113;
UPDATE catalogo_repuestos SET notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 tiene los ajustes de la ficha SP701 (id 205), que estaba unida por error a la entrada de CC del Inogen G4.', updated_at = NOW() WHERE id = 641;
UPDATE catalogo_repuestos SET notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 tiene el ajuste de la ficha SP816 (id 204), que estaba unida por error al tablero de alimentación del Inogen G5.', updated_at = NOW() WHERE id = 554;
UPDATE catalogo_repuestos SET stock_min = CASE WHEN COALESCE(stock_min,0) = 0 THEN 1 ELSE stock_min END, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 tiene el ajuste y el stock mínimo de la ficha SP709 (id 210), que estaba unida por error al kit de compresor del Inogen G4.', updated_at = NOW() WHERE id = 593;
UPDATE catalogo_repuestos SET costo_moneda = 'USD', costo_usd = COALESCE(costo_usd, 210), costo_neto = CASE WHEN costo_usd IS NULL THEN 319200 ELSE costo_neto END, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Desde el 19/11/2026 tiene el ajuste y el costo (USD 210) de la ficha SP805 (id 212), que estaba unida por error a la interfaz de usuario del Inogen G5.', updated_at = NOW() WHERE id = 4306;
UPDATE catalogo_repuestos SET nombre = 'Filtro HME BESMED adulto 70313', activo = FALSE, estado = NULL, costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo 1208002 de Bejerman (filtro HME, insumo). Hasta el 19/11/2026 se llamaba «FILTRO EXTERNO LONGFIAN JAY-5Q/KONSUNG» por un choque de código: ese filtro es el 1208014 (ficha 8262), adonde pasaron sus 32 cargas y su presupuesto abierto. Queda dada de baja como antes estaba la 8262.', updated_at = NOW() WHERE id = 8920;
UPDATE catalogo_repuestos SET nombre = 'Placa base para concentrador BMC S01 5A', estado = NULL, costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo 1502011 de Bejerman. Hasta el 19/11/2026 se llamaba «PLACA CONTROL JAY-5/5Q» por un choque de código: esa placa Longfian es la 1502023 (ficha 7861), adonde pasaron su presupuesto, sus cargas y su costo.', updated_at = NOW() WHERE id = 9141;
UPDATE catalogo_repuestos SET nombre = 'Cuerpo del filtro Inogen G3', costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo SP516 de Bejerman (Inogen G3; el mismo que el 1208042). Hasta el 19/11/2026 se llamaba «FILTRO CPAP BPAP BMC»: su presupuesto y su egreso del AUTO CPAP G1 pasaron al filtro genérico GI 1208010 (ficha 495).', updated_at = NOW() WHERE id = 87;
UPDATE catalogo_repuestos SET nombre = 'Entrada de alimentación de CC Inogen G4', costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo SP701 de Bejerman. Hasta el 19/11/2026 se llamaba «Fuente de alimentación de AC Inogen G4»: esa fuente es la 1213044 (BA-401), adonde pasaron sus ajustes y su costo de USD 335.', updated_at = NOW() WHERE id = 205;
UPDATE catalogo_repuestos SET nombre = 'Kit de tablero de alimentación Inogen G5', costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo SP816 de Bejerman. Hasta el 19/11/2026 se llamaba «Fuente de alimentación DC Inogen One G3, G4, G5»: esa fuente es la 1213043 (BA-306), adonde pasó su ajuste; su costo de USD 330 es el mismo que tiene la 1213043.', updated_at = NOW() WHERE id = 204;
UPDATE catalogo_repuestos SET nombre = 'Kit de compresor Inogen G4', stock_min = 0, costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo SP709 de Bejerman (el mismo kit que el 1510003, código nuevo). Hasta el 19/11/2026 se llamaba «Kit de compresor p/Inogen At Home»: ese kit es la 1510002 (SP-615), adonde pasaron su ajuste y su stock mínimo; su costo de USD 1.450 es el mismo que tiene la 1510002.', updated_at = NOW() WHERE id = 210;
UPDATE catalogo_repuestos SET nombre = 'Kit de interfaz de usuario Inogen G5', costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo SP805 de Bejerman. Hasta el 19/11/2026 se llamaba «Kit de interfaz de usuario compatible c/conc. G4»: esa interfaz es la SP719 (ficha 4306), adonde pasaron su ajuste y su costo de USD 210.', updated_at = NOW() WHERE id = 212;
UPDATE catalogo_repuestos SET nombre = 'Reemplazo del kit de filtro de partículas gruesas', costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo SP802 de Bejerman (Inogen). Hasta el 19/11/2026 se llamaba «FILTRO CPAP SERIE M (KIT 2 FILTROS)», igual que la ficha 83 (ahora 1208066), adonde pasó su ajuste de +10.', updated_at = NOW() WHERE id = 2217;
UPDATE catalogo_repuestos SET nombre = 'Tapa de filtro de aire BMC G2S', estado = NULL, stock_on_hand = 0, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo 1517002 de Bejerman. Hasta el 19/11/2026 se llamaba «filtro konsung»: ese filtro interno del KSOC-5 es la 1208056 (ficha nueva), adonde pasó su carga. Tenía 6 de saldo local sin movimientos.', updated_at = NOW() WHERE id = 8913;
UPDATE catalogo_repuestos SET nombre = 'CABLE 1 X 1 MM ROJO', costo_usd = NULL, costo_neto = 0, multiplicador = NULL, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo 1409037 de Bejerman (ME-043 del maestro de códigos). Hasta el 19/11/2026 se llamaba «CABLE DOBLE8», con costo USD 2: ese cable de alimentación tipo «8» es la 1508001 (ficha 3825) o la ME095 (ficha 9280). No tenía uso.', updated_at = NOW() WHERE id = 64;
UPDATE catalogo_repuestos SET nombre = 'Máscara nasal BMC-N6S "s,m,l"', notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Ficha del artículo 1201034 de Bejerman. Se llamaba «Para reutilizar»; el 19/11/2026 recuperó el nombre del artículo, con sus 2 en stock. Sigue dada de baja.', updated_at = NOW() WHERE id = 3345;
UPDATE catalogo_repuestos SET activo = FALSE, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Artículo FL001 dado de baja en Bejerman («Articulo mal creado»). El flapper de la bomba de vacío MOTORCOM es la 1514023 desde el 19/11/2026.', updated_at = NOW() WHERE id = 9264;
UPDATE catalogo_repuestos SET activo = FALSE, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Artículo LA003 dado de baja en Bejerman («Articulo mal creado»). El labio de la bomba de vacío MOTORCOM es la 1514022 desde el 19/11/2026.', updated_at = NOW() WHERE id = 9267;
UPDATE catalogo_repuestos SET activo = FALSE, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Artículo ME094 dado de baja en Bejerman («Articulo mal creado»), sin uso. Dada de baja el 19/11/2026.', updated_at = NOW() WHERE id = 9279;
UPDATE catalogo_repuestos SET activo = FALSE, notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Artículo PS054 dado de baja en Bejerman («Articulo cabiado de codigo»), sin uso. Dada de baja el 19/11/2026.', updated_at = NOW() WHERE id = 4177;
UPDATE catalogo_repuestos SET notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'El maestro de códigos del 27/01/2026 lo da para «JAY-5/JAY-5Q»; Longfian lo factura como «JAY-5Q piston cup» y en NEXORA nunca se usó en un JAY-5 (los JAY-5 llevan el de 72 mm, 1514005). Se deja para JAY-5Q / JAY-5AW.', updated_at = NOW() WHERE id = 8914;
UPDATE catalogo_repuestos SET nombre = 'Labio de bomba de vacío MOTORCOM MOVI VAC', updated_at = NOW() WHERE id = 8701;
UPDATE catalogo_repuestos SET nombre = 'Flapper de bomba de vacío MOTORCOM MOVI VAC', costo_neto = 3040, multiplicador = 3, estado = 'Movi-vac | A-550', updated_at = NOW() WHERE id = 2183;

-- 5) Las piezas del maestro recuperan su código (sin artículo en Bejerman, como las demás cargadas el 21/01/2026).
INSERT INTO catalogo_repuestos (codigo, nombre, tipo_articulo, costo_moneda, costo_neto, stock_on_hand, stock_min, activo, notas, updated_at)
VALUES
  ('MP-013', 'CARCAZA SUPERIOR BASE MARBEL 320', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo BASEMAR 320. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía la placa de control genérica, ahora 1502031.', NOW()),
  ('MP-015', 'CARCAZA SUPERIOR BASE MARBEL GRANDE', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo BASEMAR 400. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía la guía de calibración, ahora 1517017.', NOW()),
  ('MP-016', 'CARCAZA INFERIOR BASE MARBEL GRANDE', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo BASEMAR 400. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía la base del concentrador Longfian JAY-5Q, ahora 1517016.', NOW()),
  ('MP-042', 'CARCAZA SUPERIOR C-600', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo C-600. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía la manija volcable, ahora 1517018.', NOW()),
  ('PS-021', 'SOPORTE BASE', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo A-600. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía la traba de soporte de mástil, ahora 1517019.', NOW()),
  ('PS-050', 'SOPORTE SUPERIOR COMPRESOR', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo A-220. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía las camisas Thomas 2619/2669, ahora 1514020.', NOW()),
  ('PS-051', 'SOPORTE INFERIOR COMPRESOR', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo A-220. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía las camisas Thomas 2650, ahora 1514021.', NOW()),
  ('PM-003', 'GRAMPA SOPORTE PARA RESPIRADOR', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo C-500. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía el soporte Marbel para mástil, ahora 1517020.', NOW()),
  ('SC-104', 'PLACA LLAVE DE ENCENDIDO', 'nuevo', 'USD', 0, 0, 0, TRUE, 'Pieza del maestro de códigos (27/01/2026), equipo A-550. Sin artículo en Bejerman. Ficha creada el 19/11/2026: el código lo tenía la placa BPAP 30T, ahora 1502030.', NOW());
UPDATE repuestos_proveedores SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = 'PS-050'), updated_at = NOW() WHERE id = 568 AND repuesto_id = 157;
UPDATE repuestos_proveedores SET repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = 'PS-051'), updated_at = NOW() WHERE id = 569 AND repuesto_id = 158;

-- 6) Registro de cambios.
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (8405, 'ME-061', 'baja', 'BATERIA GEL 12V 2,9 A', NULL, 'Duplicada de la ME061; 22 presupuestos, 5 cargas y 23 movimientos pasaron a la ME061. Maestro de códigos 19/11/2026'),
  (9269, 'ME061', 'reasignacion', NULL, NULL, 'Recibe la historia de la ME-061 (id 8405) y el renglón 3736 de la ME-081 (batería de 12 V). Maestro de códigos 19/11/2026'),
  (194, 'ME-081', 'reasignacion', NULL, NULL, 'El renglón 3736 (OS 28945, «BATERIA 12V 2,9A») y su egreso pasaron a la ME061. Maestro de códigos 19/11/2026'),
  (8380, 'ME-087', 'baja', 'BATERIA GEL 12V 1,3 AH', NULL, 'Duplicada de la ME087; 8 presupuestos, 4 cargas, 9 movimientos y el consumo 21 pasaron a la ME087. Maestro de códigos 19/11/2026'),
  (9272, 'ME087', 'reasignacion', NULL, NULL, 'Recibe la historia de la ME-087 (id 8380). Maestro de códigos 19/11/2026'),
  (8210, 'ME-086', 'baja', 'BATERIA GEL 6V 1,2 AH', NULL, 'Duplicada de la ME086, sin uso. Maestro de códigos 19/11/2026'),
  (2193, 'MP-047', 'baja', 'SOPORTE PLASTICO EN 3D VALVULA REG. DE VACIO(REPARACION)', NULL, 'Duplicada de la MP047; 4 presupuestos y 4 movimientos pasaron a la MP047. Maestro de códigos 19/11/2026'),
  (9288, 'MP047', 'reasignacion', NULL, NULL, 'Recibe la historia de la MP-047 (id 2193). Maestro de códigos 19/11/2026'),
  (4185, 'PS-062', 'baja', 'SOPORTE RUEDAS LONGFIAN JAY-5', NULL, 'Duplicada de la PS052, sin uso; su proveedor pasó a la PS052. Maestro de códigos 19/11/2026'),
  (9289, 'PS052', 'equipos', NULL, NULL, 'Equipo JAY-5 y proveedor de la PS-062. Maestro de códigos 19/11/2026'),
  (124, 'SC-108', 'renombre', 'LLAVE ENCENDIDO LONGFIAN JA5-5/JAY-5Q', 'CABLEADO LLAVE DE ENCENDIDO', 'Toma la pieza del maestro (cableado de la llave del A-550, en Bejerman 1416025); sus 2 presupuestos y 4 movimientos pasaron a la SW001. Maestro de códigos 19/11/2026'),
  (9294, 'SW001', 'reasignacion', NULL, NULL, 'Recibe la historia de la SC-108 (id 124). Maestro de códigos 19/11/2026'),
  (135, 'PS-025', 'renombre', 'COMPRESOR COMPLETO LONGFIAN JAY-5Q', 'SILENT BLOCK COMPRESOR', 'Toma la pieza del maestro (silent block del A-600); sus 4 presupuestos y 2 movimientos pasaron a la 1514001. Maestro de códigos 19/11/2026'),
  (567, '1514001', 'reasignacion', NULL, NULL, 'Recibe los 4 presupuestos y 2 movimientos viejos de la PS-025 (id 135). Maestro de códigos 19/11/2026'),
  (136, 'ME-020', 'renombre', 'COMPRESOR COMPLETO LONGFIAN JAY-5', 'MINI COMPRESOR 12 V ORIGEN CHINO', 'Toma la pieza del maestro (mini compresor chino del A-600); su presupuesto y su ajuste pasaron a la 1514010. Maestro de códigos 19/11/2026'),
  (9250, '1514010', 'reasignacion', NULL, NULL, 'Recibe el presupuesto y el ajuste de la ME-020 (id 136). Maestro de códigos 19/11/2026'),
  (193, 'ME-075', 'renombre', 'CR1632 POLYWACH', 'PILA BOTON 3V CR-1220', 'Toma la pieza del maestro (pila CR-1220, en Bejerman ME090) y se da de baja; sus 2 presupuestos y su consumo bloqueado pasaron a la ME097. Maestro de códigos 19/11/2026'),
  (9282, 'ME097', 'reasignacion', NULL, NULL, 'Recibe los 2 presupuestos y el consumo 8 de la ME-075 (id 193); costo USD 1 y multiplicador 3,5. Maestro de códigos 19/11/2026'),
  (8915, '1517003', 'baja', 'RODAMIENTO BIELA LONGFIAN JAY-5/JAY-10', NULL, 'Duplicada del RD001; 10 presupuestos, 20 cargas, 7 movimientos y su proveedor pasaron al RD001. Maestro de códigos 19/11/2026'),
  (9290, 'RD001', 'renombre', 'Rodamiento 30 x 55 SKF', 'Rodamiento de biela 30 x 55 SKF LONGFIAN JAY-5 / JAY-10', 'Recibe la historia de la 1517003 (id 8915), con su costo USD 6, multiplicador 3 y equipos. Maestro de códigos 19/11/2026'),
  (8916, '1517004', 'baja', 'RODAMIENTO BIELA LONGFIAN JAY-5Q', NULL, 'Duplicada del RD002; su presupuesto, 4 cargas y su movimiento pasaron al RD002. Maestro de códigos 19/11/2026'),
  (9291, 'RD002', 'renombre', 'Rodamiento 26x9x8', 'Rodamiento de biela 26 x 9 x 8 SKF LONGFIAN JAY-5Q / JAY-5AW', 'Recibe la historia de la 1517004 (id 8916), con su costo USD 5, multiplicador 3 y equipos. Maestro de códigos 19/11/2026'),
  (8262, '1208014', 'reactivacion', 'Filtro de aire externo JAY5Q / KSOC5', 'Filtro de aire externo LONGFIAN JAY-5Q / KONSUNG KSOC-5', 'Habilitada: recibe las 32 cargas y el presupuesto abierto del filtro externo del JAY-5Q (ficha 8920). Maestro de códigos 19/11/2026'),
  (8920, '1208002', 'renombre', 'FILTRO EXTERNO LONGFIAN JAY-5Q/KONSUNG', 'Filtro HME BESMED adulto 70313', 'Vuelve a ser el filtro HME del artículo 1208002 y se da de baja; su historia pasó a la 1208014. Maestro de códigos 19/11/2026'),
  (7861, '1502023', 'reasignacion', NULL, NULL, 'Recibe el presupuesto, 2 cargas, costo y equipos de la placa Longfian que estaba en la 9141. Maestro de códigos 19/11/2026'),
  (9141, '1502011', 'renombre', 'PLACA CONTROL JAY-5/5Q', 'Placa base para concentrador BMC S01 5A', 'Vuelve a ser la placa base del BMC S01 5A del artículo 1502011; su historia pasó a la 1502023. Maestro de códigos 19/11/2026'),
  (495, '1208010', 'reasignacion', NULL, NULL, 'Recibe el presupuesto y el egreso del AUTO CPAP G1 de la ficha SP516 (id 87). Maestro de códigos 19/11/2026'),
  (87, 'SP516', 'renombre', 'FILTRO CPAP  BPAP BMC', 'Cuerpo del filtro Inogen G3', 'Vuelve a ser el cuerpo del filtro del Inogen G3; su presupuesto y su egreso pasaron a la 1208010. Maestro de códigos 19/11/2026'),
  (2113, '1208008', 'reasignacion', NULL, NULL, 'Recibe el egreso y la solicitud 81 de la FI-002 (id 68). Maestro de códigos 19/11/2026'),
  (68, 'FI-002', 'renombre', 'FILTRO CONCENTRADOR EVERFLOW ORIGINAL', 'FILTRO DE AIRE INCUBADORA TR-307 (PACK X 4)', 'Toma la pieza del maestro (filtro de incubadora Medix TR-307) y se da de baja; su historia pasó a la 1208008. Maestro de códigos 19/11/2026'),
  (641, '1213044', 'reasignacion', NULL, NULL, 'Recibe los 2 ajustes de la ficha SP701 (id 205). Maestro de códigos 19/11/2026'),
  (205, 'SP701', 'renombre', 'Fuente de alimentación de AC Inogen G4', 'Entrada de alimentación de CC Inogen G4', 'Vuelve a ser la entrada de CC del Inogen G4; sus ajustes pasaron a la 1213044. Maestro de códigos 19/11/2026'),
  (554, '1213043', 'reasignacion', NULL, NULL, 'Recibe el ajuste de la ficha SP816 (id 204). Maestro de códigos 19/11/2026'),
  (204, 'SP816', 'renombre', 'Fuente de alimentación DC Inogen One G3, G4, G5', 'Kit de tablero de alimentación Inogen G5', 'Vuelve a ser el tablero de alimentación del Inogen G5; su ajuste pasó a la 1213043. Maestro de códigos 19/11/2026'),
  (593, '1510002', 'reasignacion', NULL, NULL, 'Recibe el ajuste y el stock mínimo de la ficha SP709 (id 210). Maestro de códigos 19/11/2026'),
  (210, 'SP709', 'renombre', 'Kit de compresor p/Inogen At Home', 'Kit de compresor Inogen G4', 'Vuelve a ser el kit de compresor del Inogen G4; su ajuste pasó a la 1510002. Maestro de códigos 19/11/2026'),
  (4306, 'SP719', 'reasignacion', NULL, NULL, 'Recibe el ajuste y el costo USD 210 de la ficha SP805 (id 212). Maestro de códigos 19/11/2026'),
  (212, 'SP805', 'renombre', 'Kit de interfaz de usuario compatible c/conc. G4', 'Kit de interfaz de usuario Inogen G5', 'Vuelve a ser la interfaz de usuario del Inogen G5; su ajuste y su costo pasaron a la SP719. Maestro de códigos 19/11/2026'),
  (2217, 'SP802', 'renombre', 'FILTRO CPAP SERIE M (KIT 2 FILTROS)', 'Reemplazo del kit de filtro de partículas gruesas', 'Vuelve a ser el kit de filtro del artículo SP802; su ajuste pasó a la 1208066 (mismo filtro Philips serie M). Maestro de códigos 19/11/2026'),
  (8913, '1517002', 'renombre', 'filtro konsung', 'Tapa de filtro de aire BMC G2S', 'Vuelve a ser la tapa de filtro BMC G2S del artículo 1517002; su carga pasó a la 1208056. Maestro de códigos 19/11/2026'),
  (64, '1409037', 'renombre', 'CABLE DOBLE8', 'CABLE 1 X 1 MM ROJO', 'Vuelve a ser el cable del artículo 1409037 (ME-043 del maestro); el cable tipo «8» es la 1508001 o la ME095. Maestro de códigos 19/11/2026'),
  (3345, '1201034', 'renombre', 'Para reutilizar', 'Máscara nasal BMC-N6S "s,m,l"', 'Recupera el nombre del artículo de Bejerman. Maestro de códigos 19/11/2026'),
  (9264, 'FL001', 'baja', 'Articulo mal creado', NULL, 'Artículo dado de baja en Bejerman, sin uso en NEXORA. Maestro de códigos 19/11/2026'),
  (9267, 'LA003', 'baja', 'Articulo mal creado', NULL, 'Artículo dado de baja en Bejerman, sin uso en NEXORA. Maestro de códigos 19/11/2026'),
  (9279, 'ME094', 'baja', 'Articulo mal creado', NULL, 'Artículo dado de baja en Bejerman, sin uso en NEXORA. Maestro de códigos 19/11/2026'),
  (4177, 'PS054', 'baja', 'Articulo cabiado de codigo', NULL, 'Artículo dado de baja en Bejerman, sin uso en NEXORA. Maestro de códigos 19/11/2026'),
  (8914, '1514004', 'equipos', NULL, NULL, 'Nota: el maestro de códigos lo da también para JAY-5; se deja JAY-5Q / JAY-5AW según Longfian y el uso. Maestro de códigos 19/11/2026'),
  (8701, '1514022', 'renombre', 'LABIO DE BOMBA DE VACIO MOTORCOM', 'Labio de bomba de vacío MOTORCOM MOVI VAC', 'Nombre para el alta en Bejerman. Maestro de códigos 19/11/2026'),
  (2183, '1514023', 'renombre', 'FLAPPER BOMBA DE VACIO MOVI VAC', 'Flapper de bomba de vacío MOTORCOM MOVI VAC', 'Nombre para el alta en Bejerman; multiplicador 3 (pieza interna de la bomba) y equipo Movi-vac A-550. Maestro de códigos 19/11/2026'),
  (7899, '1218012', 'recodificacion', NULL, NULL, 'Código actualizado de 1218009 a 1218012 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (7899, '1218012', 'alta_provisoria', NULL, 'PROLONGADOR DE SENSOR DE FLUJO/PRESIÓN MAGNAMED', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (7863, '1502027', 'recodificacion', NULL, NULL, 'Código actualizado de 1502010 a 1502027 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (7863, '1502027', 'alta_provisoria', NULL, 'PLACA PRINCIPAL G2 T-25T PARA BMC', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (517, '1208067', 'recodificacion', NULL, NULL, 'Código actualizado de 1208042 a 1208067 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (517, '1208067', 'alta_provisoria', NULL, 'FILTRO SILENCIADOR P/CONCENTRADOR EVER FLO', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (82, '1208065', 'recodificacion', NULL, NULL, 'Código actualizado de SP507 a 1208065 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (82, '1208065', 'alta_provisoria', NULL, 'FILTRO PART.MEDIAS CONC.REPIRONICS MILLENIUM (EXTERNO)', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (83, '1208066', 'recodificacion', NULL, NULL, 'Código actualizado de SP817 a 1208066 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (83, '1208066', 'alta_provisoria', NULL, 'FILTRO CPAP SERIE M (KIT 2 FILTROS)', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (33, '1502028', 'recodificacion', NULL, NULL, 'Código actualizado de SP814 a 1502028 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (33, '1502028', 'alta_provisoria', NULL, 'PLACA DE CONTROL B-25S G2S', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (7892, '1212029', 'recodificacion', NULL, NULL, 'Código actualizado de 1212025 a 1212029 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (7892, '1212029', 'alta_provisoria', NULL, 'SENSOR O2% ALTO FLUJO', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (7872, '1212030', 'recodificacion', NULL, NULL, 'Código actualizado de 1212026 a 1212030 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (7872, '1212030', 'alta_provisoria', NULL, 'SENSOR DISTAL MAGNAMED', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (3579, '1212031', 'recodificacion', NULL, NULL, 'Código actualizado de 1212005 a 1212031 y desvinculado de Bejerman. Maestro de códigos 19/11/2026'),
  (3579, '1212031', 'alta_provisoria', NULL, 'Sensor de sat. c/broche NELLCOR pediátrico 315P', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (7, '1502029', 'recodificacion', NULL, NULL, 'Código actualizado de SC-101 a 1502029. Maestro de códigos 19/11/2026'),
  (7, '1502029', 'alta_provisoria', NULL, 'PLACA PRINCIPAL BPAP 25A & 25T', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (8, '1502030', 'recodificacion', NULL, NULL, 'Código actualizado de SC-104 a 1502030. Maestro de códigos 19/11/2026'),
  (8, '1502030', 'alta_provisoria', NULL, 'PLACA PRINCIPAL BPAP 30T', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (2198, '1502031', 'recodificacion', NULL, NULL, 'Código actualizado de MP-013 a 1502031. Maestro de códigos 19/11/2026'),
  (2198, '1502031', 'alta_provisoria', NULL, 'PLACA DE CONTROL', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (157, '1514020', 'recodificacion', NULL, NULL, 'Código actualizado de PS-050 a 1514020. Maestro de códigos 19/11/2026'),
  (157, '1514020', 'alta_provisoria', NULL, 'CAMISAS COMPRESOR THOMAS 2619/2669 X 2 UNIDADES', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (158, '1514021', 'recodificacion', NULL, NULL, 'Código actualizado de PS-051 a 1514021. Maestro de códigos 19/11/2026'),
  (158, '1514021', 'alta_provisoria', NULL, 'CAMISAS COMPRESOR THOMAS 2650 X 2 UNIDADES', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (8701, '1514022', 'recodificacion', NULL, NULL, 'Código actualizado de 1421001 a 1514022. Maestro de códigos 19/11/2026'),
  (8701, '1514022', 'alta_provisoria', NULL, 'LABIO DE BOMBA DE VACIO MOTORCOM', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (2183, '1514023', 'recodificacion', NULL, NULL, 'Código actualizado de 1420001 a 1514023. Maestro de códigos 19/11/2026'),
  (2183, '1514023', 'alta_provisoria', NULL, 'FLAPPER BOMBA DE VACIO MOVI VAC', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (122, '1517016', 'recodificacion', NULL, NULL, 'Código actualizado de MP-016 a 1517016. Maestro de códigos 19/11/2026'),
  (122, '1517016', 'alta_provisoria', NULL, 'BASE CONCENTRADOR LONGFIAN JAY 5-Q', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (2200, '1517017', 'recodificacion', NULL, NULL, 'Código actualizado de MP-015 a 1517017. Maestro de códigos 19/11/2026'),
  (2200, '1517017', 'alta_provisoria', NULL, 'GUIA CALIBRACION', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (190, '1517018', 'recodificacion', NULL, NULL, 'Código actualizado de MP-042 a 1517018. Maestro de códigos 19/11/2026'),
  (190, '1517018', 'alta_provisoria', NULL, 'MANIJA VOLCABLE P/VALVULA SUPERIOR CON ESPINA', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (149, '1517019', 'recodificacion', NULL, NULL, 'Código actualizado de PS-021 a 1517019. Maestro de códigos 19/11/2026'),
  (149, '1517019', 'alta_provisoria', NULL, 'TRABA SOPORTE DE MASTIL', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  (2202, '1517020', 'recodificacion', NULL, NULL, 'Código actualizado de PM-003 a 1517020. Maestro de códigos 19/11/2026'),
  (2202, '1517020', 'alta_provisoria', NULL, 'SOPORTE MARBEL PARA MASTIL', 'Código local provisional; requiere vinculación explícita con Bejerman. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1218009'), '1218009', 'alta', NULL, 'Prolongador de SpO2 KONSUNG CS01', 'Ficha del artículo de Bejerman 1218009, separada de la pieza de NEXORA con la que estaba unida. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1502010'), '1502010', 'alta', NULL, 'Placa base para concentrador BMC S01 5B', 'Ficha del artículo de Bejerman 1502010, separada de la pieza de NEXORA con la que estaba unida. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1208042'), '1208042', 'alta', NULL, 'Carcasa del cuerpo del filtro del compresor Inogen G3 SP-516', 'Ficha del artículo de Bejerman 1208042, separada de la pieza de NEXORA con la que estaba unida. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = '1208056'), '1208056', 'alta', NULL, 'Filtro interno KONSUNG KSOC-5', 'Ficha del artículo de Bejerman 1208056, separada de la pieza de NEXORA con la que estaba unida. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'MP-013'), 'MP-013', 'alta', NULL, 'CARCAZA SUPERIOR BASE MARBEL 320', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'MP-015'), 'MP-015', 'alta', NULL, 'CARCAZA SUPERIOR BASE MARBEL GRANDE', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'MP-016'), 'MP-016', 'alta', NULL, 'CARCAZA INFERIOR BASE MARBEL GRANDE', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'MP-042'), 'MP-042', 'alta', NULL, 'CARCAZA SUPERIOR C-600', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'PS-021'), 'PS-021', 'alta', NULL, 'SOPORTE BASE', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'PS-050'), 'PS-050', 'alta', NULL, 'SOPORTE SUPERIOR COMPRESOR', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'PS-051'), 'PS-051', 'alta', NULL, 'SOPORTE INFERIOR COMPRESOR', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'PM-003'), 'PM-003', 'alta', NULL, 'GRAMPA SOPORTE PARA RESPIRADOR', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026'),
  ((SELECT id FROM catalogo_repuestos WHERE codigo = 'SC-104'), 'SC-104', 'alta', NULL, 'PLACA LLAVE DE ENCENDIDO', 'Pieza del maestro de códigos con su código. Maestro de códigos 19/11/2026');

-- 7) Postcheck.
DO $$
BEGIN
  IF FALSE
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8405)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8405)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8405)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8380)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8380)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8380)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 2193)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 2193)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 2193)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 4185)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 4185)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 4185)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 124)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 124)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 124)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 135)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 135)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 135)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 136)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 136)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 136)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 193)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 193)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 193)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8915)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8915)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8915)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8916)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8916)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8916)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8920)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8920)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8920)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 9141)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 9141)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 9141)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 87)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 87)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 87)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 68)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 68)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 68)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 205)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 205)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 205)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 204)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 204)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 204)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 210)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 210)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 210)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 212)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 212)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 212)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 2217)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 2217)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 2217)
     OR EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id = 8913)
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id = 8913)
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id = 8913) THEN
    RAISE EXCEPTION 'Postcheck: alguna ficha vaciada todavía tiene renglones.';
  END IF;
  IF (SELECT COUNT(*) FROM quote_items WHERE repuesto_id = 9269) < 24 OR (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 8262) < 32
     OR (SELECT COUNT(*) FROM technical_intervention_items WHERE repuesto_id = 9290) < 20 OR (SELECT COUNT(*) FROM quote_items WHERE repuesto_id = 9290) < 10 THEN
    RAISE EXCEPTION 'Postcheck: las fichas de destino no recibieron su historia.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos WHERE codigo IN ('1218009','1502010','1208042','1208056') AND bejerman_codigo = codigo AND activo) <> 4
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE codigo IN ('MP-013','MP-015','MP-016','MP-042','PS-021','PS-050','PS-051','PM-003','SC-104')) <> 9
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (7899,7863,517,82,83,33,7892,7872,3579,7,8,2198,157,158,8701,2183,122,2200,190,149,2202) AND codigo IN ('1218012','1502027','1208067','1208065','1208066','1502028','1212029','1212030','1212031','1502029','1502030','1502031','1514020','1514021','1514022','1514023','1517016','1517017','1517018','1517019','1517020')) <> 21
     OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id IN (7899,7863,517,82,83,33,7892,7872,3579) AND bejerman_codigo IS NOT NULL) THEN
    RAISE EXCEPTION 'Postcheck: las fichas nuevas o recodificadas no quedaron como se esperaba.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id IN (7899, 7863, 517, 82,83,33,7892,7872,3579))
     OR (SELECT COALESCE(SUM(stock_real),0) FROM repuestos_stock_bejerman WHERE partida = '' AND repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1218009')) <> 30
     OR (SELECT COUNT(*) FROM repuestos_partidas_bejerman WHERE repuesto_id = (SELECT id FROM catalogo_repuestos WHERE codigo = '1218009')) <> 30
     OR (SELECT COUNT(*) FROM repuestos_compras_historial WHERE repuesto_id IN (SELECT id FROM catalogo_repuestos WHERE codigo IN ('1218009','1502010','1208042'))) <> 35 THEN
    RAISE EXCEPTION 'Postcheck: el stock, las partidas o las compras de Bejerman no pasaron a las fichas nuevas.';
  END IF;
  IF EXISTS (SELECT 1 FROM quotes q, jsonb_array_elements(COALESCE(q.technical_snapshot->'items','[]'::jsonb)) e
              WHERE q.id IN (16105,16115,16109,16120) AND e->>'repuesto_id' IN ('8915','8380','8920'))
     OR (SELECT COUNT(*) FROM repuestos_presupuesto_operaciones WHERE id IN (8,21) AND estado = 'pending'
           AND (request_payload->'items'->0->>'vinculado')::boolean) <> 2 THEN
    RAISE EXCEPTION 'Postcheck: las fotos técnicas o los consumos no quedaron al día.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Maestro de códigos 19/11/2026%') <> 104 THEN
    RAISE EXCEPTION 'Postcheck: no están los 104 registros de repuestos_cambios.';
  END IF;
END
$$;

\echo '=== Fichas tocadas ==='
SELECT c.id, c.codigo, LEFT(c.nombre, 55) AS nombre, c.bejerman_codigo AS bej, c.activo AS act, c.costo_usd, c.multiplicador AS mult, c.stock_on_hand AS stock,
       (SELECT COUNT(*) FROM quote_items qi WHERE qi.repuesto_id = c.id) AS pres,
       (SELECT COUNT(*) FROM technical_intervention_items t WHERE t.repuesto_id = c.id) AS cargas
  FROM catalogo_repuestos c
 WHERE c.id IN (7,8,33,64,68,82,83,87,122,124,135,136,149,157,158,190,193,194,204,205,210,212,495,517,554,567,593,641,2113,2183,2193,2198,2200,2202,2217,3345,3579,3825,4177,4185,4306,7861,7863,7872,7892,7899,8210,8262,8380,8405,8698,8701,8913,8914,8915,8916,8920,9141,9250,9264,9267,9269,9271,9272,9275,9279,9280,9282,9288,9289,9290,9291,9294,9312,9320) OR c.codigo IN ('1218009','1502010','1208042','1208056','MP-013','MP-015','MP-016','MP-042','PS-021','PS-050','PS-051','PM-003','SC-104')
 ORDER BY c.codigo;
