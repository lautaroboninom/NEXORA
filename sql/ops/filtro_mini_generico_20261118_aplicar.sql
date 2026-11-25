-- Filtro genérico BMC MINI (Bejerman 1208004, ficha NEXORA 510): nombre sin «Genérico» y costo como el original. 18/11/2026.
-- Pedido del jefe el 18/11/2026. El original 1208049 lleva partida en Bejerman y el genérico 1208004 no. Para la OS 29953
-- se va a usar el genérico, y el nombre de la ficha es lo que se imprime en el presupuesto del cliente.
--
-- Nombre: «Filtro de aire Auto CPAP BMC MINI», igual al original. Sólo en NEXORA: Bejerman conserva su descripción
--         («Par filtro de aire Auto CPAP BMC MINI Genérico», en bejerman_descripcion) y la sincronización del catálogo
--         no pisa el nombre. En los buscadores se distinguen por el código (1208049 contra 1208004).
-- Costo:  USD 1,00 con multiplicador 4,5, como el original 1208049. Tenía USD 38,00, sin multiplicador propio (sugería
--         $86.640 por unidad). La única compra en Bejerman, el RT X 00001-00000436 de BMC del 03/11/2023, costó $336,25 por
--         unidad, cerca de USD 1 en ese momento.
--
-- Correr en una sola transacción:  psql -v ON_ERROR_STOP=1 -1 -f <este archivo>
-- Reversión: filtro_mini_generico_20261118_revertir.sql
SET client_encoding = 'UTF8';
\pset pager off

-- Mismo lock que la sincronización de repuestos: no se cruza con una pasada del sync.
SELECT pg_advisory_xact_lock(726498301);

DO $$
DECLARE
  r record;
  dolar numeric;
BEGIN
  IF EXISTS (SELECT 1 FROM repuestos_cambios WHERE nota LIKE '%Filtro MINI genérico 18/11/2026%') THEN
    RAISE EXCEPTION 'Esta corrección ya se aplicó.';
  END IF;

  SELECT dolar_ars INTO dolar FROM repuestos_config ORDER BY id LIMIT 1;
  IF dolar IS DISTINCT FROM 1520 THEN
    RAISE EXCEPTION 'El dólar de repuestos_config ya no es 1.520 (es %): revisar la conversión antes de aplicar.', dolar;
  END IF;

  SELECT * INTO r FROM catalogo_repuestos WHERE id = 510 FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'No existe la ficha 510.';
  END IF;
  IF r.codigo <> '1208004' OR r.bejerman_codigo IS DISTINCT FROM '1208004' OR NOT r.activo
     OR COALESCE(r.tipo_articulo, 'nuevo') <> 'nuevo' THEN
    RAISE EXCEPTION 'La ficha 510 ya no es el 1208004 nuevo, activo y vinculado (código %, Bejerman %, activa %, tipo %).',
      r.codigo, r.bejerman_codigo, r.activo, r.tipo_articulo;
  END IF;
  IF r.nombre <> 'Filtro de aire Auto CPAP BMC MINI Genérico' THEN
    RAISE EXCEPTION 'El nombre de la ficha 510 cambió: %', r.nombre;
  END IF;
  IF r.costo_moneda <> 'USD' OR r.costo_usd IS DISTINCT FROM 38.00 OR r.costo_neto <> 55290.00
     OR r.multiplicador IS NOT NULL THEN
    RAISE EXCEPTION 'El costo de la ficha 510 cambió (moneda %, USD %, neto %, multiplicador %): no se pisa.',
      r.costo_moneda, r.costo_usd, r.costo_neto, r.multiplicador;
  END IF;
END
$$;

-- Se escribe como lo hace la pantalla de Repuestos: costo en USD y costo neto al dólar vigente.
UPDATE catalogo_repuestos
   SET nombre = 'Filtro de aire Auto CPAP BMC MINI',
       costo_moneda = 'USD',
       costo_usd = 1.00,
       costo_neto = round(1.00 * (SELECT dolar_ars FROM repuestos_config ORDER BY id LIMIT 1), 2),
       multiplicador = 4.5000,
       updated_at = NOW()
 WHERE id = 510;

INSERT INTO repuestos_cambios (repuesto_id, codigo, accion, nombre_prev, nombre_new, nota) VALUES
  (510, '1208004', 'renombre', 'Filtro de aire Auto CPAP BMC MINI Genérico', 'Filtro de aire Auto CPAP BMC MINI',
   'Sin «Genérico» porque el nombre se imprime en el presupuesto; Bejerman conserva su descripción. Pedido del jefe. Filtro MINI genérico 18/11/2026'),
  (510, '1208004', 'costo', NULL, NULL,
   'Costo USD 38,00 sin multiplicador propio pasa a USD 1,00 con multiplicador 4,5, como el original 1208049. La única compra en Bejerman (RT X 00001-00000436 de BMC, 03/11/2023) costó $336,25 por unidad. Pedido del jefe. Filtro MINI genérico 18/11/2026');

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM catalogo_repuestos
                  WHERE id = 510 AND nombre = 'Filtro de aire Auto CPAP BMC MINI' AND costo_moneda = 'USD'
                    AND costo_usd = 1.00 AND costo_neto = 1520.00 AND multiplicador = 4.5
                    AND bejerman_codigo = '1208004' AND activo) THEN
    RAISE EXCEPTION 'Postcheck: la ficha 510 no quedó como se esperaba.';
  END IF;
  IF (SELECT COUNT(*) FROM repuestos_cambios WHERE repuesto_id = 510 AND nota LIKE '%Filtro MINI genérico 18/11/2026%') <> 2 THEN
    RAISE EXCEPTION 'Postcheck: no quedaron los 2 registros en repuestos_cambios.';
  END IF;
END
$$;

\echo '=== Original y genérico (precio sugerido con la configuración vigente) ==='
SELECT c.id, c.codigo, c.nombre, c.bejerman_descripcion, c.bejerman_controla_partida AS partida,
       c.costo_moneda, c.costo_usd, c.costo_neto,
       COALESCE(c.multiplicador, cfg.multiplicador_general) AS mult,
       round(c.costo_neto * COALESCE(c.multiplicador, cfg.multiplicador_general), 2) AS precio_sugerido
  FROM catalogo_repuestos c
 CROSS JOIN (SELECT multiplicador_general FROM repuestos_config ORDER BY id LIMIT 1) cfg
 WHERE c.id IN (497, 510)
 ORDER BY c.id;

\echo '=== Registro en repuestos_cambios ==='
SELECT id, accion, nombre_prev, nombre_new, created_at FROM repuestos_cambios
 WHERE repuesto_id = 510 AND nota LIKE '%Filtro MINI genérico 18/11/2026%' ORDER BY id;
