"""Historial de compras Bejerman, importado sin modificar existencias ni costos.

Se relee el conjunto completo de artículos vinculados: una fecha de emisión no
detecta documentos retrofechados, y un cursor de modificación no detecta borrados.
La clave de cada renglón es la PK remota, independiente del número comercial.
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import connection, transaction
from django.utils import timezone

from .bejerman_purchase_entries import BejermanPurchaseError


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _rows(sql: str, params=()) -> list[dict[str, Any]]:
    with connection.cursor() as cur:
        cur.execute(sql, params)
        columns = [column[0] for column in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]


def _decimal(value: Any) -> Decimal:
    try:
        result = Decimal(_text(value).replace(",", ".") or "0")
        if not result.is_finite():
            raise InvalidOperation
        return result
    except InvalidOperation as exc:
        raise ValueError("Bejerman devolvió un importe o una cantidad inválidos") from exc


def build_purchase_history_query(article_codes: list[str]) -> str:
    if not article_codes:
        raise ValueError("Se requiere al menos un artículo para consultar compras")
    codes = ",".join("N'" + code.replace("'", "''") + "'" for code in sorted(set(article_codes)))
    # {database} lo sustituye exclusivamente el lector compartido que valida el
    # destino explícito y su correspondencia con el entorno SDK TEST/PROD.
    return """
SELECT RTRIM(c.sccemp_Codigo) AS remote_company,
       RTRIM(c.sccsuc_Cod) AS remote_branch,
       c.scc_ID AS remote_document_id, d.sdc_ID AS remote_line_id,
       RTRIM(t.spctco_Cod) AS document_type, RTRIM(t.spc_Letra) AS document_letter,
       RTRIM(t.spc_CodPvt) AS point_of_sale, RTRIM(t.spc_Nro) AS document_number,
       RTRIM(c.sccpro_Cod) AS supplier_code, RTRIM(c.sccpro_RazSoc) AS supplier_name,
       CONVERT(varchar(10),c.scc_FEmision,23) AS issue_date,
       CONVERT(varchar(23),c.scc_FecMod,121) AS remote_modified_at,
       RTRIM(d.sdcart_CodGen)
         + CASE WHEN RTRIM(d.sdcart_CodEle1)<>'' THEN '-'+RTRIM(d.sdcart_CodEle1) ELSE '' END
         + CASE WHEN RTRIM(d.sdcart_CodEle2)<>'' THEN '-'+RTRIM(d.sdcart_CodEle2) ELSE '' END
         + CASE WHEN RTRIM(d.sdcart_CodEle3)<>'' THEN '-'+RTRIM(d.sdcart_CodEle3) ELSE '' END AS article_code,
       RTRIM(d.sdc_Desc) AS article_description,
       RTRIM(COALESCE(NULLIF(d.sdcdep_Cod,''),c.sccdep_Cod,'')) AS deposit_code,
       RTRIM(d.sdcstp_Partida) AS partida,
       d.sdc_CantUM1 AS quantity, d.sdc_PrecioUn AS unit_value,
       d.sdc_ImpTot AS total_value, c.scc_SgnStk AS stock_sign,
       c.scc_ActStock AS updates_stock
  FROM {database}.dbo.SegCabC c
  JOIN {database}.dbo.SegDetC d
    ON d.sdcemp_Codigo=c.sccemp_Codigo AND d.sdcsuc_Cod=c.sccsuc_Cod
   AND d.sdcscc_ID=c.scc_ID
 CROSS APPLY (
       SELECT TOP 1 p.* FROM {database}.dbo.SegTiposC p
        WHERE p.spcemp_Codigo=c.sccemp_Codigo AND p.spcsuc_Cod=c.sccsuc_Cod
          AND p.spcscc_ID=c.scc_ID AND RTRIM(p.spctco_Cod)<>'OC'
        ORDER BY p.spctco_AcStk DESC,p.spc_OrdenLis,p.spctco_Cod
 ) t
 WHERE RTRIM(c.scctop_Cod)='MC' AND d.sdc_TipoIt='A'
   AND (RTRIM(d.sdcart_CodGen)
         + CASE WHEN RTRIM(d.sdcart_CodEle1)<>'' THEN '-'+RTRIM(d.sdcart_CodEle1) ELSE '' END
         + CASE WHEN RTRIM(d.sdcart_CodEle2)<>'' THEN '-'+RTRIM(d.sdcart_CodEle2) ELSE '' END
         + CASE WHEN RTRIM(d.sdcart_CodEle3)<>'' THEN '-'+RTRIM(d.sdcart_CodEle3) ELSE '' END) IN (__CODES__)
 ORDER BY c.sccemp_Codigo,c.sccsuc_Cod,c.scc_ID,d.sdc_ID
""".replace("__CODES__", codes).strip()


def _document_key(row: dict[str, Any]) -> tuple[str, ...]:
    def digits(value: Any, width: int) -> str:
        text = _text(value)
        return text.zfill(width) if text.isdigit() else text.upper()
    return (
        _text(row.get("supplier_code")).upper(), _text(row.get("document_type")).upper(),
        _text(row.get("document_letter")).upper(), digits(row.get("point_of_sale"), 5),
        digits(row.get("document_number"), 8),
    )


def _normalize_purchase_row(row: dict[str, Any], catalog: dict[str, int]) -> dict[str, Any]:
    normalized = {key: _text(value) for key, value in row.items()}
    for key in ("remote_document_id", "remote_line_id"):
        try:
            normalized[key] = int(row[key])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Bejerman devolvió una compra sin identidad remota válida") from exc
        if normalized[key] <= 0:
            raise ValueError("Bejerman devolvió una identidad remota de compra inválida")
    if not normalized.get("remote_company") or not normalized.get("document_type"):
        raise ValueError("Bejerman devolvió una compra sin empresa o tipo de comprobante")
    code = _text(row.get("article_code"))
    if code.upper() not in catalog:
        raise ValueError(f"Bejerman devolvió un artículo fuera de la consulta: {code}")
    normalized["repuesto_id"] = catalog[code.upper()]
    for key in ("quantity", "unit_value", "total_value"):
        normalized[key] = _decimal(row.get(key))
    normalized["stock_sign"] = int(row.get("stock_sign") or 0)
    normalized["updates_stock"] = _text(row.get("updates_stock")).lower() in {"true", "1", "s", "si"}
    normalized["fingerprint"] = hashlib.sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()
    normalized["raw"] = json.dumps(row, ensure_ascii=False, default=str)
    return normalized


def sync_repuestos_purchase_history(
    company_key: str = "SEPID", actor_user_id: int | None = None, reader=None,
) -> dict[str, Any]:
    """Importa/reconcilia historial completo; nunca emite ni modifica stock.

    El lector debe devolver una lista completa o lanzar una excepción. Las
    escrituras locales empiezan sólo después de validar toda la respuesta.
    """
    if _text(company_key).upper() != "SEPID":
        raise BejermanPurchaseError("PURCHASE_HISTORY_COMPANY_INVALID", "La sincronización de repuestos sólo admite SEPID")
    catalog_rows = _rows("SELECT id, bejerman_codigo AS codigo FROM catalogo_repuestos WHERE NULLIF(TRIM(bejerman_codigo),'') IS NOT NULL ORDER BY id")
    catalog = {_text(row["codigo"]).upper(): row["id"] for row in catalog_rows if _text(row["codigo"])}
    if not catalog:
        return {"companyKey": "SEPID", "imported": 0, "deactivated": 0, "documents": 0}
    if reader is None:
        from .repuestos_bejerman_reader import read_bejerman_rows
        reader = read_bejerman_rows
    read_started_at = timezone.now()
    remote_rows = reader(build_purchase_history_query(list(catalog)), company_key="SEPID")
    if not isinstance(remote_rows, list):
        raise ValueError("El lector de compras no devolvió una lectura completa")
    normalized = [_normalize_purchase_row(row, catalog) for row in remote_rows]
    seen = set()
    for row in normalized:
        key = tuple(row[name] for name in ("remote_company", "remote_branch", "remote_document_id", "remote_line_id"))
        if key in seen:
            raise ValueError("Bejerman devolvió renglones de compra con identidad duplicada")
        seen.add(key)
    local_entries = _rows("""
        SELECT id,supplier_code,comprobante_tipo AS document_type,
               comprobante_letra AS document_letter,comprobante_pto_venta AS point_of_sale,
               comprobante_numero AS document_number
          FROM bejerman_purchase_entries WHERE company_key='SEPID' AND status<>'cancelled'
    """)
    entry_index: dict[tuple[str, ...], list[str]] = {}
    for entry in local_entries:
        entry_index.setdefault(_document_key(entry), []).append(entry["id"])
    now = read_started_at
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext('repuestos-purchase-history:SEPID'))")
            cur.execute("SELECT MAX(last_seen_at) FROM repuestos_compras_historial WHERE company_key='SEPID'")
            latest = cur.fetchone()[0]
            if latest is not None and latest > read_started_at:
                return {"companyKey": "SEPID", "imported": 0, "deactivated": 0, "documents": 0, "superseded": True}
            for row in normalized:
                links = entry_index.get(_document_key(row)) or []
                entry_id = links[0] if len(links) == 1 else None
                cur.execute("""
                    INSERT INTO repuestos_compras_historial (
                      company_key,remote_company,remote_branch,remote_document_id,remote_line_id,
                      document_type,document_letter,point_of_sale,document_number,supplier_code,
                      supplier_name,issue_date,remote_modified_at,repuesto_id,article_code,
                      article_description,deposit_code,partida,quantity,unit_value,total_value,
                      stock_sign,updates_stock,nexora_entry_id,fingerprint,raw,active,last_seen_at
                    ) VALUES ('SEPID',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,TRUE,%s)
                    ON CONFLICT (company_key,remote_company,remote_branch,remote_document_id,remote_line_id)
                    DO UPDATE SET document_type=EXCLUDED.document_type,document_letter=EXCLUDED.document_letter,
                      point_of_sale=EXCLUDED.point_of_sale,document_number=EXCLUDED.document_number,
                      supplier_code=EXCLUDED.supplier_code,supplier_name=EXCLUDED.supplier_name,
                      issue_date=EXCLUDED.issue_date,remote_modified_at=EXCLUDED.remote_modified_at,
                      repuesto_id=EXCLUDED.repuesto_id,article_code=EXCLUDED.article_code,
                      article_description=EXCLUDED.article_description,deposit_code=EXCLUDED.deposit_code,
                      partida=EXCLUDED.partida,quantity=EXCLUDED.quantity,unit_value=EXCLUDED.unit_value,
                      total_value=EXCLUDED.total_value,stock_sign=EXCLUDED.stock_sign,
                      updates_stock=EXCLUDED.updates_stock,nexora_entry_id=EXCLUDED.nexora_entry_id,
                      fingerprint=EXCLUDED.fingerprint,raw=EXCLUDED.raw,active=TRUE,last_seen_at=EXCLUDED.last_seen_at
                """, [row.get(name) or None if name == "issue_date" else row.get(name) for name in (
                    "remote_company","remote_branch","remote_document_id","remote_line_id","document_type",
                    "document_letter","point_of_sale","document_number","supplier_code","supplier_name",
                    "issue_date","remote_modified_at","repuesto_id","article_code","article_description",
                    "deposit_code","partida","quantity","unit_value","total_value","stock_sign","updates_stock",
                )] + [entry_id, row["fingerprint"], row["raw"], now])
            cur.execute("""
                UPDATE repuestos_compras_historial SET active=FALSE
                 WHERE company_key='SEPID' AND active=TRUE AND last_seen_at<%s
                   AND UPPER(TRIM(article_code))=ANY(%s)
            """, [now, list(catalog)])
            deactivated = cur.rowcount
    return {"companyKey": "SEPID", "imported": len(normalized), "deactivated": deactivated,
            "documents": len({(row["remote_company"],row["remote_branch"],row["remote_document_id"]) for row in normalized}),
            "checkedAt": now.isoformat()}


def lookup_repuestos_stock_document(origin: str, reader=None) -> list[dict[str, Any]]:
    """Lee la evidencia del importador STOCK por IdOrigen; no deduce éxito.

    El llamador debe exigir una única cabecera y comparar todos sus renglones
    con el payload persistido (tipo, artículo, depósito, partida y cantidades).
    """
    origin = _text(origin)
    if not origin or len(origin) > 50 or any(ord(char) < 32 for char in origin):
        raise ValueError("IdOrigen de stock inválido")
    if reader is None:
        from .repuestos_bejerman_reader import read_bejerman_rows
        reader = read_bejerman_rows
    literal = "N'" + origin.replace("'", "''") + "'"
    sql = """
SELECT RTRIM(i.csi_ID) AS origin,
       RTRIM(c.cmsemp_Codigo) AS remote_company,RTRIM(c.cmssuc_Cod) AS remote_branch,
       c.cms_ID AS remote_document_id,m.mst_ID AS remote_line_id,
       RTRIM(c.cmstco_Cod) AS document_type,RTRIM(c.cms_Circuito) AS circuit,
       RTRIM(c.cms_Nro) AS document_number,
       CONVERT(varchar(10),c.cms_FComp,23) AS issue_date,
       RTRIM(m.mstart_CodGen)
         + CASE WHEN RTRIM(m.mstart_CodEle1)<>'' THEN '-'+RTRIM(m.mstart_CodEle1) ELSE '' END
         + CASE WHEN RTRIM(m.mstart_CodEle2)<>'' THEN '-'+RTRIM(m.mstart_CodEle2) ELSE '' END
         + CASE WHEN RTRIM(m.mstart_CodEle3)<>'' THEN '-'+RTRIM(m.mstart_CodEle3) ELSE '' END AS article_code,
       RTRIM(m.mstdep_Cod) AS deposit_code,RTRIM(m.mststp_Partida) AS partida,
       m.mst_CantUM1 AS quantity,m.mst_CantUM2 AS quantity_um2,
       m.mst_CantStockUM1 AS stock_quantity,m.mst_CantStockUM2 AS stock_quantity_um2,
       RTRIM(ISNULL(m.mstcem_Cod,'')) AS cause
  FROM {database}.dbo.CabMovSImport i
  JOIN {database}.dbo.CabMovS c ON c.cmsemp_Codigo=i.csiemp_Codigo
   AND c.cmssuc_Cod=i.csisuc_Cod AND c.cms_ID=i.csicms_ID
  JOIN {database}.dbo.MovStock m ON m.mstemp_Codigo=c.cmsemp_Codigo
   AND m.mstsuc_Cod=c.cmssuc_Cod AND m.mstcms_ID=c.cms_ID
 WHERE RTRIM(i.csi_ID)=__ORIGIN__
 ORDER BY c.cmsemp_Codigo,c.cmssuc_Cod,c.cms_ID,m.mst_ID
""".replace("__ORIGIN__", literal).strip()
    result = reader(sql, company_key="SEPID")
    if not isinstance(result, list):
        raise ValueError("El lector no devolvió evidencia completa del comprobante")
    return result


def list_repuestos_purchase_history(params: dict[str, Any] | None = None) -> dict[str, Any]:
    params = params or {}
    where = ["company_key='SEPID'"]
    values: list[Any] = []
    if _text(params.get("repuesto_id")):
        where.append("repuesto_id=%s")
        values.append(int(params["repuesto_id"]))
    if _text(params.get("depositCode")):
        where.append("deposit_code=%s")
        values.append(_text(params["depositCode"]).upper())
    if _text(params.get("includeInactive")).lower() not in {"true", "1"}:
        where.append("active=TRUE")
    limit = max(1, min(500, int(params.get("limit") or 100)))
    rows = _rows("SELECT * FROM repuestos_compras_historial WHERE " + " AND ".join(where) +
                 " ORDER BY issue_date DESC NULLS LAST,remote_document_id DESC,remote_line_id LIMIT %s", values + [limit])
    return {"companyKey": "SEPID", "items": rows}
