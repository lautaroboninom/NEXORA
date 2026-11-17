"""Historial operativo sin importes: hechos locales y comprobantes de Bejerman.

Cada fila es un movimiento con la misma forma: fecha, tipo, depósito, partida,
cantidad con signo, estado y comprobante o referencia. Los movimientos que
NEXORA todavía no registró en Bejerman (consumos y ajustes por conteo
pendientes, bloqueados o a verificar) aparecen con su estado: no son stock
legal hasta que se confirman.
"""
from __future__ import annotations

from django.db import connection
from rest_framework.exceptions import ValidationError

TIPOS = ("compra", "consumo", "devolucion", "ajuste_conteo", "conteo", "ajuste")
DEPOSITOS = ("VAL", "SAR", "TALLER")


def _read(sql, params):
    with connection.cursor() as cur:
        cur.execute(sql, params)
        names = [column[0] for column in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]


def _positive_int(value, label):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{label} inválido") from exc
    if number <= 0:
        raise ValidationError(f"{label} inválido")
    return number


def list_repuestos_inventory_movements(params=None):
    """Una sola lista cronológica; las reservas de presupuestos no son movimientos."""
    params = params or {}
    try:
        limit = int(params.get("limit") or 100)
    except (ValueError, TypeError):
        limit = 100
    limit = max(1, min(limit, 500))
    where, values = [], []
    if str(params.get("repuesto_id") or "").strip():
        where.append("repuesto_id=%s")
        values.append(_positive_int(params.get("repuesto_id"), "repuesto_id"))
    deposito = str(params.get("deposito") or "").strip().upper()
    if deposito:
        if deposito not in DEPOSITOS:
            raise ValidationError("Depósito inválido")
        where.append("deposito=%s")
        values.append(deposito)
    tipo = str(params.get("tipo") or "").strip().lower()
    if tipo:
        if tipo not in TIPOS:
            raise ValidationError("Tipo de movimiento inválido")
        where.append("tipo=%s")
        values.append(tipo)
    sql = """
    SELECT * FROM (
      SELECT 'local:'||m.id::text AS id,m.repuesto_id,cr.codigo,cr.nombre,m.created_at AS fecha,
             CASE WHEN m.tipo IN ('egreso_aprobado','egreso','consumo') THEN 'consumo'
                  WHEN m.tipo IN ('ingreso_anulacion_aprobado','ingreso_reapertura','devolucion') THEN 'devolucion'
                  WHEN m.tipo IN ('ingreso_compra','compra') THEN 'compra'
                  WHEN m.tipo='ajuste_conteo' THEN 'ajuste_conteo'
                  ELSE 'ajuste' END AS tipo,
             m.deposito,NULL::text AS partida,m.qty AS cantidad,
             CASE WHEN m.deposito='TALLER' THEN 'local' ELSE 'historico_local' END AS estado,
             NULL::text AS comprobante,
             CASE WHEN m.ref_tipo='quote' THEN 'OS '||COALESCE(q.ingreso_id::text,'sin dato')
                  WHEN m.ref_tipo='conteo' THEN 'Conteo físico'
                  WHEN m.ref_tipo='proveedor_externo' THEN pe.nombre END AS referencia,
             m.stock_prev,m.stock_new,u.nombre AS usuario,
             CONCAT_WS(' · ',CASE WHEN m.deposito IS NULL THEN 'Histórico local' END,NULLIF(m.nota,'')) AS nota,
             NULL::text AS error
        FROM repuestos_movimientos m
        JOIN catalogo_repuestos cr ON cr.id=m.repuesto_id
        LEFT JOIN users u ON u.id=m.created_by
        LEFT JOIN proveedores_externos pe ON m.ref_tipo='proveedor_externo' AND pe.id=m.ref_id
        LEFT JOIN quotes q ON m.ref_tipo='quote' AND q.id=m.ref_id

      UNION ALL

      SELECT 'bejerman-compra:'||h.remote_company||':'||h.remote_branch||':'||h.remote_document_id::text||':'||h.remote_line_id::text,
             h.repuesto_id,cr.codigo,cr.nombre,
             COALESCE(h.issue_date::timestamp AT TIME ZONE 'America/Argentina/Buenos_Aires',h.imported_at),
             'compra',h.deposit_code,NULLIF(h.partida,''),
             h.quantity*COALESCE(NULLIF(h.stock_sign,0),1),'confirmado',
             CONCAT_WS(' ',h.document_type,h.document_letter,h.point_of_sale||'-'||h.document_number),
             NULLIF(h.supplier_name,''),NULL::numeric,NULL::numeric,u.nombre,NULL::text,NULL::text
        FROM repuestos_compras_historial h
        JOIN catalogo_repuestos cr ON cr.id=h.repuesto_id
        LEFT JOIN bejerman_purchase_entries e ON e.id=h.nexora_entry_id
        LEFT JOIN users u ON u.id=e.created_by_user_id
       WHERE h.active=TRUE AND h.updates_stock=TRUE

      UNION ALL

      SELECT 'operacion:'||op.id::text||':'||item.ordinality::text,
             cr.id,cr.codigo,cr.nombre,op.created_at,
             CASE op.tipo WHEN 'consumo' THEN 'consumo' WHEN 'reversion' THEN 'devolucion' ELSE 'ajuste_conteo' END,
             dep.codigo,NULLIF(item.value->>'partida',''),
             ABS(COALESCE(NULLIF(item.value->>'cantidad','')::numeric,0))
               * CASE WHEN op.tipo IN ('reversion','ajuste_entrada') THEN 1 ELSE -1 END,
             CASE WHEN doc.estado='confirmed' THEN 'confirmado'
                  WHEN doc.estado IN ('sending','uncertain') THEN 'a_verificar'
                  WHEN op.estado='cancelled' THEN 'descartado'
                  WHEN op.estado IN ('blocked','failed_review') THEN 'bloqueado'
                  ELSE 'pendiente' END,
             CASE WHEN doc.estado='confirmed' THEN NULLIF(CONCAT_WS(' ',
                    op.response_payload #>> ARRAY['documents',dep.codigo,'evidence','0','document_type'],
                    op.response_payload #>> ARRAY['documents',dep.codigo,'evidence','0','document_number']),'') END,
             CASE WHEN op.tipo IN ('ajuste_entrada','ajuste_salida') THEN 'Conteo físico'
                  ELSE 'OS '||op.ingreso_id::text END,
             NULL::numeric,NULL::numeric,u.nombre,
             CONCAT_WS(' · ',
                       CASE WHEN item.value ? 'contado'
                            THEN 'Contado '||trim_scale(NULLIF(item.value->>'contado','')::numeric)::text END,
                       CASE WHEN item.value ? 'esperado'
                            THEN 'Esperado '||trim_scale(NULLIF(item.value->>'esperado','')::numeric)::text END,
                       CASE WHEN op.tipo IN ('ajuste_entrada','ajuste_salida')
                            THEN 'Causa '||COALESCE(NULLIF(op.request_payload->>'causa',''),'DS') END,
                       NULLIF(c.nota,'')),
             CASE WHEN doc.estado<>'confirmed' AND op.estado NOT IN ('succeeded','cancelled') THEN op.last_error END
        FROM repuestos_presupuesto_operaciones op
       CROSS JOIN LATERAL jsonb_array_elements(COALESCE(op.request_payload->'items','[]'::jsonb))
             WITH ORDINALITY item(value,ordinality)
       CROSS JOIN LATERAL (SELECT COALESCE(NULLIF(item.value->>'deposito',''),'VAL') AS codigo) dep
       CROSS JOIN LATERAL (SELECT COALESCE(op.response_payload #>> ARRAY['documents',dep.codigo,'status'],'') AS estado) doc
        JOIN catalogo_repuestos cr ON cr.id=CASE WHEN item.value->>'repuesto_id' ~ '^[0-9]+$'
                                                THEN (item.value->>'repuesto_id')::integer END
        LEFT JOIN repuestos_conteos c ON c.id=CASE WHEN item.value->>'conteo_id' ~ '^[0-9]+$'
                                                  THEN (item.value->>'conteo_id')::bigint END
        LEFT JOIN users u ON u.id=op.created_by
       WHERE doc.estado='confirmed'
          OR op.estado NOT IN ('succeeded','cancelled')
          OR (op.estado='cancelled' AND op.tipo IN ('ajuste_entrada','ajuste_salida'))

      UNION ALL

      SELECT 'conteo:'||c.id::text,c.repuesto_id,cr.codigo,cr.nombre,c.created_at,'conteo',
             c.deposito,NULLIF(c.partida,''),0::numeric,
             CASE c.resultado WHEN 'sin_control_stock' THEN 'sin_control_stock'
                              WHEN 'observacion' THEN 'observacion'
                              WHEN 'reemplazado' THEN 'reemplazado'
                              ELSE 'sin_movimiento' END,
             NULL::text,'Conteo físico',NULL::numeric,NULL::numeric,u.nombre,
             CONCAT_WS(' · ','Contado '||trim_scale(c.cantidad)::text,
                       CASE WHEN c.stock_bejerman IS NOT NULL THEN 'Bejerman '||trim_scale(c.stock_bejerman)::text END,
                       CASE WHEN c.esperado IS NOT NULL THEN 'Esperado '||trim_scale(c.esperado)::text END,
                       CASE WHEN c.diferencia IS NOT NULL AND c.resultado IN ('observacion','reemplazado')
                            THEN 'Diferencia '||trim_scale(c.diferencia)::text END,
                       NULLIF(c.nota,'')),
             NULL::text
        FROM repuestos_conteos c
        JOIN catalogo_repuestos cr ON cr.id=c.repuesto_id
        LEFT JOIN users u ON u.id=c.created_by
       WHERE c.resultado NOT IN ('ajuste','ajuste_local')
    ) movimientos
    __WHERE__
    ORDER BY fecha DESC NULLS LAST,id DESC
    LIMIT %s
    """.replace("__WHERE__", ("WHERE " + " AND ".join(where)) if where else "")
    return _read(sql, [*values, limit])
