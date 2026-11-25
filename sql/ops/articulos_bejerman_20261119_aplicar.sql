-- Toda ficha activa de NEXORA (salvo los usados) con un artículo de Bejerman del mismo código. 19/11/2026.
-- Pedido del jefe: «solucionalo todo, dejalo consistente con Bejerman y con lo que te pasé en el Excel». Sigue a
-- maestro_codigos_20261119_aplicar.sql. Este script sólo prepara NEXORA; los artículos se crean después en Bejerman con
-- outputs/articulos_bejerman_20261119/alta_lote.py (mismo camino que «Vincular o crear en Bejerman»), que vincula cada ficha.
--   1) 14 fichas locales que repetían un artículo de Bejerman ya vinculado pasan su historia a esa ficha y se dan de baja
--      (válvulas VN001/VN002 y VN004, coolers TR001/CL001, bisagra BI001, repuestos Inogen SP503/SP553/SP557/SP700/SP701/SP707/SP710/SP714).
--   2) 5 fichas pasan al código de un artículo de Bejerman que no tenía ficha (1505002, 1213100, FI001, ME064, FA001).
--   3) 84 fichas toman un código con el criterio de Bejerman: las del maestro de códigos (letras) con la numeración que
--      Bejerman usó en junio para su subrubro (SC por posición en el maestro: SC-105 → 1416022) y las de códigos sueltos (DIR-, R…,
--      TR-69, 1601003). El código anterior queda en «N° de parte».
--   4) 92 fichas conservan su código (ya tiene el criterio y está libre en SEPID y MG BIO); se completa el subrubro y el nombre
--      queda igual a la descripción que tendrá en Bejerman (50 caracteres).
--   Los usados no se tocan: viven sólo en NEXORA. Los presupuestos cerrados conservan su código; los abiertos se actualizan.
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: articulos_bejerman_20261119_revertir.sql (antes de dar de alta los artículos en Bejerman).
SET client_encoding = 'UTF8';
\pset pager off

SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  malas text;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Artículos en Bejerman 19/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;
  IF to_regclass('public.ops_bkp_20261119_articulos') IS NOT NULL THEN
    RAISE EXCEPTION 'Ya existe el respaldo ops_bkp_20261119_articulos.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Maestro de códigos 19/11/2026%') <> 104 THEN
    RAISE EXCEPTION 'Falta la corrección del maestro (maestro_codigos_20261119_aplicar.sql).';
  END IF;
  SELECT string_agg(e.id::text, ', ') INTO malas
    FROM (VALUES
      (9237, '1207002', 'FUENTE 19V CPAP MINI M1'),
      (9339, '1208063', 'Filtro bacteriano para concentrador AirSep NewLife'),
      (9340, '1208064', 'Filtro de aire para concentrador Caire Companion'),
      (82, '1208065', 'FILTRO PART.MEDIAS CONC.REPIRONICS MILLENIUM (EXTERNO)'),
      (83, '1208066', 'FILTRO CPAP SERIE M (KIT 2 FILTROS)'),
      (7892, '1212029', 'SENSOR O2% ALTO FLUJO'),
      (7872, '1212030', 'SENSOR DISTAL MAGNAMED'),
      (3579, '1212031', 'Sensor de sat. c/broche NELLCOR pediátrico 315P'),
      (7899, '1218012', 'PROLONGADOR DE SENSOR DE FLUJO/PRESIÓN MAGNAMED'),
      (3874, '1402013', 'ARANDELA PLANA 3 x 10mm'),
      (8550, '1403014', 'Transistor BC 549 A-550'),
      (3896, '1403015', 'REGULADOR 7805'),
      (7898, '1501006', 'TURBINA NP1-TKD PARA G1'),
      (9142, '1502012', 'PLACA PRINCIPAL AIRSEP'),
      (9145, '1502013', 'PLACA PRINCIPAL Auto CPAP G1'),
      (7876, '1502014', 'PLACA FRONTAL OXI. COVIDIEN'),
      (7889, '1502015', 'PLACA CONTROL INOGEN G3 (REPUESTO DE COMPONENTES)'),
      (7890, '1502016', 'PLACA INOGEN G4'),
      (7903, '1502017', 'DC POWER BOARD INOGEN G4'),
      (7868, '1502018', 'FRU BUZZER CARD PB500'),
      (9236, '1502019', 'PLACA DE CONTROL CPAP MINI M1'),
      (9240, '1502020', 'PLACA PRINCIPAL A-550'),
      (7881, '1502021', 'KEYPAD PB560'),
      (9331, '1502022', 'Módulo de ECG para monitor Meditech G3G'),
      (7861, '1502023', 'PLACA CONTROL LONGFIAN JAY5/5Q'),
      (9133, '1502024', 'Placa OXYMAG PCB WITHOUT DISPLAY (FROM SN 5400 TO 18249)'),
      (7863, '1502027', 'PLACA PRINCIPAL G2 T-25T PARA BMC'),
      (33, '1502028', 'PLACA DE CONTROL B-25S G2S'),
      (7, '1502029', 'PLACA PRINCIPAL BPAP 25A & 25T'),
      (8, '1502030', 'PLACA PRINCIPAL BPAP 30T'),
      (2198, '1502031', 'PLACA DE CONTROL'),
      (7888, '1503002', 'CANISTER INOGEN G4'),
      (9157, '1503003', 'Kit Ceolitas Konsung KSOC-5'),
      (7859, '1504013', 'Canister ceolita EVERFLO + Válvula'),
      (7884, '1505003', 'COOLER  KONSUNG'),
      (7886, '1505004', 'COOLER LONGFIAN JAY'),
      (7901, '1505005', 'INOGEN G3 FAN 40X20 (COOLER)'),
      (7874, '1505007', 'Ventilador FRU BLOWER PB500 SERIES'),
      (9148, '1506002', 'Teclado mediled (s/n°<4000)'),
      (9336, '1506003', 'Teclado del módulo de control para incubadora Medix PC-305'),
      (9338, '1507007', 'Conector plástico interno para concentrador Konsung KSOC-5'),
      (9150, '1507008', 'Traba cable "safe lock"'),
      (9242, '1507009', 'JACK'),
      (9137, '1508006', 'DISPLAY BACKLIGHT CABLE'),
      (9151, '1508007', 'Cable alimentación 220vca std arg'),
      (9335, '1508008', 'Cableado del módulo de control para incubadora Medix PC-305'),
      (9238, '1509009', 'FMAX BATTERY SET - Batería Fleximag MAX'),
      (7885, '1509012', 'BATERÍA GEL 6V 7Ah'),
      (8917, '1510005', 'SILENCIADOR LONGFIAN JAY-5/JAY-10'),
      (8918, '1510006', 'SILENCIADOR LONGFIAN JAY-5Q'),
      (9158, '1510008', 'Kir compresor + rulemanes Yuwell mini'),
      (8919, '1510009', 'SILENCIADOR KONSUNG'),
      (7887, '1511002', 'PANEL INTERFAZ DE USUARIO COMPATIBLE C/CONC G3'),
      (9135, '1511003', 'KIT ROTARY KNOB'),
      (9153, '1511004', 'Contador mediled'),
      (9149, '1512002', 'Panel acrilico c/filtro (s/n° < 4000)'),
      (9154, '1512003', 'Carcazas modulo comando natalcare'),
      (9155, '1512004', 'Traba puerta'),
      (9341, '1514016', 'Flapper de compresor para concentrador Longfian JAY-5'),
      (9140, '1514017', 'COMPRESOR AirSep New Life'),
      (156, '1514018', 'KIT S/CAMISAS COMPRESOR THOMAS 2650 (GRANDES)'),
      (157, '1514020', 'CAMISAS COMPRESOR THOMAS 2619/2669 X 2 UNIDADES'),
      (158, '1514021', 'CAMISAS COMPRESOR THOMAS 2650 X 2 UNIDADES'),
      (9138, '1515002', 'FIO2 CONCENTRATION MEASUREMENT CELL - INTERNAL'),
      (7864, '1516010', 'BRAZO ARTICULADO MAGNAMED'),
      (7867, '1516011', 'CIRCUITO PACIENTE MAGNAMED 22mm 0,8m'),
      (7870, '1516012', 'CIRCUITO PACIENTE MAGNAMED 22mm 0,6m'),
      (7880, '1516013', 'DIFRAGMA MAGNAMED'),
      (7894, '1516014', 'FILTRO EXTERNO MAGNAMED'),
      (7896, '1516015', 'TRAMPA DE AGUA MAGNAMED'),
      (7897, '1516016', 'MANGUERA DE O2 MAGNAMED'),
      (9132, '1516017', 'TS PNEUMATIC BLOCK FOR OXYMAG'),
      (9147, '1517005', 'Soporte metálico para reparación de base rodante LONGFIAN'),
      (9241, '1517006', 'PULSADOR BISAL'),
      (9243, '1517007', 'SOPORTE JACK'),
      (9327, '1517008', 'Rueda para base de concentrador Longfian JAY-5/JAY-5Q'),
      (9328, '1517009', 'Banda elástica para concentrador Longfian JAY-5Q'),
      (9332, '1517010', 'Porta filtro externo Longfian JAY-5/JAY-5Q'),
      (9333, '1517011', 'Porta filtro interno Longfian JAY-5/JAY-5Q/JAY-10'),
      (9334, '1517012', 'Mangueras internas para bomba de aspiración EI K-135'),
      (9337, '1517013', 'Conjunto de desagote para incubadora Medix PC-305'),
      (9342, '1517014', 'Sensor de flujo para BPAP BMC G1'),
      (9344, '1517015', 'Soporte de cable de alimentación para concentrador AirSep NewLife'),
      (122, '1517016', 'BASE CONCENTRADOR LONGFIAN JAY 5-Q'),
      (2200, '1517017', 'GUIA CALIBRACION'),
      (190, '1517018', 'MANIJA VOLCABLE P/VALVULA SUPERIOR CON ESPINA'),
      (149, '1517019', 'TRABA SOPORTE DE MASTIL'),
      (2202, '1517020', 'SOPORTE MARBEL PARA MASTIL'),
      (7909, '1519004', 'VÁLVULA PILOT EVERFLO'),
      (7911, '1519005', 'FEED WASTE MANIFOLD Service Part G4'),
      (8912, '1519006', 'ELECTROVÁLVULA LONGFIAN JAY-5Q'),
      (9131, '1519007', 'Solenoide AirSep NewLife'),
      (9134, '1519008', 'KIT 30LPM PROPORTIONAL VALVE'),
      (9136, '1519009', 'KIT 200LPM PROPORTIONAL VALVE'),
      (9343, '1519010', 'Silenciador de válvulas para concentrador AirSep NewLife'),
      (8911, '1519011', 'ELECTROVÁLVULA LONGFIAN JAY-5/JAY-10'),
      (7877, '1519012', 'VÁLVULLA INTEGRADA MAGNAMED'),
      (7907, '1519013', 'PRODUCT MANIFOLD KIT Service Part G4'),
      (7912, '1520001', 'Transformador LONGFIAN 220V - 15V 0,2A'),
      (7913, '1520002', 'CONVERTIDOR 12V-19V (1,3A 25W)'),
      (7908, '1521001', 'CAPACITORES 8uf'),
      (7910, '1521002', 'CAPACITORES 10uf'),
      (7902, '1522001', 'FLOWMETER LONGFIAN JAY-5'),
      (7891, '1522002', 'FLOWMETER LONGFIAN JAY-10'),
      (7904, '1522003', 'FLOWMETER LONGFIAN JAY-5Q'),
      (7906, '1522004', 'CAUDALIMETRO ALTO FLUJO'),
      (7875, '1522005', 'KIT MEDIDOR DE FIo2'),
      (9329, '1522006', 'Perilla de flowmeter Longfian JAY-5 (impresa en 3D)'),
      (9330, '1523002', 'Bomba NIBP para monitor EDAN M3'),
      (9152, '1601003', 'Cobertor luminico mediled'),
      (3897, 'CE-016', 'CIRCUITO INTEGRADO LM3914N'),
      (3898, 'CE-017', 'TIRA DE 10 LED AMARILLO'),
      (8159, 'DIR-02C', 'Filtro de aire (Pack x 4)PC-305'),
      (8165, 'DIR-10', 'Sensor temperatura de piel reusable PC-307'),
      (8160, 'DIR-17', 'Pasacánulas cristal x 2 PC-305'),
      (3929, 'ET-006', 'ETIQUETA BASE MARBEL 400'),
      (3986, 'ME-019', 'CONECTOR TIPO JAPONES 2 VIAS HEMBRA A CABLE'),
      (3994, 'ME-027', 'LLAVE REDONDA C/LUZ UNIPOLAR'),
      (3995, 'ME-028', 'TOMA DE ALIMENTACION DOBLE'),
      (3996, 'ME-029', 'PRENSACABLE 1/2" COLOR GRIS'),
      (4038, 'ME-071', 'ZOCALO PARA CIRCUITO INTEGRADO 9 + 9 PATAS'),
      (4039, 'ME-072', 'ZOCALO PARA CIRCUITO INTEGRADO 10+10 PATAS'),
      (194, 'ME-081', 'BATERIA 6V 2,9 A/H'),
      (4077, 'MP-010', 'CARCAZA SUPERIOR ASPIRADOR'),
      (4078, 'MP-011', 'TAPA INFERIOR ASPIRADOR'),
      (9371, 'MP-013', 'CARCAZA SUPERIOR BASE MARBEL 320'),
      (2199, 'MP-014', 'CARCAZA INFERIOR BASE MARBEL 320'),
      (9372, 'MP-015', 'CARCAZA SUPERIOR BASE MARBEL GRANDE'),
      (9373, 'MP-016', 'CARCAZA INFERIOR BASE MARBEL GRANDE'),
      (4096, 'MP-029', 'PRECINTO PLASTICOS 250 MM'),
      (4100, 'MP-033', 'MALLA PLASTICA MOSQUITERO'),
      (4102, 'MP-035', 'CARCAZA FRENTE ASPIRADOR'),
      (4103, 'MP-036', 'CARCAZA POSTERIOR ASPIRADOR'),
      (9374, 'MP-042', 'CARCAZA SUPERIOR C-600'),
      (4110, 'MP-043', 'CARCAZA INFERIOR C-600'),
      (4111, 'MP-044', 'CARCAZA LATERAL C-600'),
      (4115, 'MP-048', 'CODO DOBLE ESPIGA'),
      (4118, 'MV-001', 'TIRA DE VELCRO'),
      (21, 'PF-001', 'PORTA FILTRO CPAP/BPAP GII BMC'),
      (4125, 'PM-002', 'SOPORTE RESPIRADOR PLEGADO S/GRAMPA'),
      (9378, 'PM-003', 'GRAMPA SOPORTE PARA RESPIRADOR'),
      (4143, 'PS-020', 'SOPORTE INTERIOR MANIJA'),
      (9375, 'PS-021', 'SOPORTE BASE'),
      (4145, 'PS-022', 'GRAMPA FIJACION INOX. 130MM'),
      (4146, 'PS-023', 'PICO SALIDA VACIO'),
      (4147, 'PS-024', 'O´RING'),
      (4149, 'PS-026', 'PATA DE GOMA'),
      (4150, 'PS-027', 'BUJE ADAPTADOR SILENCIADOR'),
      (4152, 'PS-029', 'VALVULA ARANDELA'),
      (4153, 'PS-030', 'PORTA VALVULAS'),
      (4154, 'PS-031', 'O´RING'),
      (4155, 'PS-032', 'ARO FIJADOR DE CANISTER'),
      (4156, 'PS-033', 'CONO SOPORTE DE ARO CANISTER'),
      (4157, 'PS-034', 'CONECTOR  BCE. VACUOMETRO 3/8" NF'),
      (4158, 'PS-035', 'SILENCIADOR ROSCA 1/8'),
      (4159, 'PS-036', 'O´RING'),
      (4160, 'PS-037', 'GOMA ESPONJA 8 X 20 MM X 70MM'),
      (4161, 'PS-038', 'TAPA POSTERIOR PINTADO NEGRO'),
      (4163, 'PS-040', 'GOMA ESPONJA 10 X 20 MM'),
      (4171, 'PS-048', 'SOPORTE FRASCO COLECTOR DIAMETRO 5 MM'),
      (9376, 'PS-050', 'SOPORTE SUPERIOR COMPRESOR'),
      (9377, 'PS-051', 'SOPORTE INFERIOR COMPRESOR'),
      (8164, 'R11391', 'Turbina (eje 5mm) PC-307'),
      (8162, 'R12116', 'Bisagra portillo PC-307'),
      (8161, 'R12146', 'Traba portillo PC-307'),
      (8158, 'R20103', 'Manga portillo iris PC-305'),
      (8167, 'R23465', 'Burlete portillo puerta lateral PC-307'),
      (8163, 'R25266', 'Pasacánulas angular PC-307'),
      (8166, 'R31852/1', 'Perilla mov. Módulo de comandos PC-307'),
      (4189, 'RE-003', 'RESORTE DIAMETRO 5 MM'),
      (4232, 'SC-001', 'SUBCONJUNTO CALEFACTOR'),
      (4233, 'SC-002', 'SUBCONJ. CARCAZA SUPERIOR COMPLETA'),
      (4234, 'SC-003', 'SUBCONJ. MECANIZADO CARCAZA INFERIOR'),
      (4235, 'SC-004', 'SUBCONJ. CARCAZA LATERAL'),
      (4236, 'SC-005', 'SUBCONJ. PORTA TERMISTOR'),
      (4237, 'SC-006', 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR'),
      (4238, 'SC-007', 'SUBCONJUNTO PLAQUETA ARMADA'),
      (2191, 'SC-008', 'PLACA DE CONTROL MARBEL'),
      (4240, 'SC-009', 'SUBCONJUNTO CALEFACTOR C-600'),
      (4241, 'SC-010', 'SOPORTE MASTIL MODELO SM'),
      (4242, 'SC-011', 'SUBCONJ. CARCAZA SUPERIOR COMPLETA'),
      (4243, 'SC-012', 'SUBCONJ. MECANIZADO CARCAZA INFERIOR'),
      (4244, 'SC-013', 'SUBCONJ.CARCAZA TRASERA'),
      (4245, 'SC-014', 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR'),
      (4246, 'SC-015', 'SUBCONJUNTO PLAQUETA ARMADA C-600'),
      (4247, 'SC-020', 'SOPORTE TIPO RESPIRADOR MODELO SR'),
      (2184, 'SC-102', 'CABLE ACCESORIO DE 12V ENCENDEDOR DE AUTOMOTOR'),
      (4251, 'SC-103', 'ADAPTADOR FICHA ENCENDEDOR A BATERIA'),
      (9379, 'SC-104', 'PLACA LLAVE DE ENCENDIDO'),
      (4253, 'SC-105', 'CONJUNTO NEUMATICO MOVI VAC A-550'),
      (2201, 'SC-106', 'GABINETE COMPLETO'),
      (4255, 'SC-107', 'TAPA POSTERIOR MOVI VAC A-550'),
      (4260, 'SC-112', 'GABINETE MOVI VAC A-220'),
      (4261, 'SC-113', 'TAPA POSTERIOR MOVI VAC A-220'),
      (8168, 'TR-69', 'Filtro de aire (Paq x 4) PC-307')
    ) AS e(id, codigo, nombre)
    LEFT JOIN catalogo_repuestos c ON c.id = e.id
   WHERE c.id IS NULL OR c.codigo <> e.codigo OR c.nombre <> e.nombre OR NOT c.activo OR c.bejerman_codigo IS NOT NULL
      OR COALESCE(c.tipo_articulo,'nuevo') <> 'nuevo';
  IF malas IS NOT NULL THEN
    RAISE EXCEPTION 'Estas fichas cambiaron desde el relevamiento: %', malas;
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN (VALUES (9259, 'BI001', TRUE), (8484, 'VN004', FALSE), (4294, 'SP707', TRUE), (23, 'SP557', TRUE), (45, 'SP700', TRUE), (205, 'SP701', TRUE), (4270, 'SP553', TRUE), (4263, 'SP503', TRUE), (214, 'SP714', TRUE), (4297, 'SP710', TRUE), (9299, 'VN002', TRUE), (9298, 'VN001', TRUE), (9261, 'CL001', TRUE), (9295, 'TR001', TRUE)) AS t(id, bej, act) ON t.id = c.id
       WHERE c.bejerman_codigo = t.bej AND c.codigo = t.bej AND c.activo = t.act) <> 14 THEN
    RAISE EXCEPTION 'Alguna ficha de destino de las unificaciones cambió.';
  END IF;
  IF EXISTS (SELECT 1 FROM catalogo_repuestos WHERE UPPER(BTRIM(codigo)) IN ('FA001','1505002','1213100','ME064','FI001','1517027','1403016','1403017','1212032','1517021','1407025','1409063','1409064','1409065','1409066','1409067','1409068','1409069','1411037','1411038','1411039','1411040','1411041','1411042','1411043','1411044','1411045','1411046','1411047','1411048','1411049','1411050','1413055','1517028','1419002','1419003','1413034','1413035','1413036','1413037','1413038','1413039','1413040','1413041','1413042','1413043','1413044','1413045','1413046','1413047','1413048','1413049','1413050','1413051','1413052','1413053','1413054','1501007','1517022','1517023','1517024','1517025','1517026','1414002','1416001','1416002','1416003','1416004','1416005','1416006','1416007','1416008','1416009','1416010','1416011','1416012','1416013','1416014','1416015','1416016','1416019','1416020','1416021','1416022','1416023','1416024','1416029','1416030','1208068')
                OR UPPER(BTRIM(COALESCE(bejerman_codigo,''))) IN ('FA001','1505002','1213100','ME064','FI001','1517027','1403016','1403017','1212032','1517021','1407025','1409063','1409064','1409065','1409066','1409067','1409068','1409069','1411037','1411038','1411039','1411040','1411041','1411042','1411043','1411044','1411045','1411046','1411047','1411048','1411049','1411050','1413055','1517028','1419002','1419003','1413034','1413035','1413036','1413037','1413038','1413039','1413040','1413041','1413042','1413043','1413044','1413045','1413046','1413047','1413048','1413049','1413050','1413051','1413052','1413053','1413054','1501007','1517022','1517023','1517024','1517025','1517026','1414002','1416001','1416002','1416003','1416004','1416005','1416006','1416007','1416008','1416009','1416010','1416011','1416012','1416013','1416014','1416015','1416016','1416019','1416020','1416021','1416022','1416023','1416024','1416029','1416030','1208068')) THEN
    RAISE EXCEPTION 'Algún código nuevo ya está usado en NEXORA.';
  END IF;
  IF EXISTS (SELECT 1 FROM quote_items qi JOIN quotes qq ON qq.id = qi.quote_id
              WHERE qi.repuesto_id IN (9152,3897,3898,8165,8160,3929,3986,3994,3995,3996,4038,4039,194,4077,4078,9371,2199,9372,9373,4096,4100,4102,4103,9374,4110,4111,4115,4118,21,4125,9378,4143,9375,4145,4146,4147,4149,4150,4152,4153,4154,4155,4156,4157,4158,4159,4160,4161,4163,4171,9376,9377,8164,8161,8158,8167,8163,8166,4189,4232,4233,4234,4235,4236,4237,4238,2191,4240,4241,4242,4243,4244,4245,4246,4247,2184,4251,9379,4253,2201,4255,4260,4261,8168,9237,7868,7896,7913,8159) AND qq.estado::text IN ('pendiente','emitido','presupuestado')
                AND qi.id NOT IN (4822,4913,4825)) THEN
    RAISE EXCEPTION 'Hay presupuestos abiertos nuevos con fichas que cambian de código: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM quotes qq, jsonb_array_elements(COALESCE(qq.technical_snapshot->'items','[]'::jsonb)) e
              WHERE qq.estado::text IN ('pendiente','emitido','presupuestado')
                AND e->>'repuesto_id' IN ('9152','3897','3898','8165','8160','3929','3986','3994','3995','3996','4038','4039','194','4077','4078','9371','2199','9372','9373','4096','4100','4102','4103','9374','4110','4111','4115','4118','21','4125','9378','4143','9375','4145','4146','4147','4149','4150','4152','4153','4154','4155','4156','4157','4158','4159','4160','4161','4163','4171','9376','9377','8164','8161','8158','8167','8163','8166','4189','4232','4233','4234','4235','4236','4237','4238','2191','4240','4241','4242','4243','4244','4245','4246','4247','2184','4251','9379','4253','2201','4255','4260','4261','8168','9237','7868','7896','7913','8159','7889','7890','7903','7888','7884','7886','7901','7887','7909','7911','8912','8911','7907','8162')
                AND qq.id NOT IN (16107,16121,16115)) THEN
    RAISE EXCEPTION 'Hay otra foto técnica abierta con estas fichas: relevar de nuevo.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_presupuesto_operaciones o, jsonb_array_elements(COALESCE(o.request_payload->'items','[]'::jsonb)) e
              WHERE o.estado NOT IN ('succeeded','cancelled') AND o.id NOT IN (20, 22)
                AND e->>'repuesto_id' IN ('7','8','21','33','82','83','122','149','156','157','158','190','194','2184','2191','2198','2199','2200','2201','2202','3579','3874','3896','3897','3898','3929','3986','3994','3995','3996','4038','4039','4077','4078','4096','4100','4102','4103','4110','4111','4115','4118','4125','4143','4145','4146','4147','4149','4150','4152','4153','4154','4155','4156','4157','4158','4159','4160','4161','4163','4171','4189','4232','4233','4234','4235','4236','4237','4238','4240','4241','4242','4243','4244','4245','4246','4247','4251','4253','4255','4260','4261','7859','7861','7863','7864','7867','7868','7870','7872','7874','7875','7876','7877','7880','7881','7884','7885','7886','7887','7888','7889','7890','7891','7892','7894','7896','7897','7898','7899','7901','7902','7903','7904','7906','7907','7908','7909','7910','7911','7912','7913','8158','8159','8160','8161','8162','8163','8164','8165','8166','8167','8168','8550','8911','8912','8917','8918','8919','9131','9132','9133','9134','9135','9136','9137','9138','9140','9142','9145','9147','9148','9149','9150','9151','9152','9153','9154','9155','9157','9158','9236','9237','9238','9240','9241','9242','9243','9327','9328','9329','9330','9331','9332','9333','9334','9335','9336','9337','9338','9339','9340','9341','9342','9343','9344','9371','9372','9373','9374','9375','9376','9377','9378','9379')) THEN
    RAISE EXCEPTION 'Hay otro movimiento de stock pendiente con estas fichas: revisarlo antes.';
  END IF;
  IF EXISTS (SELECT 1 FROM production_component_guards WHERE order_id IS NOT NULL) THEN
    RAISE EXCEPTION 'Hay componentes de producción en revisión: esperar.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_stock_bejerman WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM repuestos_compras_historial WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM repuestos_stock_local WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM repuestos_conteos WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM technical_catalog_requests WHERE resolved_catalog_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM preventivo_plan_repuestos WHERE catalogo_repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM preventivo_repuesto_plantillas WHERE catalogo_repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM production_order_components WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162)) THEN
    RAISE EXCEPTION 'Alguna ficha que se unifica tiene filas en tablas que este script no mueve.';
  END IF;
  IF EXISTS (SELECT 1 FROM repuestos_proveedores a JOIN repuestos_proveedores b ON b.proveedor_id = a.proveedor_id
              JOIN (VALUES (7889, 23), (7890, 45), (7903, 205), (7888, 214), (7884, 9261), (7886, 9295), (7901, 4270), (7887, 4263), (7909, 8484), (7911, 4294), (8912, 9299), (8911, 9298), (7907, 4297), (8162, 9259)) AS m(src, dst) ON a.repuesto_id = m.src AND b.repuesto_id = m.dst) THEN
    RAISE EXCEPTION 'Una ficha de destino ya tiene el mismo proveedor que su origen.';
  END IF;
END
$$;

CREATE TABLE ops_bkp_20261119_articulos (tabla text NOT NULL, fila_id bigint NOT NULL, datos jsonb NOT NULL, PRIMARY KEY (tabla, fila_id));
INSERT INTO ops_bkp_20261119_articulos
SELECT 'catalogo_repuestos', id, to_jsonb(c) FROM catalogo_repuestos c WHERE id IN (7,8,21,33,82,83,122,149,156,157,158,190,194,2184,2191,2198,2199,2200,2201,2202,3579,3874,3896,3897,3898,3929,3986,3994,3995,3996,4038,4039,4077,4078,4096,4100,4102,4103,4110,4111,4115,4118,4125,4143,4145,4146,4147,4149,4150,4152,4153,4154,4155,4156,4157,4158,4159,4160,4161,4163,4171,4189,4232,4233,4234,4235,4236,4237,4238,4240,4241,4242,4243,4244,4245,4246,4247,4251,4253,4255,4260,4261,7859,7861,7863,7864,7867,7868,7870,7872,7874,7875,7876,7877,7880,7881,7884,7885,7886,7887,7888,7889,7890,7891,7892,7894,7896,7897,7898,7899,7901,7902,7903,7904,7906,7907,7908,7909,7910,7911,7912,7913,8158,8159,8160,8161,8162,8163,8164,8165,8166,8167,8168,8550,8911,8912,8917,8918,8919,9131,9132,9133,9134,9135,9136,9137,9138,9140,9142,9145,9147,9148,9149,9150,9151,9152,9153,9154,9155,9157,9158,9236,9237,9238,9240,9241,9242,9243,9327,9328,9329,9330,9331,9332,9333,9334,9335,9336,9337,9338,9339,9340,9341,9342,9343,9344,9371,9372,9373,9374,9375,9376,9377,9378,9379,23,45,205,214,4263,4270,4294,4297,8484,9259,9261,9295,9298,9299)
UNION ALL SELECT 'quote_items', id, to_jsonb(t) FROM quote_items t WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162) OR id IN (4822,4913,4825)
UNION ALL SELECT 'technical_intervention_items', id, to_jsonb(t) FROM technical_intervention_items t WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162)
UNION ALL SELECT 'repuestos_movimientos', id, to_jsonb(t) FROM repuestos_movimientos t WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162)
UNION ALL SELECT 'repuestos_proveedores', id, to_jsonb(t) FROM repuestos_proveedores t WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162)
UNION ALL SELECT 'quotes', id, jsonb_build_object('id', id, 'technical_snapshot', technical_snapshot) FROM quotes WHERE id IN (16107,16121,16115)
UNION ALL SELECT 'technical_interventions', ingreso_id, jsonb_build_object('revision', revision) FROM technical_interventions
 WHERE ingreso_id IN (SELECT DISTINCT ingreso_id FROM technical_intervention_items WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162));

-- 1) Unificaciones: la historia de la ficha local pasa a la ficha vinculada de la misma pieza.
UPDATE technical_interventions SET revision = revision + 1
 WHERE ingreso_id IN (SELECT DISTINCT ingreso_id FROM technical_intervention_items WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162));
UPDATE quote_items SET repuesto_id = 23, repuesto_codigo = 'SP557' WHERE repuesto_id = 7889;
UPDATE technical_intervention_items SET repuesto_id = 23 WHERE repuesto_id = 7889;
UPDATE repuestos_movimientos SET repuesto_id = 23 WHERE repuesto_id = 7889;
UPDATE repuestos_proveedores SET repuesto_id = 23, updated_at = NOW() WHERE repuesto_id = 7889;
UPDATE quote_items SET repuesto_id = 45, repuesto_codigo = 'SP700' WHERE repuesto_id = 7890;
UPDATE technical_intervention_items SET repuesto_id = 45 WHERE repuesto_id = 7890;
UPDATE repuestos_movimientos SET repuesto_id = 45 WHERE repuesto_id = 7890;
UPDATE repuestos_proveedores SET repuesto_id = 45, updated_at = NOW() WHERE repuesto_id = 7890;
UPDATE quote_items SET repuesto_id = 205, repuesto_codigo = 'SP701' WHERE repuesto_id = 7903;
UPDATE technical_intervention_items SET repuesto_id = 205 WHERE repuesto_id = 7903;
UPDATE repuestos_movimientos SET repuesto_id = 205 WHERE repuesto_id = 7903;
UPDATE repuestos_proveedores SET repuesto_id = 205, updated_at = NOW() WHERE repuesto_id = 7903;
UPDATE quote_items SET repuesto_id = 214, repuesto_codigo = 'SP714' WHERE repuesto_id = 7888;
UPDATE technical_intervention_items SET repuesto_id = 214 WHERE repuesto_id = 7888;
UPDATE repuestos_movimientos SET repuesto_id = 214 WHERE repuesto_id = 7888;
UPDATE repuestos_proveedores SET repuesto_id = 214, updated_at = NOW() WHERE repuesto_id = 7888;
UPDATE quote_items SET repuesto_id = 9261, repuesto_codigo = 'CL001' WHERE repuesto_id = 7884;
UPDATE technical_intervention_items SET repuesto_id = 9261 WHERE repuesto_id = 7884;
UPDATE repuestos_movimientos SET repuesto_id = 9261 WHERE repuesto_id = 7884;
UPDATE repuestos_proveedores SET repuesto_id = 9261, updated_at = NOW() WHERE repuesto_id = 7884;
UPDATE quote_items SET repuesto_id = 9295, repuesto_codigo = 'TR001' WHERE repuesto_id = 7886;
UPDATE technical_intervention_items SET repuesto_id = 9295 WHERE repuesto_id = 7886;
UPDATE repuestos_movimientos SET repuesto_id = 9295 WHERE repuesto_id = 7886;
UPDATE repuestos_proveedores SET repuesto_id = 9295, updated_at = NOW() WHERE repuesto_id = 7886;
UPDATE quote_items SET repuesto_id = 4270, repuesto_codigo = 'SP553' WHERE repuesto_id = 7901;
UPDATE technical_intervention_items SET repuesto_id = 4270 WHERE repuesto_id = 7901;
UPDATE repuestos_movimientos SET repuesto_id = 4270 WHERE repuesto_id = 7901;
UPDATE repuestos_proveedores SET repuesto_id = 4270, updated_at = NOW() WHERE repuesto_id = 7901;
UPDATE quote_items SET repuesto_id = 4263, repuesto_codigo = 'SP503' WHERE repuesto_id = 7887;
UPDATE technical_intervention_items SET repuesto_id = 4263 WHERE repuesto_id = 7887;
UPDATE repuestos_movimientos SET repuesto_id = 4263 WHERE repuesto_id = 7887;
UPDATE repuestos_proveedores SET repuesto_id = 4263, updated_at = NOW() WHERE repuesto_id = 7887;
UPDATE quote_items SET repuesto_id = 8484, repuesto_codigo = 'VN004' WHERE repuesto_id = 7909;
UPDATE technical_intervention_items SET repuesto_id = 8484 WHERE repuesto_id = 7909;
UPDATE repuestos_movimientos SET repuesto_id = 8484 WHERE repuesto_id = 7909;
UPDATE repuestos_proveedores SET repuesto_id = 8484, updated_at = NOW() WHERE repuesto_id = 7909;
UPDATE quote_items SET repuesto_id = 4294, repuesto_codigo = 'SP707' WHERE repuesto_id = 7911;
UPDATE technical_intervention_items SET repuesto_id = 4294 WHERE repuesto_id = 7911;
UPDATE repuestos_movimientos SET repuesto_id = 4294 WHERE repuesto_id = 7911;
UPDATE repuestos_proveedores SET repuesto_id = 4294, updated_at = NOW() WHERE repuesto_id = 7911;
UPDATE quote_items SET repuesto_id = 9299, repuesto_codigo = 'VN002' WHERE repuesto_id = 8912;
UPDATE technical_intervention_items SET repuesto_id = 9299 WHERE repuesto_id = 8912;
UPDATE repuestos_movimientos SET repuesto_id = 9299 WHERE repuesto_id = 8912;
UPDATE repuestos_proveedores SET repuesto_id = 9299, updated_at = NOW() WHERE repuesto_id = 8912;
UPDATE quote_items SET repuesto_id = 9298, repuesto_codigo = 'VN001' WHERE repuesto_id = 8911;
UPDATE technical_intervention_items SET repuesto_id = 9298 WHERE repuesto_id = 8911;
UPDATE repuestos_movimientos SET repuesto_id = 9298 WHERE repuesto_id = 8911;
UPDATE repuestos_proveedores SET repuesto_id = 9298, updated_at = NOW() WHERE repuesto_id = 8911;
UPDATE quote_items SET repuesto_id = 4297, repuesto_codigo = 'SP710' WHERE repuesto_id = 7907;
UPDATE technical_intervention_items SET repuesto_id = 4297 WHERE repuesto_id = 7907;
UPDATE repuestos_movimientos SET repuesto_id = 4297 WHERE repuesto_id = 7907;
UPDATE repuestos_proveedores SET repuesto_id = 4297, updated_at = NOW() WHERE repuesto_id = 7907;
UPDATE quote_items SET repuesto_id = 9259, repuesto_codigo = 'BI001' WHERE repuesto_id = 8162;
UPDATE technical_intervention_items SET repuesto_id = 9259 WHERE repuesto_id = 8162;
UPDATE repuestos_movimientos SET repuesto_id = 9259 WHERE repuesto_id = 8162;
UPDATE repuestos_proveedores SET repuesto_id = 9259, updated_at = NOW() WHERE repuesto_id = 8162;
UPDATE quotes qq SET technical_snapshot = jsonb_set(qq.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '7886' THEN e || jsonb_build_object('repuesto_id', 9295, 'codigo', 'TR001') ELSE e END ORDER BY x.ord), '[]'::jsonb)
            FROM jsonb_array_elements(qq.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE qq.id = 16115 AND jsonb_typeof(qq.technical_snapshot->'items') = 'array';
UPDATE catalogo_repuestos d
   SET estado = NULLIF(BTRIM(CONCAT_WS(E'\n', NULLIF(BTRIM(d.estado),''),
               (SELECT string_agg(l, E'\n') FROM unnest(string_to_array(COALESCE(s.estado,''), E'\n')) l
                 WHERE BTRIM(l) <> '' AND POSITION(BTRIM(l) IN COALESCE(d.estado,'')) = 0))), ''),
       costo_moneda = CASE WHEN d.costo_usd IS NULL AND s.costo_usd IS NOT NULL THEN 'USD' ELSE d.costo_moneda END,
       costo_neto = CASE WHEN d.costo_usd IS NULL AND s.costo_usd IS NOT NULL THEN ROUND(s.costo_usd * 1520, 2) ELSE d.costo_neto END,
       costo_usd = COALESCE(d.costo_usd, s.costo_usd),
       multiplicador = COALESCE(d.multiplicador, s.multiplicador),
       activo = TRUE,
       notas = CASE WHEN COALESCE(BTRIM(d.notas),'') = '' THEN '' ELSE d.notas || ' ' END
               || 'Desde el 19/11/2026 reúne la ficha local ' || s.codigo || ' «' || s.nombre || '» (id ' || s.id || '): ' || m.nota,
       updated_at = NOW()
  FROM (VALUES (7889, 23, 'Placa de control (placa madre) del Inogen G3 HF.'),
               (7890, 45, 'Placa base del Inogen G4.'),
               (7903, 205, 'Placa de entrada de alimentación de CC del Inogen G4.'),
               (7888, 214, 'Columnas (canister) del Inogen G4.'),
               (7884, 9261, 'El cooler del KSOC-5 es el CL001 de Bejerman («Coller 12 V CC 120 x 120 x 25 mm», CL-001 del maestro para Konsung); el TR002 es otro cooler Konsung de 12 V.'),
               (7886, 9295, 'El cooler del JAY-5 es el TR001 de Bejerman («Turbina 220V 120 x 120 x 38 mm», TR-001 del maestro para LONGFIAN JAY 5).'),
               (7901, 4270, 'Ventilador de 40 mm del Inogen G3 HF.'),
               (7887, 4263, 'Panel de control (interfaz de usuario) del Inogen G3.'),
               (7909, 8484, 'Misma válvula pilot del Everflo.'),
               (7911, 4294, '«Feed waste manifold» del Inogen G4: en Bejerman, «Alimento desperdiciado mainfold g4» (SP707).'),
               (8912, 9299, 'La electroválvula del JAY-5Q es la válvula neumática VN002 de Bejerman (VN-002 del maestro).'),
               (8911, 9298, 'La electroválvula del JAY-5 / JAY-10 es la válvula neumática VN001 de Bejerman (VN-001 del maestro); la VN003 es la del JAY-10 con otro código: se unifica en el inventario.'),
               (7907, 4297, 'Probablemente el «Producto principal G4» (SP710): Inogen llama «product manifold» a esa pieza.'),
               (8162, 9259, 'Misma bisagra de portillo de la incubadora Medix PC-307 (R12116 es el número de parte de Medix).')) AS m(src, dst, nota)
  JOIN catalogo_repuestos s ON s.id = m.src
 WHERE d.id = m.dst;
UPDATE catalogo_repuestos s
   SET activo = FALSE, stock_on_hand = 0,
       notas = CASE WHEN COALESCE(BTRIM(s.notas),'') = '' THEN '' ELSE s.notas || ' ' END
               || 'Dada de baja el 19/11/2026: es la misma pieza que el artículo ' || m.dst_cod || ' de Bejerman (ficha ' || m.dst || '), adonde pasó toda su historia. '
               || CASE WHEN COALESCE(s.stock_on_hand,0) <> 0 THEN 'Su saldo local era ' || TRIM(TO_CHAR(s.stock_on_hand, 'FM999990.##')) || '. ' ELSE '' END || m.nota,
       updated_at = NOW()
  FROM (VALUES (7889, 23, 'SP557', 'Placa de control (placa madre) del Inogen G3 HF.'),
               (7890, 45, 'SP700', 'Placa base del Inogen G4.'),
               (7903, 205, 'SP701', 'Placa de entrada de alimentación de CC del Inogen G4.'),
               (7888, 214, 'SP714', 'Columnas (canister) del Inogen G4.'),
               (7884, 9261, 'CL001', 'El cooler del KSOC-5 es el CL001 de Bejerman («Coller 12 V CC 120 x 120 x 25 mm», CL-001 del maestro para Konsung); el TR002 es otro cooler Konsung de 12 V.'),
               (7886, 9295, 'TR001', 'El cooler del JAY-5 es el TR001 de Bejerman («Turbina 220V 120 x 120 x 38 mm», TR-001 del maestro para LONGFIAN JAY 5).'),
               (7901, 4270, 'SP553', 'Ventilador de 40 mm del Inogen G3 HF.'),
               (7887, 4263, 'SP503', 'Panel de control (interfaz de usuario) del Inogen G3.'),
               (7909, 8484, 'VN004', 'Misma válvula pilot del Everflo.'),
               (7911, 4294, 'SP707', '«Feed waste manifold» del Inogen G4: en Bejerman, «Alimento desperdiciado mainfold g4» (SP707).'),
               (8912, 9299, 'VN002', 'La electroválvula del JAY-5Q es la válvula neumática VN002 de Bejerman (VN-002 del maestro).'),
               (8911, 9298, 'VN001', 'La electroválvula del JAY-5 / JAY-10 es la válvula neumática VN001 de Bejerman (VN-001 del maestro); la VN003 es la del JAY-10 con otro código: se unifica en el inventario.'),
               (7907, 4297, 'SP710', 'Probablemente el «Producto principal G4» (SP710): Inogen llama «product manifold» a esa pieza.'),
               (8162, 9259, 'BI001', 'Misma bisagra de portillo de la incubadora Medix PC-307 (R12116 es el número de parte de Medix).')) AS m(src, dst, dst_cod, nota)
 WHERE s.id = m.src;

-- 2) Fichas que pasan al código de un artículo de Bejerman sin ficha en NEXORA.
UPDATE catalogo_repuestos SET codigo = 'FA001', nombre = 'Fuente de alimentación M1 MINI 19V 1.26A Original', bejerman_codigo = 'FA001', bejerman_descripcion = 'Fuente de alimentación M1 MINI 19V 1.26A Original',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = FALSE, bejerman_factor_conversion = 1, subrubro_codigo = '1103',
       nro_parte = CASE WHEN COALESCE(BTRIM(nro_parte),'') = '' THEN '1207002' ELSE nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1207002 a FA001 el 19/11/2026 y vinculada al artículo FA001 de Bejerman, que es esta pieza y no tenía ficha. Antes se llamaba «FUENTE 19V CPAP MINI M1».',
       updated_at = NOW()
 WHERE id = 9237 AND codigo = '1207002';
UPDATE catalogo_repuestos SET codigo = '1505002', nombre = 'BUZZER CARD PB500 SERIES X1', bejerman_codigo = '1505002', bejerman_descripcion = 'BUZZER CARD PB500 SERIES X1',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = TRUE, bejerman_factor_conversion = 1, subrubro_codigo = '1505',
       nro_parte = CASE WHEN COALESCE(BTRIM(nro_parte),'') = '' THEN '1502018' ELSE nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1502018 a 1505002 el 19/11/2026 y vinculada al artículo 1505002 de Bejerman, que es esta pieza y no tenía ficha. Antes se llamaba «FRU BUZZER CARD PB500».',
       updated_at = NOW()
 WHERE id = 7868 AND codigo = '1502018';
UPDATE catalogo_repuestos SET codigo = '1213100', nombre = 'Trampa de Agua MAGNAMED', bejerman_codigo = '1213100', bejerman_descripcion = 'Trampa de Agua MAGNAMED',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = TRUE, bejerman_factor_conversion = 1, subrubro_codigo = '1213',
       nro_parte = CASE WHEN COALESCE(BTRIM(nro_parte),'') = '' THEN '1516015' ELSE nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1516015 a 1213100 el 19/11/2026 y vinculada al artículo 1213100 de Bejerman, que es esta pieza y no tenía ficha. Antes se llamaba «TRAMPA DE AGUA MAGNAMED».',
       updated_at = NOW()
 WHERE id = 7896 AND codigo = '1516015';
UPDATE catalogo_repuestos SET codigo = 'ME064', nombre = 'Convertidor 12V a 19V 1.3A Auto CPAP MINI', bejerman_codigo = 'ME064', bejerman_descripcion = 'Convertidor 12V a 19V 1.3A Auto CPAP MINI',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = FALSE, bejerman_factor_conversion = 1, subrubro_codigo = '1403',
       nro_parte = CASE WHEN COALESCE(BTRIM(nro_parte),'') = '' THEN '1520002' ELSE nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de 1520002 a ME064 el 19/11/2026 y vinculada al artículo ME064 de Bejerman, que es esta pieza y no tenía ficha. Antes se llamaba «CONVERTIDOR 12V-19V (1,3A 25W)».',
       updated_at = NOW()
 WHERE id = 7913 AND codigo = '1520002';
UPDATE catalogo_repuestos SET codigo = 'FI001', nombre = 'Filtro de aire Incubadora Medix PC-305 Pack X4', bejerman_codigo = 'FI001', bejerman_descripcion = 'Filtro de aire Incubadora Medix PC-305 Pack X4',
       bejerman_controla_stock = TRUE, bejerman_controla_partida = FALSE, bejerman_factor_conversion = 1, subrubro_codigo = '1103',
       nro_parte = CASE WHEN COALESCE(BTRIM(nro_parte),'') = '' THEN 'DIR-02C' ELSE nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(notas),'') = '' THEN '' ELSE notas || ' ' END || 'Código cambiado de DIR-02C a FI001 el 19/11/2026 y vinculada al artículo FI001 de Bejerman, que es esta pieza y no tenía ficha. Antes se llamaba «Filtro de aire (Pack x 4)PC-305».',
       updated_at = NOW()
 WHERE id = 8159 AND codigo = 'DIR-02C';

-- 3) Códigos con el criterio de Bejerman; el código anterior queda en «N° de parte».
UPDATE catalogo_repuestos c
   SET codigo = v.nuevo, subrubro_codigo = v.sub, nombre = v.nombre_nuevo,
       nro_parte = CASE WHEN COALESCE(BTRIM(c.nro_parte),'') = '' THEN v.viejo ELSE c.nro_parte END,
       notas = CASE WHEN COALESCE(BTRIM(c.notas),'') = '' THEN '' ELSE c.notas || ' ' END
               || 'Código cambiado de ' || v.viejo || ' a ' || v.nuevo || ' el 19/11/2026, con el criterio de Bejerman (subrubro ' || v.sub || ')'
               || CASE WHEN v.viejo ~ '^[A-Z]{2}-[0-9]{3}$' THEN '; ' || v.viejo || ' es su código en el maestro de códigos del 27/01/2026' ELSE '' END
               || '. Se da de alta en Bejerman con este código.',
       updated_at = NOW()
  FROM (VALUES (9152, '1601003', '1517027', '1517', 'Cobertor lumínico MEDILED'),
               (3897, 'CE-016', '1403016', '1403', 'CIRCUITO INTEGRADO LM3914N'),
               (3898, 'CE-017', '1403017', '1403', 'TIRA DE 10 LED AMARILLO'),
               (8165, 'DIR-10', '1212032', '1212', 'Sensor temperatura de piel reusable Medix PC-307'),
               (8160, 'DIR-17', '1517021', '1517', 'Pasacánulas cristal x 2 Medix PC-305'),
               (3929, 'ET-006', '1407025', '1407', 'ETIQUETA BASE MARBEL 400'),
               (3986, 'ME-019', '1409063', '1409', 'CONECTOR TIPO JAPONES 2 VIAS HEMBRA A CABLE A-600'),
               (3994, 'ME-027', '1409064', '1409', 'LLAVE REDONDA C/LUZ UNIPOLAR BASE MARBEL 320/400'),
               (3995, 'ME-028', '1409065', '1409', 'TOMA DE ALIMENTACION DOBLE BASE MARBEL 320/400'),
               (3996, 'ME-029', '1409066', '1409', 'PRENSACABLE 1/2" COLOR GRIS BASE MARBEL 320/400'),
               (4038, 'ME-071', '1409067', '1409', 'ZOCALO PARA CIRCUITO INTEGRADO 9 + 9 PATAS C-600'),
               (4039, 'ME-072', '1409068', '1409', 'ZOCALO PARA CIRCUITO INTEGRADO 10+10 PATAS C-600'),
               (194, 'ME-081', '1409069', '1409', 'BATERIA 6V 2,9 A/H'),
               (4077, 'MP-010', '1411037', '1411', 'CARCAZA SUPERIOR ASPIRADOR A-600'),
               (4078, 'MP-011', '1411038', '1411', 'TAPA INFERIOR ASPIRADOR A-600'),
               (9371, 'MP-013', '1411039', '1411', 'CARCAZA SUPERIOR BASE MARBEL 320'),
               (2199, 'MP-014', '1411040', '1411', 'CARCAZA INFERIOR BASE MARBEL 320'),
               (9372, 'MP-015', '1411041', '1411', 'CARCAZA SUPERIOR BASE MARBEL GRANDE'),
               (9373, 'MP-016', '1411042', '1411', 'CARCAZA INFERIOR BASE MARBEL GRANDE'),
               (4096, 'MP-029', '1411043', '1411', 'PRECINTO PLASTICOS 250 MM'),
               (4100, 'MP-033', '1411044', '1411', 'MALLA PLASTICA MOSQUITERO A-550'),
               (4102, 'MP-035', '1411045', '1411', 'CARCAZA FRENTE ASPIRADOR A-220'),
               (4103, 'MP-036', '1411046', '1411', 'CARCAZA POSTERIOR ASPIRADOR A-220'),
               (9374, 'MP-042', '1411047', '1411', 'CARCAZA SUPERIOR C-600'),
               (4110, 'MP-043', '1411048', '1411', 'CARCAZA INFERIOR C-600'),
               (4111, 'MP-044', '1411049', '1411', 'CARCAZA LATERAL C-600'),
               (4115, 'MP-048', '1411050', '1411', 'CODO DOBLE ESPIGA'),
               (4118, 'MV-001', '1413055', '1413', 'TIRA DE VELCRO BASE MARBEL 320/400'),
               (21, 'PF-001', '1517028', '1517', 'PORTA FILTRO CPAP/BPAP GII BMC'),
               (4125, 'PM-002', '1419002', '1419', 'SOPORTE RESPIRADOR PLEGADO S/GRAMPA C-500'),
               (9378, 'PM-003', '1419003', '1419', 'GRAMPA SOPORTE PARA RESPIRADOR C-500'),
               (4143, 'PS-020', '1413034', '1413', 'SOPORTE INTERIOR MANIJA A-600'),
               (9375, 'PS-021', '1413035', '1413', 'SOPORTE BASE A-600'),
               (4145, 'PS-022', '1413036', '1413', 'GRAMPA FIJACION INOX. 130MM BASE MARBEL 320'),
               (4146, 'PS-023', '1413037', '1413', 'PICO SALIDA VACIO A-600'),
               (4147, 'PS-024', '1413038', '1413', 'O´RING A-600 (PS-024)'),
               (4149, 'PS-026', '1413039', '1413', 'PATA DE GOMA A-600'),
               (4150, 'PS-027', '1413040', '1413', 'BUJE ADAPTADOR SILENCIADOR A-600'),
               (4152, 'PS-029', '1413041', '1413', 'VALVULA ARANDELA A-600'),
               (4153, 'PS-030', '1413042', '1413', 'PORTA VALVULAS A-600'),
               (4154, 'PS-031', '1413043', '1413', 'O´RING A-600 (PS-031)'),
               (4155, 'PS-032', '1413044', '1413', 'ARO FIJADOR DE CANISTER A-600'),
               (4156, 'PS-033', '1413045', '1413', 'CONO SOPORTE DE ARO CANISTER A-600'),
               (4157, 'PS-034', '1413046', '1413', 'CONECTOR BCE. VACUOMETRO 3/8" NF A-600'),
               (4158, 'PS-035', '1413047', '1413', 'SILENCIADOR ROSCA 1/8 A-600'),
               (4159, 'PS-036', '1413048', '1413', 'O´RING A-600 (PS-036)'),
               (4160, 'PS-037', '1413049', '1413', 'GOMA ESPONJA 8 X 20 MM X 70MM A-600'),
               (4161, 'PS-038', '1413050', '1413', 'TAPA POSTERIOR PINTADO NEGRO A-550'),
               (4163, 'PS-040', '1413051', '1413', 'GOMA ESPONJA 10 X 20 MM A-600'),
               (4171, 'PS-048', '1413052', '1413', 'SOPORTE FRASCO COLECTOR DIAMETRO 5 MM A-550'),
               (9376, 'PS-050', '1413053', '1413', 'SOPORTE SUPERIOR COMPRESOR A-220'),
               (9377, 'PS-051', '1413054', '1413', 'SOPORTE INFERIOR COMPRESOR A-220'),
               (8164, 'R11391', '1501007', '1501', 'Turbina (eje 5 mm) Medix PC-307'),
               (8161, 'R12146', '1517022', '1517', 'Traba portillo Medix PC-307'),
               (8158, 'R20103', '1517023', '1517', 'Manga portillo iris Medix PC-305'),
               (8167, 'R23465', '1517024', '1517', 'Burlete portillo puerta lateral Medix PC-307'),
               (8163, 'R25266', '1517025', '1517', 'Pasacánulas angular Medix PC-307'),
               (8166, 'R31852/1', '1517026', '1517', 'Perilla mov. módulo de comandos Medix PC-307'),
               (4189, 'RE-003', '1414002', '1414', 'RESORTE DIAMETRO 5 MM A-600'),
               (4232, 'SC-001', '1416001', '1416', 'SUBCONJUNTO CALEFACTOR C-500'),
               (4233, 'SC-002', '1416002', '1416', 'SUBCONJ. CARCAZA SUPERIOR COMPLETA C-500'),
               (4234, 'SC-003', '1416003', '1416', 'SUBCONJ. MECANIZADO CARCAZA INFERIOR C-500'),
               (4235, 'SC-004', '1416004', '1416', 'SUBCONJ. CARCAZA LATERAL C-500'),
               (4236, 'SC-005', '1416005', '1416', 'SUBCONJ. PORTA TERMISTOR C-500'),
               (4237, 'SC-006', '1416006', '1416', 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR C-500'),
               (4238, 'SC-007', '1416007', '1416', 'SUBCONJUNTO PLAQUETA ARMADA C-500'),
               (2191, 'SC-008', '1416008', '1416', 'PLACA DE CONTROL MARBEL'),
               (4240, 'SC-009', '1416009', '1416', 'SUBCONJUNTO CALEFACTOR C-600'),
               (4241, 'SC-010', '1416010', '1416', 'SOPORTE MASTIL MODELO SM C-500/C-600'),
               (4242, 'SC-011', '1416011', '1416', 'SUBCONJ. CARCAZA SUPERIOR COMPLETA C-600'),
               (4243, 'SC-012', '1416012', '1416', 'SUBCONJ. MECANIZADO CARCAZA INFERIOR C-600'),
               (4244, 'SC-013', '1416013', '1416', 'SUBCONJ.CARCAZA TRASERA C-600'),
               (4245, 'SC-014', '1416014', '1416', 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR C-600'),
               (4246, 'SC-015', '1416015', '1416', 'SUBCONJUNTO PLAQUETA ARMADA C-600'),
               (4247, 'SC-020', '1416016', '1416', 'SOPORTE TIPO RESPIRADOR MODELO SR C-500/C-600'),
               (2184, 'SC-102', '1416019', '1416', 'CABLE ACCESORIO DE 12V ENCENDEDOR DE AUTOMOTOR'),
               (4251, 'SC-103', '1416020', '1416', 'ADAPTADOR FICHA ENCENDEDOR A BATERIA A-600'),
               (9379, 'SC-104', '1416021', '1416', 'PLACA LLAVE DE ENCENDIDO A-550'),
               (4253, 'SC-105', '1416022', '1416', 'CONJUNTO NEUMATICO MOVI VAC A-550'),
               (2201, 'SC-106', '1416023', '1416', 'GABINETE COMPLETO'),
               (4255, 'SC-107', '1416024', '1416', 'TAPA POSTERIOR MOVI VAC A-550'),
               (4260, 'SC-112', '1416029', '1416', 'GABINETE MOVI VAC A-220'),
               (4261, 'SC-113', '1416030', '1416', 'TAPA POSTERIOR MOVI VAC A-220'),
               (8168, 'TR-69', '1208068', '1208', 'Filtro de aire (pack x 4) Medix PC-307')) AS v(id, viejo, nuevo, sub, nombre_nuevo)
 WHERE c.id = v.id AND c.codigo = v.viejo;
UPDATE quote_items SET repuesto_codigo = '1409069' WHERE id = 4822;
UPDATE quote_items SET repuesto_codigo = '1409069' WHERE id = 4913;
UPDATE quote_items SET repuesto_codigo = '1416022' WHERE id = 4825;
UPDATE quotes qq SET technical_snapshot = jsonb_set(qq.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '194' THEN e || jsonb_build_object('codigo', '1409069') WHEN e->>'repuesto_id' = '4253' THEN e || jsonb_build_object('codigo', '1416022') ELSE e END ORDER BY x.ord), '[]'::jsonb)
            FROM jsonb_array_elements(qq.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE qq.id = 16107 AND jsonb_typeof(qq.technical_snapshot->'items') = 'array';
UPDATE quotes qq SET technical_snapshot = jsonb_set(qq.technical_snapshot, '{items}',
         (SELECT COALESCE(jsonb_agg(CASE WHEN e->>'repuesto_id' = '194' THEN e || jsonb_build_object('codigo', '1409069') ELSE e END ORDER BY x.ord), '[]'::jsonb)
            FROM jsonb_array_elements(qq.technical_snapshot->'items') WITH ORDINALITY x(e, ord)))
 WHERE qq.id = 16121 AND jsonb_typeof(qq.technical_snapshot->'items') = 'array';

-- 4) Las que conservan su código: subrubro y nombre igual a la descripción de Bejerman.
UPDATE catalogo_repuestos c
   SET subrubro_codigo = v.sub, nombre = v.nombre_nuevo, updated_at = NOW()
  FROM (VALUES (9339, '1208', 'Filtro bacteriano conc. AirSep NewLife'),
               (9340, '1208', 'Filtro de aire conc. Caire Companion'),
               (82, '1208', 'FILTRO PART. MEDIAS RESPIRONICS MILLENNIUM (EXT.)'),
               (83, '1208', 'FILTRO CPAP SERIE M (KIT 2 FILTROS)'),
               (7892, '1212', 'SENSOR O2% ALTO FLUJO'),
               (7872, '1212', 'SENSOR DISTAL MAGNAMED'),
               (3579, '1212', 'Sensor de sat. c/broche NELLCOR pediátrico 315P'),
               (7899, '1218', 'PROLONGADOR SENSOR FLUJO/PRESIÓN MAGNAMED'),
               (3874, '1402', 'ARANDELA PLANA 3 x 10mm'),
               (8550, '1403', 'Transistor BC 549 A-550'),
               (3896, '1403', 'REGULADOR 7805'),
               (7898, '1501', 'TURBINA NP1-TKD PARA G1'),
               (9142, '1502', 'PLACA PRINCIPAL AIRSEP'),
               (9145, '1502', 'PLACA PRINCIPAL Auto CPAP G1'),
               (7876, '1502', 'PLACA FRONTAL OXÍMETRO COVIDIEN'),
               (9236, '1502', 'PLACA DE CONTROL CPAP MINI M1'),
               (9240, '1502', 'PLACA PRINCIPAL MOVI VAC A-550'),
               (7881, '1502', 'KEYPAD PB560'),
               (9331, '1502', 'Módulo de ECG p/monitor MEDITECH G3G'),
               (7861, '1502', 'PLACA CONTROL LONGFIAN JAY-5/JAY-5Q'),
               (9133, '1502', 'Placa OXYMAG PCB sin display (SN 5400 a 18249)'),
               (7863, '1502', 'PLACA PRINCIPAL BMC BPAP G2 T-25T'),
               (33, '1502', 'PLACA DE CONTROL B-25S G2S'),
               (7, '1502', 'PLACA PRINCIPAL BPAP 25A & 25T'),
               (8, '1502', 'PLACA PRINCIPAL BPAP 30T'),
               (2198, '1502', 'PLACA DE CONTROL'),
               (9157, '1503', 'Kit zeolitas KONSUNG KSOC-5'),
               (7859, '1504', 'Canister zeolita EVERFLO + válvula'),
               (7874, '1505', 'Ventilador FRU BLOWER PB500 SERIES'),
               (9148, '1506', 'Teclado MEDILED (s/n < 4000)'),
               (9336, '1506', 'Teclado módulo de control incubadora Medix PC-305'),
               (9338, '1507', 'Conector plástico interno conc. KONSUNG KSOC-5'),
               (9150, '1507', 'Traba cable «safe lock» MEDILED'),
               (9242, '1507', 'JACK MOVI VAC A-550'),
               (9137, '1508', 'DISPLAY BACKLIGHT CABLE MAGNAMED OXYMAG'),
               (9151, '1508', 'Cable alimentación 220 VCA std. ARG'),
               (9335, '1508', 'Cableado módulo de control incubadora Medix PC-305'),
               (9238, '1509', 'FMAX BATTERY SET - Batería Fleximag MAX'),
               (7885, '1509', 'BATERÍA GEL 6V 7Ah'),
               (8917, '1510', 'SILENCIADOR LONGFIAN JAY-5/JAY-10'),
               (8918, '1510', 'SILENCIADOR LONGFIAN JAY-5Q'),
               (9158, '1510', 'Kit compresor + rulemanes YUWELL mini'),
               (8919, '1510', 'SILENCIADOR KONSUNG KSOC-5'),
               (9135, '1511', 'KIT ROTARY KNOB MAGNAMED OXYMAG'),
               (9153, '1511', 'Contador MEDILED'),
               (9149, '1512', 'Panel acrílico c/filtro MEDILED (s/n < 4000)'),
               (9154, '1512', 'Carcazas módulo comando Medix NATAL CARE'),
               (9155, '1512', 'Traba puerta incubadora Medix NATAL CARE'),
               (9341, '1514', 'Flapper de compresor conc. LONGFIAN JAY-5'),
               (9140, '1514', 'COMPRESOR AirSep New Life'),
               (156, '1514', 'KIT S/CAMISAS COMPRESOR THOMAS 2650 (GRANDES)'),
               (157, '1514', 'CAMISAS COMPRESOR THOMAS 2619/2669 X 2'),
               (158, '1514', 'CAMISAS COMPRESOR THOMAS 2650 X 2'),
               (9138, '1515', 'Celda medición FiO2 interna MAGNAMED OXYMAG'),
               (7864, '1516', 'BRAZO ARTICULADO MAGNAMED'),
               (7867, '1516', 'CIRCUITO PACIENTE MAGNAMED 22mm 0,8m'),
               (7870, '1516', 'CIRCUITO PACIENTE MAGNAMED 22mm 0,6m'),
               (7880, '1516', 'DIAFRAGMA MAGNAMED'),
               (7894, '1516', 'FILTRO EXTERNO MAGNAMED'),
               (7897, '1516', 'MANGUERA DE O2 MAGNAMED'),
               (9132, '1516', 'TS PNEUMATIC BLOCK MAGNAMED OXYMAG'),
               (9147, '1517', 'Soporte metálico p/reparar base rodante LONGFIAN'),
               (9241, '1517', 'PULSADOR BISAL MOVI VAC A-550'),
               (9243, '1517', 'SOPORTE JACK MOVI VAC A-550'),
               (9327, '1517', 'Rueda base de concentrador LONGFIAN JAY-5/JAY-5Q'),
               (9328, '1517', 'Banda elástica para concentrador Longfian JAY-5Q'),
               (9332, '1517', 'Porta filtro externo Longfian JAY-5/JAY-5Q'),
               (9333, '1517', 'Porta filtro interno LONGFIAN JAY-5/JAY-5Q/JAY-10'),
               (9334, '1517', 'Mangueras internas p/bomba de aspiración EI K-135'),
               (9337, '1517', 'Conjunto de desagote incubadora Medix PC-305'),
               (9342, '1517', 'Sensor de flujo para BPAP BMC G1'),
               (9344, '1517', 'Soporte cable de alimentación conc. AirSep NewLife'),
               (122, '1517', 'BASE CONCENTRADOR LONGFIAN JAY-5Q'),
               (2200, '1517', 'GUIA CALIBRACION'),
               (190, '1517', 'MANIJA VOLCABLE P/VÁLVULA SUPERIOR C/ESPINA'),
               (149, '1517', 'TRABA SOPORTE DE MASTIL'),
               (2202, '1517', 'SOPORTE MARBEL PARA MASTIL'),
               (9131, '1519', 'Solenoide AirSep NewLife'),
               (9134, '1519', 'KIT 30 LPM PROPORTIONAL VALVE MAGNAMED'),
               (9136, '1519', 'KIT 200 LPM PROPORTIONAL VALVE MAGNAMED'),
               (9343, '1519', 'Silenciador de válvulas conc. AirSep NewLife'),
               (7877, '1519', 'VÁLVULA INTEGRADA MAGNAMED'),
               (7912, '1520', 'Transformador LONGFIAN 220V - 15V 0,2A'),
               (7908, '1521', 'CAPACITOR 8 uF LONGFIAN JAY-5'),
               (7910, '1521', 'CAPACITOR 10 uF EVERFLO / AirSep'),
               (7902, '1522', 'FLOWMETER LONGFIAN JAY-5'),
               (7891, '1522', 'FLOWMETER LONGFIAN JAY-10'),
               (7904, '1522', 'FLOWMETER LONGFIAN JAY-5Q'),
               (7906, '1522', 'CAUDALÍMETRO ALTO FLUJO'),
               (7875, '1522', 'KIT MEDIDOR DE FiO2'),
               (9329, '1522', 'Perilla de flowmeter LONGFIAN JAY-5 (impresa 3D)'),
               (9330, '1523', 'Bomba NIBP para monitor EDAN M3')) AS v(id, sub, nombre_nuevo)
 WHERE c.id = v.id AND (c.subrubro_codigo IS DISTINCT FROM v.sub OR c.nombre <> v.nombre_nuevo);

-- 5) Registro de cambios.
INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (7889, '1502015', 'baja', 'PLACA CONTROL INOGEN G3 (REPUESTO DE COMPONENTES)', NULL, 'Misma pieza que SP557 (ficha 23); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (23, 'SP557', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1502015 (id 7889). Artículos en Bejerman 19/11/2026'),
  (7890, '1502016', 'baja', 'PLACA INOGEN G4', NULL, 'Misma pieza que SP700 (ficha 45); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (45, 'SP700', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1502016 (id 7890). Artículos en Bejerman 19/11/2026'),
  (7903, '1502017', 'baja', 'DC POWER BOARD INOGEN G4', NULL, 'Misma pieza que SP701 (ficha 205); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (205, 'SP701', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1502017 (id 7903). Artículos en Bejerman 19/11/2026'),
  (7888, '1503002', 'baja', 'CANISTER INOGEN G4', NULL, 'Misma pieza que SP714 (ficha 214); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (214, 'SP714', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1503002 (id 7888). Artículos en Bejerman 19/11/2026'),
  (7884, '1505003', 'baja', 'COOLER  KONSUNG', NULL, 'Misma pieza que CL001 (ficha 9261); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (9261, 'CL001', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1505003 (id 7884). Artículos en Bejerman 19/11/2026'),
  (7886, '1505004', 'baja', 'COOLER LONGFIAN JAY', NULL, 'Misma pieza que TR001 (ficha 9295); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (9295, 'TR001', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1505004 (id 7886). Artículos en Bejerman 19/11/2026'),
  (7901, '1505005', 'baja', 'INOGEN G3 FAN 40X20 (COOLER)', NULL, 'Misma pieza que SP553 (ficha 4270); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (4270, 'SP553', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1505005 (id 7901). Artículos en Bejerman 19/11/2026'),
  (7887, '1511002', 'baja', 'PANEL INTERFAZ DE USUARIO COMPATIBLE C/CONC G3', NULL, 'Misma pieza que SP503 (ficha 4263); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (4263, 'SP503', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1511002 (id 7887). Artículos en Bejerman 19/11/2026'),
  (7909, '1519004', 'baja', 'VÁLVULA PILOT EVERFLO', NULL, 'Misma pieza que VN004 (ficha 8484); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (8484, 'VN004', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1519004 (id 7909). Artículos en Bejerman 19/11/2026'),
  (7911, '1519005', 'baja', 'FEED WASTE MANIFOLD Service Part G4', NULL, 'Misma pieza que SP707 (ficha 4294); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (4294, 'SP707', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1519005 (id 7911). Artículos en Bejerman 19/11/2026'),
  (8912, '1519006', 'baja', 'ELECTROVÁLVULA LONGFIAN JAY-5Q', NULL, 'Misma pieza que VN002 (ficha 9299); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (9299, 'VN002', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1519006 (id 8912). Artículos en Bejerman 19/11/2026'),
  (8911, '1519011', 'baja', 'ELECTROVÁLVULA LONGFIAN JAY-5/JAY-10', NULL, 'Misma pieza que VN001 (ficha 9298); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (9298, 'VN001', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1519011 (id 8911). Artículos en Bejerman 19/11/2026'),
  (7907, '1519013', 'baja', 'PRODUCT MANIFOLD KIT Service Part G4', NULL, 'Misma pieza que SP710 (ficha 4297); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (4297, 'SP710', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha 1519013 (id 7907). Artículos en Bejerman 19/11/2026'),
  (8162, 'R12116', 'baja', 'Bisagra portillo PC-307', NULL, 'Misma pieza que BI001 (ficha 9259); su historia pasó allí. Artículos en Bejerman 19/11/2026'),
  (9259, 'BI001', 'reasignacion', NULL, NULL, 'Recibe la historia de la ficha R12116 (id 8162). Artículos en Bejerman 19/11/2026'),
  (9237, 'FA001', 'recodificacion', 'FUENTE 19V CPAP MINI M1', 'Fuente de alimentación M1 MINI 19V 1.26A Original', 'Código actualizado de 1207002 a FA001 y vinculada al artículo existente de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7868, '1505002', 'recodificacion', 'FRU BUZZER CARD PB500', 'BUZZER CARD PB500 SERIES X1', 'Código actualizado de 1502018 a 1505002 y vinculada al artículo existente de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7896, '1213100', 'recodificacion', 'TRAMPA DE AGUA MAGNAMED', 'Trampa de Agua MAGNAMED', 'Código actualizado de 1516015 a 1213100 y vinculada al artículo existente de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7913, 'ME064', 'recodificacion', 'CONVERTIDOR 12V-19V (1,3A 25W)', 'Convertidor 12V a 19V 1.3A Auto CPAP MINI', 'Código actualizado de 1520002 a ME064 y vinculada al artículo existente de Bejerman. Artículos en Bejerman 19/11/2026'),
  (8159, 'FI001', 'recodificacion', 'Filtro de aire (Pack x 4)PC-305', 'Filtro de aire Incubadora Medix PC-305 Pack X4', 'Código actualizado de DIR-02C a FI001 y vinculada al artículo existente de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9152, '1517027', 'recodificacion', 'Cobertor luminico mediled', 'Cobertor lumínico MEDILED', 'Código actualizado de 1601003 a 1517027 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9152, '1517027', 'alta_provisoria', NULL, 'Cobertor lumínico MEDILED', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (3897, '1403016', 'recodificacion', 'CIRCUITO INTEGRADO LM3914N', 'CIRCUITO INTEGRADO LM3914N', 'Código actualizado de CE-016 a 1403016 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (3897, '1403016', 'alta_provisoria', NULL, 'CIRCUITO INTEGRADO LM3914N', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (3898, '1403017', 'recodificacion', 'TIRA DE 10 LED AMARILLO', 'TIRA DE 10 LED AMARILLO', 'Código actualizado de CE-017 a 1403017 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (3898, '1403017', 'alta_provisoria', NULL, 'TIRA DE 10 LED AMARILLO', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8165, '1212032', 'recodificacion', 'Sensor temperatura de piel reusable PC-307', 'Sensor temperatura de piel reusable Medix PC-307', 'Código actualizado de DIR-10 a 1212032 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8165, '1212032', 'alta_provisoria', NULL, 'Sensor temperatura de piel reusable Medix PC-307', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8160, '1517021', 'recodificacion', 'Pasacánulas cristal x 2 PC-305', 'Pasacánulas cristal x 2 Medix PC-305', 'Código actualizado de DIR-17 a 1517021 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8160, '1517021', 'alta_provisoria', NULL, 'Pasacánulas cristal x 2 Medix PC-305', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (3929, '1407025', 'recodificacion', 'ETIQUETA BASE MARBEL 400', 'ETIQUETA BASE MARBEL 400', 'Código actualizado de ET-006 a 1407025 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (3929, '1407025', 'alta_provisoria', NULL, 'ETIQUETA BASE MARBEL 400', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (3986, '1409063', 'recodificacion', 'CONECTOR TIPO JAPONES 2 VIAS HEMBRA A CABLE', 'CONECTOR TIPO JAPONES 2 VIAS HEMBRA A CABLE A-600', 'Código actualizado de ME-019 a 1409063 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (3986, '1409063', 'alta_provisoria', NULL, 'CONECTOR TIPO JAPONES 2 VIAS HEMBRA A CABLE A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (3994, '1409064', 'recodificacion', 'LLAVE REDONDA C/LUZ UNIPOLAR', 'LLAVE REDONDA C/LUZ UNIPOLAR BASE MARBEL 320/400', 'Código actualizado de ME-027 a 1409064 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (3994, '1409064', 'alta_provisoria', NULL, 'LLAVE REDONDA C/LUZ UNIPOLAR BASE MARBEL 320/400', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (3995, '1409065', 'recodificacion', 'TOMA DE ALIMENTACION DOBLE', 'TOMA DE ALIMENTACION DOBLE BASE MARBEL 320/400', 'Código actualizado de ME-028 a 1409065 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (3995, '1409065', 'alta_provisoria', NULL, 'TOMA DE ALIMENTACION DOBLE BASE MARBEL 320/400', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (3996, '1409066', 'recodificacion', 'PRENSACABLE 1/2" COLOR GRIS', 'PRENSACABLE 1/2" COLOR GRIS BASE MARBEL 320/400', 'Código actualizado de ME-029 a 1409066 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (3996, '1409066', 'alta_provisoria', NULL, 'PRENSACABLE 1/2" COLOR GRIS BASE MARBEL 320/400', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4038, '1409067', 'recodificacion', 'ZOCALO PARA CIRCUITO INTEGRADO 9 + 9 PATAS', 'ZOCALO PARA CIRCUITO INTEGRADO 9 + 9 PATAS C-600', 'Código actualizado de ME-071 a 1409067 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4038, '1409067', 'alta_provisoria', NULL, 'ZOCALO PARA CIRCUITO INTEGRADO 9 + 9 PATAS C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4039, '1409068', 'recodificacion', 'ZOCALO PARA CIRCUITO INTEGRADO 10+10 PATAS', 'ZOCALO PARA CIRCUITO INTEGRADO 10+10 PATAS C-600', 'Código actualizado de ME-072 a 1409068 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4039, '1409068', 'alta_provisoria', NULL, 'ZOCALO PARA CIRCUITO INTEGRADO 10+10 PATAS C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (194, '1409069', 'recodificacion', 'BATERIA 6V 2,9 A/H', 'BATERIA 6V 2,9 A/H', 'Código actualizado de ME-081 a 1409069 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (194, '1409069', 'alta_provisoria', NULL, 'BATERIA 6V 2,9 A/H', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4077, '1411037', 'recodificacion', 'CARCAZA SUPERIOR ASPIRADOR', 'CARCAZA SUPERIOR ASPIRADOR A-600', 'Código actualizado de MP-010 a 1411037 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4077, '1411037', 'alta_provisoria', NULL, 'CARCAZA SUPERIOR ASPIRADOR A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4078, '1411038', 'recodificacion', 'TAPA INFERIOR ASPIRADOR', 'TAPA INFERIOR ASPIRADOR A-600', 'Código actualizado de MP-011 a 1411038 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4078, '1411038', 'alta_provisoria', NULL, 'TAPA INFERIOR ASPIRADOR A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9371, '1411039', 'recodificacion', 'CARCAZA SUPERIOR BASE MARBEL 320', 'CARCAZA SUPERIOR BASE MARBEL 320', 'Código actualizado de MP-013 a 1411039 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9371, '1411039', 'alta_provisoria', NULL, 'CARCAZA SUPERIOR BASE MARBEL 320', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (2199, '1411040', 'recodificacion', 'CARCAZA INFERIOR BASE MARBEL 320', 'CARCAZA INFERIOR BASE MARBEL 320', 'Código actualizado de MP-014 a 1411040 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (2199, '1411040', 'alta_provisoria', NULL, 'CARCAZA INFERIOR BASE MARBEL 320', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9372, '1411041', 'recodificacion', 'CARCAZA SUPERIOR BASE MARBEL GRANDE', 'CARCAZA SUPERIOR BASE MARBEL GRANDE', 'Código actualizado de MP-015 a 1411041 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9372, '1411041', 'alta_provisoria', NULL, 'CARCAZA SUPERIOR BASE MARBEL GRANDE', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9373, '1411042', 'recodificacion', 'CARCAZA INFERIOR BASE MARBEL GRANDE', 'CARCAZA INFERIOR BASE MARBEL GRANDE', 'Código actualizado de MP-016 a 1411042 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9373, '1411042', 'alta_provisoria', NULL, 'CARCAZA INFERIOR BASE MARBEL GRANDE', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4096, '1411043', 'recodificacion', 'PRECINTO PLASTICOS 250 MM', 'PRECINTO PLASTICOS 250 MM', 'Código actualizado de MP-029 a 1411043 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4096, '1411043', 'alta_provisoria', NULL, 'PRECINTO PLASTICOS 250 MM', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4100, '1411044', 'recodificacion', 'MALLA PLASTICA MOSQUITERO', 'MALLA PLASTICA MOSQUITERO A-550', 'Código actualizado de MP-033 a 1411044 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4100, '1411044', 'alta_provisoria', NULL, 'MALLA PLASTICA MOSQUITERO A-550', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4102, '1411045', 'recodificacion', 'CARCAZA FRENTE ASPIRADOR', 'CARCAZA FRENTE ASPIRADOR A-220', 'Código actualizado de MP-035 a 1411045 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4102, '1411045', 'alta_provisoria', NULL, 'CARCAZA FRENTE ASPIRADOR A-220', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4103, '1411046', 'recodificacion', 'CARCAZA POSTERIOR ASPIRADOR', 'CARCAZA POSTERIOR ASPIRADOR A-220', 'Código actualizado de MP-036 a 1411046 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4103, '1411046', 'alta_provisoria', NULL, 'CARCAZA POSTERIOR ASPIRADOR A-220', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9374, '1411047', 'recodificacion', 'CARCAZA SUPERIOR C-600', 'CARCAZA SUPERIOR C-600', 'Código actualizado de MP-042 a 1411047 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9374, '1411047', 'alta_provisoria', NULL, 'CARCAZA SUPERIOR C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4110, '1411048', 'recodificacion', 'CARCAZA INFERIOR C-600', 'CARCAZA INFERIOR C-600', 'Código actualizado de MP-043 a 1411048 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4110, '1411048', 'alta_provisoria', NULL, 'CARCAZA INFERIOR C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4111, '1411049', 'recodificacion', 'CARCAZA LATERAL C-600', 'CARCAZA LATERAL C-600', 'Código actualizado de MP-044 a 1411049 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4111, '1411049', 'alta_provisoria', NULL, 'CARCAZA LATERAL C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4115, '1411050', 'recodificacion', 'CODO DOBLE ESPIGA', 'CODO DOBLE ESPIGA', 'Código actualizado de MP-048 a 1411050 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4115, '1411050', 'alta_provisoria', NULL, 'CODO DOBLE ESPIGA', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4118, '1413055', 'recodificacion', 'TIRA DE VELCRO', 'TIRA DE VELCRO BASE MARBEL 320/400', 'Código actualizado de MV-001 a 1413055 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4118, '1413055', 'alta_provisoria', NULL, 'TIRA DE VELCRO BASE MARBEL 320/400', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (21, '1517028', 'recodificacion', 'PORTA FILTRO CPAP/BPAP GII BMC', 'PORTA FILTRO CPAP/BPAP GII BMC', 'Código actualizado de PF-001 a 1517028 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (21, '1517028', 'alta_provisoria', NULL, 'PORTA FILTRO CPAP/BPAP GII BMC', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4125, '1419002', 'recodificacion', 'SOPORTE RESPIRADOR PLEGADO S/GRAMPA', 'SOPORTE RESPIRADOR PLEGADO S/GRAMPA C-500', 'Código actualizado de PM-002 a 1419002 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4125, '1419002', 'alta_provisoria', NULL, 'SOPORTE RESPIRADOR PLEGADO S/GRAMPA C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9378, '1419003', 'recodificacion', 'GRAMPA SOPORTE PARA RESPIRADOR', 'GRAMPA SOPORTE PARA RESPIRADOR C-500', 'Código actualizado de PM-003 a 1419003 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9378, '1419003', 'alta_provisoria', NULL, 'GRAMPA SOPORTE PARA RESPIRADOR C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4143, '1413034', 'recodificacion', 'SOPORTE INTERIOR MANIJA', 'SOPORTE INTERIOR MANIJA A-600', 'Código actualizado de PS-020 a 1413034 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4143, '1413034', 'alta_provisoria', NULL, 'SOPORTE INTERIOR MANIJA A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9375, '1413035', 'recodificacion', 'SOPORTE BASE', 'SOPORTE BASE A-600', 'Código actualizado de PS-021 a 1413035 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9375, '1413035', 'alta_provisoria', NULL, 'SOPORTE BASE A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4145, '1413036', 'recodificacion', 'GRAMPA FIJACION INOX. 130MM', 'GRAMPA FIJACION INOX. 130MM BASE MARBEL 320', 'Código actualizado de PS-022 a 1413036 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4145, '1413036', 'alta_provisoria', NULL, 'GRAMPA FIJACION INOX. 130MM BASE MARBEL 320', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4146, '1413037', 'recodificacion', 'PICO SALIDA VACIO', 'PICO SALIDA VACIO A-600', 'Código actualizado de PS-023 a 1413037 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4146, '1413037', 'alta_provisoria', NULL, 'PICO SALIDA VACIO A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4147, '1413038', 'recodificacion', 'O´RING', 'O´RING A-600 (PS-024)', 'Código actualizado de PS-024 a 1413038 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4147, '1413038', 'alta_provisoria', NULL, 'O´RING A-600 (PS-024)', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4149, '1413039', 'recodificacion', 'PATA DE GOMA', 'PATA DE GOMA A-600', 'Código actualizado de PS-026 a 1413039 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4149, '1413039', 'alta_provisoria', NULL, 'PATA DE GOMA A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4150, '1413040', 'recodificacion', 'BUJE ADAPTADOR SILENCIADOR', 'BUJE ADAPTADOR SILENCIADOR A-600', 'Código actualizado de PS-027 a 1413040 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4150, '1413040', 'alta_provisoria', NULL, 'BUJE ADAPTADOR SILENCIADOR A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4152, '1413041', 'recodificacion', 'VALVULA ARANDELA', 'VALVULA ARANDELA A-600', 'Código actualizado de PS-029 a 1413041 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4152, '1413041', 'alta_provisoria', NULL, 'VALVULA ARANDELA A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4153, '1413042', 'recodificacion', 'PORTA VALVULAS', 'PORTA VALVULAS A-600', 'Código actualizado de PS-030 a 1413042 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4153, '1413042', 'alta_provisoria', NULL, 'PORTA VALVULAS A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4154, '1413043', 'recodificacion', 'O´RING', 'O´RING A-600 (PS-031)', 'Código actualizado de PS-031 a 1413043 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4154, '1413043', 'alta_provisoria', NULL, 'O´RING A-600 (PS-031)', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4155, '1413044', 'recodificacion', 'ARO FIJADOR DE CANISTER', 'ARO FIJADOR DE CANISTER A-600', 'Código actualizado de PS-032 a 1413044 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4155, '1413044', 'alta_provisoria', NULL, 'ARO FIJADOR DE CANISTER A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4156, '1413045', 'recodificacion', 'CONO SOPORTE DE ARO CANISTER', 'CONO SOPORTE DE ARO CANISTER A-600', 'Código actualizado de PS-033 a 1413045 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4156, '1413045', 'alta_provisoria', NULL, 'CONO SOPORTE DE ARO CANISTER A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4157, '1413046', 'recodificacion', 'CONECTOR  BCE. VACUOMETRO 3/8" NF', 'CONECTOR BCE. VACUOMETRO 3/8" NF A-600', 'Código actualizado de PS-034 a 1413046 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4157, '1413046', 'alta_provisoria', NULL, 'CONECTOR BCE. VACUOMETRO 3/8" NF A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4158, '1413047', 'recodificacion', 'SILENCIADOR ROSCA 1/8', 'SILENCIADOR ROSCA 1/8 A-600', 'Código actualizado de PS-035 a 1413047 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4158, '1413047', 'alta_provisoria', NULL, 'SILENCIADOR ROSCA 1/8 A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4159, '1413048', 'recodificacion', 'O´RING', 'O´RING A-600 (PS-036)', 'Código actualizado de PS-036 a 1413048 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4159, '1413048', 'alta_provisoria', NULL, 'O´RING A-600 (PS-036)', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4160, '1413049', 'recodificacion', 'GOMA ESPONJA 8 X 20 MM X 70MM', 'GOMA ESPONJA 8 X 20 MM X 70MM A-600', 'Código actualizado de PS-037 a 1413049 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4160, '1413049', 'alta_provisoria', NULL, 'GOMA ESPONJA 8 X 20 MM X 70MM A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4161, '1413050', 'recodificacion', 'TAPA POSTERIOR PINTADO NEGRO', 'TAPA POSTERIOR PINTADO NEGRO A-550', 'Código actualizado de PS-038 a 1413050 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4161, '1413050', 'alta_provisoria', NULL, 'TAPA POSTERIOR PINTADO NEGRO A-550', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4163, '1413051', 'recodificacion', 'GOMA ESPONJA 10 X 20 MM', 'GOMA ESPONJA 10 X 20 MM A-600', 'Código actualizado de PS-040 a 1413051 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4163, '1413051', 'alta_provisoria', NULL, 'GOMA ESPONJA 10 X 20 MM A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4171, '1413052', 'recodificacion', 'SOPORTE FRASCO COLECTOR DIAMETRO 5 MM', 'SOPORTE FRASCO COLECTOR DIAMETRO 5 MM A-550', 'Código actualizado de PS-048 a 1413052 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4171, '1413052', 'alta_provisoria', NULL, 'SOPORTE FRASCO COLECTOR DIAMETRO 5 MM A-550', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9376, '1413053', 'recodificacion', 'SOPORTE SUPERIOR COMPRESOR', 'SOPORTE SUPERIOR COMPRESOR A-220', 'Código actualizado de PS-050 a 1413053 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9376, '1413053', 'alta_provisoria', NULL, 'SOPORTE SUPERIOR COMPRESOR A-220', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9377, '1413054', 'recodificacion', 'SOPORTE INFERIOR COMPRESOR', 'SOPORTE INFERIOR COMPRESOR A-220', 'Código actualizado de PS-051 a 1413054 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9377, '1413054', 'alta_provisoria', NULL, 'SOPORTE INFERIOR COMPRESOR A-220', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8164, '1501007', 'recodificacion', 'Turbina (eje 5mm) PC-307', 'Turbina (eje 5 mm) Medix PC-307', 'Código actualizado de R11391 a 1501007 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8164, '1501007', 'alta_provisoria', NULL, 'Turbina (eje 5 mm) Medix PC-307', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8161, '1517022', 'recodificacion', 'Traba portillo PC-307', 'Traba portillo Medix PC-307', 'Código actualizado de R12146 a 1517022 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8161, '1517022', 'alta_provisoria', NULL, 'Traba portillo Medix PC-307', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8158, '1517023', 'recodificacion', 'Manga portillo iris PC-305', 'Manga portillo iris Medix PC-305', 'Código actualizado de R20103 a 1517023 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8158, '1517023', 'alta_provisoria', NULL, 'Manga portillo iris Medix PC-305', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8167, '1517024', 'recodificacion', 'Burlete portillo puerta lateral PC-307', 'Burlete portillo puerta lateral Medix PC-307', 'Código actualizado de R23465 a 1517024 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8167, '1517024', 'alta_provisoria', NULL, 'Burlete portillo puerta lateral Medix PC-307', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8163, '1517025', 'recodificacion', 'Pasacánulas angular PC-307', 'Pasacánulas angular Medix PC-307', 'Código actualizado de R25266 a 1517025 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8163, '1517025', 'alta_provisoria', NULL, 'Pasacánulas angular Medix PC-307', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8166, '1517026', 'recodificacion', 'Perilla mov. Módulo de comandos PC-307', 'Perilla mov. módulo de comandos Medix PC-307', 'Código actualizado de R31852/1 a 1517026 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8166, '1517026', 'alta_provisoria', NULL, 'Perilla mov. módulo de comandos Medix PC-307', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4189, '1414002', 'recodificacion', 'RESORTE DIAMETRO 5 MM', 'RESORTE DIAMETRO 5 MM A-600', 'Código actualizado de RE-003 a 1414002 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4189, '1414002', 'alta_provisoria', NULL, 'RESORTE DIAMETRO 5 MM A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4232, '1416001', 'recodificacion', 'SUBCONJUNTO CALEFACTOR', 'SUBCONJUNTO CALEFACTOR C-500', 'Código actualizado de SC-001 a 1416001 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4232, '1416001', 'alta_provisoria', NULL, 'SUBCONJUNTO CALEFACTOR C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4233, '1416002', 'recodificacion', 'SUBCONJ. CARCAZA SUPERIOR COMPLETA', 'SUBCONJ. CARCAZA SUPERIOR COMPLETA C-500', 'Código actualizado de SC-002 a 1416002 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4233, '1416002', 'alta_provisoria', NULL, 'SUBCONJ. CARCAZA SUPERIOR COMPLETA C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4234, '1416003', 'recodificacion', 'SUBCONJ. MECANIZADO CARCAZA INFERIOR', 'SUBCONJ. MECANIZADO CARCAZA INFERIOR C-500', 'Código actualizado de SC-003 a 1416003 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4234, '1416003', 'alta_provisoria', NULL, 'SUBCONJ. MECANIZADO CARCAZA INFERIOR C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4235, '1416004', 'recodificacion', 'SUBCONJ. CARCAZA LATERAL', 'SUBCONJ. CARCAZA LATERAL C-500', 'Código actualizado de SC-004 a 1416004 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4235, '1416004', 'alta_provisoria', NULL, 'SUBCONJ. CARCAZA LATERAL C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4236, '1416005', 'recodificacion', 'SUBCONJ. PORTA TERMISTOR', 'SUBCONJ. PORTA TERMISTOR C-500', 'Código actualizado de SC-005 a 1416005 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4236, '1416005', 'alta_provisoria', NULL, 'SUBCONJ. PORTA TERMISTOR C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4237, '1416006', 'recodificacion', 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR', 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR C-500', 'Código actualizado de SC-006 a 1416006 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4237, '1416006', 'alta_provisoria', NULL, 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4238, '1416007', 'recodificacion', 'SUBCONJUNTO PLAQUETA ARMADA', 'SUBCONJUNTO PLAQUETA ARMADA C-500', 'Código actualizado de SC-007 a 1416007 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4238, '1416007', 'alta_provisoria', NULL, 'SUBCONJUNTO PLAQUETA ARMADA C-500', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (2191, '1416008', 'recodificacion', 'PLACA DE CONTROL MARBEL', 'PLACA DE CONTROL MARBEL', 'Código actualizado de SC-008 a 1416008 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (2191, '1416008', 'alta_provisoria', NULL, 'PLACA DE CONTROL MARBEL', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4240, '1416009', 'recodificacion', 'SUBCONJUNTO CALEFACTOR C-600', 'SUBCONJUNTO CALEFACTOR C-600', 'Código actualizado de SC-009 a 1416009 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4240, '1416009', 'alta_provisoria', NULL, 'SUBCONJUNTO CALEFACTOR C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4241, '1416010', 'recodificacion', 'SOPORTE MASTIL MODELO SM', 'SOPORTE MASTIL MODELO SM C-500/C-600', 'Código actualizado de SC-010 a 1416010 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4241, '1416010', 'alta_provisoria', NULL, 'SOPORTE MASTIL MODELO SM C-500/C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4242, '1416011', 'recodificacion', 'SUBCONJ. CARCAZA SUPERIOR COMPLETA', 'SUBCONJ. CARCAZA SUPERIOR COMPLETA C-600', 'Código actualizado de SC-011 a 1416011 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4242, '1416011', 'alta_provisoria', NULL, 'SUBCONJ. CARCAZA SUPERIOR COMPLETA C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4243, '1416012', 'recodificacion', 'SUBCONJ. MECANIZADO CARCAZA INFERIOR', 'SUBCONJ. MECANIZADO CARCAZA INFERIOR C-600', 'Código actualizado de SC-012 a 1416012 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4243, '1416012', 'alta_provisoria', NULL, 'SUBCONJ. MECANIZADO CARCAZA INFERIOR C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4244, '1416013', 'recodificacion', 'SUBCONJ.CARCAZA TRASERA', 'SUBCONJ.CARCAZA TRASERA C-600', 'Código actualizado de SC-013 a 1416013 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4244, '1416013', 'alta_provisoria', NULL, 'SUBCONJ.CARCAZA TRASERA C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4245, '1416014', 'recodificacion', 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR', 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR C-600', 'Código actualizado de SC-014 a 1416014 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4245, '1416014', 'alta_provisoria', NULL, 'SUBCONJ. MECANIZADO DE CARCAZA SUPERIOR C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4246, '1416015', 'recodificacion', 'SUBCONJUNTO PLAQUETA ARMADA C-600', 'SUBCONJUNTO PLAQUETA ARMADA C-600', 'Código actualizado de SC-015 a 1416015 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4246, '1416015', 'alta_provisoria', NULL, 'SUBCONJUNTO PLAQUETA ARMADA C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4247, '1416016', 'recodificacion', 'SOPORTE TIPO RESPIRADOR MODELO SR', 'SOPORTE TIPO RESPIRADOR MODELO SR C-500/C-600', 'Código actualizado de SC-020 a 1416016 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4247, '1416016', 'alta_provisoria', NULL, 'SOPORTE TIPO RESPIRADOR MODELO SR C-500/C-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (2184, '1416019', 'recodificacion', 'CABLE ACCESORIO DE 12V ENCENDEDOR DE AUTOMOTOR', 'CABLE ACCESORIO DE 12V ENCENDEDOR DE AUTOMOTOR', 'Código actualizado de SC-102 a 1416019 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (2184, '1416019', 'alta_provisoria', NULL, 'CABLE ACCESORIO DE 12V ENCENDEDOR DE AUTOMOTOR', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4251, '1416020', 'recodificacion', 'ADAPTADOR FICHA ENCENDEDOR A BATERIA', 'ADAPTADOR FICHA ENCENDEDOR A BATERIA A-600', 'Código actualizado de SC-103 a 1416020 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4251, '1416020', 'alta_provisoria', NULL, 'ADAPTADOR FICHA ENCENDEDOR A BATERIA A-600', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9379, '1416021', 'recodificacion', 'PLACA LLAVE DE ENCENDIDO', 'PLACA LLAVE DE ENCENDIDO A-550', 'Código actualizado de SC-104 a 1416021 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (9379, '1416021', 'alta_provisoria', NULL, 'PLACA LLAVE DE ENCENDIDO A-550', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4253, '1416022', 'recodificacion', 'CONJUNTO NEUMATICO MOVI VAC A-550', 'CONJUNTO NEUMATICO MOVI VAC A-550', 'Código actualizado de SC-105 a 1416022 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4253, '1416022', 'alta_provisoria', NULL, 'CONJUNTO NEUMATICO MOVI VAC A-550', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (2201, '1416023', 'recodificacion', 'GABINETE COMPLETO', 'GABINETE COMPLETO', 'Código actualizado de SC-106 a 1416023 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (2201, '1416023', 'alta_provisoria', NULL, 'GABINETE COMPLETO', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4255, '1416024', 'recodificacion', 'TAPA POSTERIOR MOVI VAC A-550', 'TAPA POSTERIOR MOVI VAC A-550', 'Código actualizado de SC-107 a 1416024 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4255, '1416024', 'alta_provisoria', NULL, 'TAPA POSTERIOR MOVI VAC A-550', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4260, '1416029', 'recodificacion', 'GABINETE MOVI VAC A-220', 'GABINETE MOVI VAC A-220', 'Código actualizado de SC-112 a 1416029 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4260, '1416029', 'alta_provisoria', NULL, 'GABINETE MOVI VAC A-220', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (4261, '1416030', 'recodificacion', 'TAPA POSTERIOR MOVI VAC A-220', 'TAPA POSTERIOR MOVI VAC A-220', 'Código actualizado de SC-113 a 1416030 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (4261, '1416030', 'alta_provisoria', NULL, 'TAPA POSTERIOR MOVI VAC A-220', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (8168, '1208068', 'recodificacion', 'Filtro de aire (Paq x 4) PC-307', 'Filtro de aire (pack x 4) Medix PC-307', 'Código actualizado de TR-69 a 1208068 (criterio de Bejerman). Artículos en Bejerman 19/11/2026'),
  (8168, '1208068', 'alta_provisoria', NULL, 'Filtro de aire (pack x 4) Medix PC-307', 'Código local provisional hasta el alta en Bejerman. Artículos en Bejerman 19/11/2026'),
  (9339, '1208063', 'renombre', 'Filtro bacteriano para concentrador AirSep NewLife', 'Filtro bacteriano conc. AirSep NewLife', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9340, '1208064', 'renombre', 'Filtro de aire para concentrador Caire Companion', 'Filtro de aire conc. Caire Companion', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (82, '1208065', 'renombre', 'FILTRO PART.MEDIAS CONC.REPIRONICS MILLENIUM (EXTERNO)', 'FILTRO PART. MEDIAS RESPIRONICS MILLENNIUM (EXT.)', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7899, '1218012', 'renombre', 'PROLONGADOR DE SENSOR DE FLUJO/PRESIÓN MAGNAMED', 'PROLONGADOR SENSOR FLUJO/PRESIÓN MAGNAMED', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7876, '1502014', 'renombre', 'PLACA FRONTAL OXI. COVIDIEN', 'PLACA FRONTAL OXÍMETRO COVIDIEN', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9240, '1502020', 'renombre', 'PLACA PRINCIPAL A-550', 'PLACA PRINCIPAL MOVI VAC A-550', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9331, '1502022', 'renombre', 'Módulo de ECG para monitor Meditech G3G', 'Módulo de ECG p/monitor MEDITECH G3G', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7861, '1502023', 'renombre', 'PLACA CONTROL LONGFIAN JAY5/5Q', 'PLACA CONTROL LONGFIAN JAY-5/JAY-5Q', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9133, '1502024', 'renombre', 'Placa OXYMAG PCB WITHOUT DISPLAY (FROM SN 5400 TO 18249)', 'Placa OXYMAG PCB sin display (SN 5400 a 18249)', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7863, '1502027', 'renombre', 'PLACA PRINCIPAL G2 T-25T PARA BMC', 'PLACA PRINCIPAL BMC BPAP G2 T-25T', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9157, '1503003', 'renombre', 'Kit Ceolitas Konsung KSOC-5', 'Kit zeolitas KONSUNG KSOC-5', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7859, '1504013', 'renombre', 'Canister ceolita EVERFLO + Válvula', 'Canister zeolita EVERFLO + válvula', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9148, '1506002', 'renombre', 'Teclado mediled (s/n°<4000)', 'Teclado MEDILED (s/n < 4000)', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9336, '1506003', 'renombre', 'Teclado del módulo de control para incubadora Medix PC-305', 'Teclado módulo de control incubadora Medix PC-305', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9338, '1507007', 'renombre', 'Conector plástico interno para concentrador Konsung KSOC-5', 'Conector plástico interno conc. KONSUNG KSOC-5', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9150, '1507008', 'renombre', 'Traba cable "safe lock"', 'Traba cable «safe lock» MEDILED', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9242, '1507009', 'renombre', 'JACK', 'JACK MOVI VAC A-550', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9137, '1508006', 'renombre', 'DISPLAY BACKLIGHT CABLE', 'DISPLAY BACKLIGHT CABLE MAGNAMED OXYMAG', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9151, '1508007', 'renombre', 'Cable alimentación 220vca std arg', 'Cable alimentación 220 VCA std. ARG', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9335, '1508008', 'renombre', 'Cableado del módulo de control para incubadora Medix PC-305', 'Cableado módulo de control incubadora Medix PC-305', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9158, '1510008', 'renombre', 'Kir compresor + rulemanes Yuwell mini', 'Kit compresor + rulemanes YUWELL mini', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (8919, '1510009', 'renombre', 'SILENCIADOR KONSUNG', 'SILENCIADOR KONSUNG KSOC-5', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9135, '1511003', 'renombre', 'KIT ROTARY KNOB', 'KIT ROTARY KNOB MAGNAMED OXYMAG', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9153, '1511004', 'renombre', 'Contador mediled', 'Contador MEDILED', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9149, '1512002', 'renombre', 'Panel acrilico c/filtro (s/n° < 4000)', 'Panel acrílico c/filtro MEDILED (s/n < 4000)', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9154, '1512003', 'renombre', 'Carcazas modulo comando natalcare', 'Carcazas módulo comando Medix NATAL CARE', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9155, '1512004', 'renombre', 'Traba puerta', 'Traba puerta incubadora Medix NATAL CARE', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9341, '1514016', 'renombre', 'Flapper de compresor para concentrador Longfian JAY-5', 'Flapper de compresor conc. LONGFIAN JAY-5', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (157, '1514020', 'renombre', 'CAMISAS COMPRESOR THOMAS 2619/2669 X 2 UNIDADES', 'CAMISAS COMPRESOR THOMAS 2619/2669 X 2', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (158, '1514021', 'renombre', 'CAMISAS COMPRESOR THOMAS 2650 X 2 UNIDADES', 'CAMISAS COMPRESOR THOMAS 2650 X 2', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9138, '1515002', 'renombre', 'FIO2 CONCENTRATION MEASUREMENT CELL - INTERNAL', 'Celda medición FiO2 interna MAGNAMED OXYMAG', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7880, '1516013', 'renombre', 'DIFRAGMA MAGNAMED', 'DIAFRAGMA MAGNAMED', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9132, '1516017', 'renombre', 'TS PNEUMATIC BLOCK FOR OXYMAG', 'TS PNEUMATIC BLOCK MAGNAMED OXYMAG', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9147, '1517005', 'renombre', 'Soporte metálico para reparación de base rodante LONGFIAN', 'Soporte metálico p/reparar base rodante LONGFIAN', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9241, '1517006', 'renombre', 'PULSADOR BISAL', 'PULSADOR BISAL MOVI VAC A-550', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9243, '1517007', 'renombre', 'SOPORTE JACK', 'SOPORTE JACK MOVI VAC A-550', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9327, '1517008', 'renombre', 'Rueda para base de concentrador Longfian JAY-5/JAY-5Q', 'Rueda base de concentrador LONGFIAN JAY-5/JAY-5Q', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9333, '1517011', 'renombre', 'Porta filtro interno Longfian JAY-5/JAY-5Q/JAY-10', 'Porta filtro interno LONGFIAN JAY-5/JAY-5Q/JAY-10', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9334, '1517012', 'renombre', 'Mangueras internas para bomba de aspiración EI K-135', 'Mangueras internas p/bomba de aspiración EI K-135', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9337, '1517013', 'renombre', 'Conjunto de desagote para incubadora Medix PC-305', 'Conjunto de desagote incubadora Medix PC-305', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9344, '1517015', 'renombre', 'Soporte de cable de alimentación para concentrador AirSep NewLife', 'Soporte cable de alimentación conc. AirSep NewLife', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (122, '1517016', 'renombre', 'BASE CONCENTRADOR LONGFIAN JAY 5-Q', 'BASE CONCENTRADOR LONGFIAN JAY-5Q', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (190, '1517018', 'renombre', 'MANIJA VOLCABLE P/VALVULA SUPERIOR CON ESPINA', 'MANIJA VOLCABLE P/VÁLVULA SUPERIOR C/ESPINA', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9134, '1519008', 'renombre', 'KIT 30LPM PROPORTIONAL VALVE', 'KIT 30 LPM PROPORTIONAL VALVE MAGNAMED', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9136, '1519009', 'renombre', 'KIT 200LPM PROPORTIONAL VALVE', 'KIT 200 LPM PROPORTIONAL VALVE MAGNAMED', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9343, '1519010', 'renombre', 'Silenciador de válvulas para concentrador AirSep NewLife', 'Silenciador de válvulas conc. AirSep NewLife', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7877, '1519012', 'renombre', 'VÁLVULLA INTEGRADA MAGNAMED', 'VÁLVULA INTEGRADA MAGNAMED', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7908, '1521001', 'renombre', 'CAPACITORES 8uf', 'CAPACITOR 8 uF LONGFIAN JAY-5', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7910, '1521002', 'renombre', 'CAPACITORES 10uf', 'CAPACITOR 10 uF EVERFLO / AirSep', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7906, '1522004', 'renombre', 'CAUDALIMETRO ALTO FLUJO', 'CAUDALÍMETRO ALTO FLUJO', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (7875, '1522005', 'renombre', 'KIT MEDIDOR DE FIo2', 'KIT MEDIDOR DE FiO2', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026'),
  (9329, '1522006', 'renombre', 'Perilla de flowmeter Longfian JAY-5 (impresa en 3D)', 'Perilla de flowmeter LONGFIAN JAY-5 (impresa 3D)', 'Nombre igual a la descripción del artículo de Bejerman. Artículos en Bejerman 19/11/2026');

-- 6) Postcheck.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM quote_items WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM technical_intervention_items WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR EXISTS (SELECT 1 FROM repuestos_movimientos WHERE repuesto_id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162))
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (7889,7890,7903,7888,7884,7886,7901,7887,7909,7911,8912,8911,7907,8162) AND NOT activo) <> 14
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (23,45,205,214,4263,4270,4294,4297,8484,9259,9261,9295,9298,9299) AND activo) <> 14 THEN
    RAISE EXCEPTION 'Postcheck: las unificaciones no quedaron completas.';
  END IF;
  IF (SELECT COUNT(*) FROM catalogo_repuestos c JOIN (VALUES (9152, '1517027'), (3897, '1403016'), (3898, '1403017'), (8165, '1212032'), (8160, '1517021'), (3929, '1407025'), (3986, '1409063'), (3994, '1409064'), (3995, '1409065'), (3996, '1409066'), (4038, '1409067'), (4039, '1409068'), (194, '1409069'), (4077, '1411037'), (4078, '1411038'), (9371, '1411039'), (2199, '1411040'), (9372, '1411041'), (9373, '1411042'), (4096, '1411043'), (4100, '1411044'), (4102, '1411045'), (4103, '1411046'), (9374, '1411047'), (4110, '1411048'), (4111, '1411049'), (4115, '1411050'), (4118, '1413055'), (21, '1517028'), (4125, '1419002'), (9378, '1419003'), (4143, '1413034'), (9375, '1413035'), (4145, '1413036'), (4146, '1413037'), (4147, '1413038'), (4149, '1413039'), (4150, '1413040'), (4152, '1413041'), (4153, '1413042'), (4154, '1413043'), (4155, '1413044'), (4156, '1413045'), (4157, '1413046'), (4158, '1413047'), (4159, '1413048'), (4160, '1413049'), (4161, '1413050'), (4163, '1413051'), (4171, '1413052'), (9376, '1413053'), (9377, '1413054'), (8164, '1501007'), (8161, '1517022'), (8158, '1517023'), (8167, '1517024'), (8163, '1517025'), (8166, '1517026'), (4189, '1414002'), (4232, '1416001'), (4233, '1416002'), (4234, '1416003'), (4235, '1416004'), (4236, '1416005'), (4237, '1416006'), (4238, '1416007'), (2191, '1416008'), (4240, '1416009'), (4241, '1416010'), (4242, '1416011'), (4243, '1416012'), (4244, '1416013'), (4245, '1416014'), (4246, '1416015'), (4247, '1416016'), (2184, '1416019'), (4251, '1416020'), (9379, '1416021'), (4253, '1416022'), (2201, '1416023'), (4255, '1416024'), (4260, '1416029'), (4261, '1416030'), (8168, '1208068'), (9237, 'FA001'), (7868, '1505002'), (7896, '1213100'), (7913, 'ME064'), (8159, 'FI001')) AS v(id, cod)
        ON v.id = c.id AND c.codigo = v.cod) <> 89
     OR (SELECT COUNT(*) FROM catalogo_repuestos WHERE id IN (9237,7868,7896,7913,8159) AND bejerman_codigo = codigo) <> 5
     OR EXISTS (SELECT 1 FROM catalogo_repuestos c JOIN repuestos_subrubros sr ON sr.codigo = c.subrubro_codigo
                 WHERE c.id IN (9152,3897,3898,8165,8160,3929,3986,3994,3995,3996,4038,4039,194,4077,4078,9371,2199,9372,9373,4096,4100,4102,4103,9374,4110,4111,4115,4118,21,4125,9378,4143,9375,4145,4146,4147,4149,4150,4152,4153,4154,4155,4156,4157,4158,4159,4160,4161,4163,4171,9376,9377,8164,8161,8158,8167,8163,8166,4189,4232,4233,4234,4235,4236,4237,4238,2191,4240,4241,4242,4243,4244,4245,4246,4247,2184,4251,9379,4253,2201,4255,4260,4261,8168,9339,9340,82,83,7892,7872,3579,7899,3874,8550,3896,7898,9142,9145,7876,9236,9240,7881,9331,7861,9133,7863,33,7,8,2198,9157,7859,7874,9148,9336,9338,9150,9242,9137,9151,9335,9238,7885,8917,8918,9158,8919,9135,9153,9149,9154,9155,9341,9140,156,157,158,9138,7864,7867,7870,7880,7894,7897,9132,9147,9241,9243,9327,9328,9332,9333,9334,9337,9342,9344,122,2200,190,149,2202,9131,9134,9136,9343,7877,7912,7908,7910,7902,7891,7904,7906,7875,9329,9330) AND sr.fuente <> 'bejerman')
     OR EXISTS (SELECT 1 FROM catalogo_repuestos WHERE id IN (9152,3897,3898,8165,8160,3929,3986,3994,3995,3996,4038,4039,194,4077,4078,9371,2199,9372,9373,4096,4100,4102,4103,9374,4110,4111,4115,4118,21,4125,9378,4143,9375,4145,4146,4147,4149,4150,4152,4153,4154,4155,4156,4157,4158,4159,4160,4161,4163,4171,9376,9377,8164,8161,8158,8167,8163,8166,4189,4232,4233,4234,4235,4236,4237,4238,2191,4240,4241,4242,4243,4244,4245,4246,4247,2184,4251,9379,4253,2201,4255,4260,4261,8168,9339,9340,82,83,7892,7872,3579,7899,3874,8550,3896,7898,9142,9145,7876,9236,9240,7881,9331,7861,9133,7863,33,7,8,2198,9157,7859,7874,9148,9336,9338,9150,9242,9137,9151,9335,9238,7885,8917,8918,9158,8919,9135,9153,9149,9154,9155,9341,9140,156,157,158,9138,7864,7867,7870,7880,7894,7897,9132,9147,9241,9243,9327,9328,9332,9333,9334,9337,9342,9344,122,2200,190,149,2202,9131,9134,9136,9343,7877,7912,7908,7910,7902,7891,7904,7906,7875,9329,9330) AND (subrubro_codigo IS NULL OR LENGTH(nombre) > 50)) THEN
    RAISE EXCEPTION 'Postcheck: los códigos, subrubros o nombres no quedaron como se esperaba.';
  END IF;
  IF EXISTS (SELECT 1 FROM quotes qq, jsonb_array_elements(COALESCE(qq.technical_snapshot->'items','[]'::jsonb)) e
              WHERE qq.id IN (16107,16121,16115) AND (e->>'repuesto_id' = '7886' OR e->>'codigo' IN ('ME-081','SC-105')))
     OR (SELECT COUNT(*) FROM quote_items WHERE id IN (4822,4913,4825) AND repuesto_codigo IN ('1409069','1416022')) <> 3 THEN
    RAISE EXCEPTION 'Postcheck: los presupuestos abiertos no quedaron al día.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Artículos en Bejerman 19/11/2026%') <> 253 THEN
    RAISE EXCEPTION 'Postcheck: no están los 253 registros de repuestos_cambios.';
  END IF;
END
$$;

\echo '=== Resumen ==='
SELECT (SELECT COUNT(*) FROM catalogo_repuestos WHERE activo AND bejerman_codigo IS NULL AND COALESCE(tipo_articulo,'nuevo') = 'nuevo') AS activas_sin_vinculo,
       (SELECT COUNT(*) FROM catalogo_repuestos WHERE activo AND codigo ~ '^[A-Z]{2}-[0-9]{3}$') AS activas_con_letras,
       (SELECT COUNT(*) FROM repuestos_cambios WHERE nota LIKE '%Artículos en Bejerman 19/11/2026%') AS cambios;
