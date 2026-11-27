"""Sincronización auditable del catálogo y las existencias legales SEPID."""
from collections import defaultdict
import datetime as dt
import json

from django.db import transaction
from django.utils import timezone

from . import repuestos_unidades
from .bejerman_sdk import BejermanSDKClient, build_stock_rows, first_value, records_from_response
from .repuestos_bejerman_reader import read_bejerman_rows
from .repuestos_stock import DEPOSITOS, decimal, execute, json_value, query, stock_lock


def code_key(value):
    # Nunca eliminar guiones, convertir a número ni perder ceros iniciales.
    return str(value if value is not None else '').strip().upper()


def truth(value):
    return str(value).strip().lower() in ('1', 'true', 's', 'si', 'sí', 'yes')


def fetch_catalog(reader=None):
    reader = reader or read_bejerman_rows
    # La clase del artículo define sus unidades: UM1 es la del stock y UM2, la segunda.
    articles = reader("""
        SELECT RTRIM(a.art_CodGen) AS codigo, RTRIM(a.art_CodEle1) AS elemento1,
               RTRIM(a.art_CodEle2) AS elemento2, RTRIM(a.art_CodEle3) AS elemento3,
               RTRIM(a.art_DescGen) AS nombre, RTRIM(a.artda1_Cod) AS rubro,
               RTRIM(a.artda2_Cod) AS subrubro, a.art_CtrlStock AS controla_stock,
               a.art_StockPart AS controla_partida, a.art_FactorConv AS factor_conversion,
               RTRIM(ISNULL(a.artcla_Cod,'')) AS clase, RTRIM(ISNULL(c.claume_Cod1,'')) AS um1,
               RTRIM(ISNULL(c.claume_Cod2,'')) AS um2
        FROM {database}.dbo.Articulos a
        LEFT JOIN {database}.dbo.ClasArt c ON c.cla_Cod=a.artcla_Cod
        ORDER BY a.art_CodGen,a.art_CodEle1,a.art_CodEle2,a.art_CodEle3
    """)
    subrubros = reader("""
        SELECT RTRIM(da2_Cod) AS codigo, RTRIM(da2_Desc) AS nombre
        FROM {database}.dbo.Defi2Art ORDER BY da2_Cod
    """)
    if not articles or not subrubros:
        raise ValueError('El catálogo o los subrubros llegaron vacíos; se conserva el maestro anterior.')
    return articles, subrubros


def sync_catalog(*, reader=None, dry_run=False, actor_user_id=None):
    articles, subrubros = fetch_catalog(reader)
    with stock_lock():
        return _publish_catalog(articles, subrubros, dry_run=dry_run, actor_user_id=actor_user_id)


def factor_conversion(value):
    """Factor UM1 -> UM2 del maestro; vacío o inválido queda sin dato."""
    try:
        factor = decimal(value) if value not in (None, '') else None
    except ValueError:
        return None
    return factor if factor is not None and factor > 0 else None


def clase_unidades(article):
    """(clase, unidad del stock, tiene segunda unidad) según la clase del artículo.

    Si la lectura no trajo la clase o su UM1, la unidad queda sin dato (None) para no pisar
    la que tiene la ficha, y la segunda unidad, desconocida."""
    clase = str(article.get('clase') or '').strip() or None
    um1 = str(article.get('um1') or '').strip()
    if not clase or not um1:
        return clase, None, None
    return clase, repuestos_unidades.desde_bejerman(um1), bool(str(article.get('um2') or '').strip())


def _publish_catalog(articles, subrubros, *, dry_run=False, actor_user_id=None):
    existing = query("SELECT cr.id,cr.codigo,cr.nombre,cr.bejerman_codigo,cr.stock_on_hand,"
                     "COALESCE(cr.tipo_articulo,'nuevo') AS tipo_articulo, "
                     "EXISTS (SELECT 1 FROM repuestos_cambios rc WHERE rc.repuesto_id=cr.id "
                     "AND rc.accion='alta_provisoria') AS alta_provisoria, "
                     "EXISTS (SELECT 1 FROM production_component_guards g WHERE g.repuesto_id=cr.id "
                     "AND g.order_id IS NOT NULL) AS produccion_en_revision "
                     "FROM catalogo_repuestos cr")
    local = defaultdict(list)
    for row in existing:
        for key in {code_key(row['bejerman_codigo']), code_key(row['codigo'])} - {''}:
            local[key].append(row)
    remote = defaultdict(list)
    for row in articles:
        if not row.get('codigo') or not row.get('nombre'):
            raise ValueError('Hay artículos incompletos en el maestro Bejerman.')
        remote[code_key(row['codigo'])].append(row)
    report = {'nuevos': [], 'vinculados': [], 'conflictos': [], 'subrubros': len(subrubros)}
    valid_subrubros = {str(row.get('codigo') or '').strip() for row in subrubros}
    changes = []
    for key, candidates in remote.items():
        matched = local.get(key, [])
        if not matched and not any(str(row.get('rubro') or '').strip() == '15' for row in candidates):
            continue
        if len(candidates) != 1 or len(matched) > 1 or any(
            str(candidates[0].get(field) or '').strip() for field in ('elemento1', 'elemento2', 'elemento3')
        ):
            report['conflictos'].append({'codigo': key, 'motivo': 'Código o variante ambiguos.'})
            continue
        official = candidates[0]
        row = matched[0] if matched else None
        if row and row.get('produccion_en_revision'):
            report['conflictos'].append({'codigo': key, 'motivo': 'Repuesto pendiente de conciliación de producción; se conserva el catálogo anterior.'})
            continue
        if row and row.get('tipo_articulo') == 'usado':
            # Los usados viven sólo en NEXORA: nunca se vinculan ni se duplican
            # con un alta, aunque su código coincida con un artículo de Bejerman.
            report['conflictos'].append({'codigo': key, 'motivo': 'El código pertenece a una ficha de repuesto usado.'})
            continue
        if row and row.get('alta_provisoria') and not row.get('bejerman_codigo'):
            report['conflictos'].append({'codigo': key, 'motivo': 'El código pertenece a una ficha provisoria; requiere vinculación explícita.'})
            continue
        if row and row.get('bejerman_codigo') and code_key(row['bejerman_codigo']) != key:
            report['conflictos'].append({'codigo': key, 'motivo': 'La ficha local ya está vinculada con otro artículo.'})
            continue
        subrubro = str(official.get('subrubro') or '').strip() or None
        if subrubro and subrubro not in valid_subrubros:
            report['conflictos'].append({'codigo': official['codigo'], 'motivo': 'Subrubro ausente del maestro.'})
            continue
        if row:
            report['vinculados'].append({'id': row['id'], 'codigo': row['codigo'],
                                        'bejerman_codigo': official['codigo']})
        else:
            report['nuevos'].append({'codigo': official['codigo'], 'nombre': official['nombre']})
        changes.append((row, official))
    if dry_run:
        return report
    with transaction.atomic():
        for subrubro in subrubros:
            code = str(subrubro.get('codigo') or '').strip()
            name = str(subrubro.get('nombre') or '').strip()
            if not code or not name:
                raise ValueError('Subrubro incompleto; no se publicó la sincronización.')
            execute("""
                INSERT INTO repuestos_subrubros(codigo,nombre,activo,fuente,sincronizado_at)
                VALUES (%s,%s,TRUE,'bejerman',NOW())
                ON CONFLICT(codigo) DO UPDATE SET nombre=EXCLUDED.nombre,activo=TRUE,
                 fuente='bejerman',sincronizado_at=NOW(),updated_at=NOW()
            """, [code, name])
        for row, official in changes:
            subrubro = str(official.get('subrubro') or '').strip() or None
            values = [str(official['codigo']).strip(), official['nombre'], truth(official['controla_stock']),
                      truth(official['controla_partida']), subrubro, factor_conversion(official.get('factor_conversion')),
                      *clase_unidades(official)]
            if row:
                execute("""UPDATE catalogo_repuestos SET bejerman_codigo=%s,bejerman_descripcion=%s,
                    bejerman_controla_stock=%s,bejerman_controla_partida=%s,subrubro_codigo=%s,
                    bejerman_factor_conversion=%s,bejerman_clase=%s,unidad_medida=COALESCE(%s,unidad_medida),
                    bejerman_tiene_um2=%s,updated_at=NOW() WHERE id=%s""", [*values, row['id']])
            else:
                execute("""INSERT INTO catalogo_repuestos
                    (codigo,nombre,bejerman_codigo,bejerman_descripcion,bejerman_controla_stock,
                     bejerman_controla_partida,subrubro_codigo,bejerman_factor_conversion,bejerman_clase,
                     unidad_medida,bejerman_tiene_um2,tipo_articulo)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,COALESCE(%s,'unidad'),%s,'nuevo')""",
                        [official['codigo'], official['nombre'], *values])
        execute("INSERT INTO repuestos_conciliaciones(tipo,detalle,created_by) VALUES ('catalogo',%s::jsonb,%s)",
                [json_value(report), actor_user_id])
        execute("UPDATE repuestos_sync_estado SET last_catalog_at=NOW(),last_report=%s::jsonb,"
                "last_error=NULL,updated_at=NOW() WHERE company_key='SEPID'", [json_value(report)])
    return report


def fetch_stock(client, deposit):
    response = client.obtener_stock_deposito(deposit)
    raw = response.get('DatosJSON')
    if isinstance(raw, str):
        try:
            from decimal import Decimal
            value = json.loads(raw, parse_float=Decimal)
        except (ValueError, TypeError) as exc:
            raise ValueError('El stock de Bejerman no contiene una lista JSON válida.') from exc
    else:
        value = raw
    if not isinstance(value, (list, dict)):
        raise ValueError('Lectura de stock incompleta; se conserva el saldo anterior.')
    if isinstance(value, list) and any(not isinstance(row, dict) for row in value):
        raise ValueError('La respuesta de stock contiene renglones inválidos; se conserva el saldo anterior.')
    response = {**response, 'DatosJSON': value}
    rows = build_stock_rows(response)
    records = records_from_response(response)
    if len(rows) != len(records) or any(not row.get('articleCode') or row.get('realQuantity') is None for row in rows):
        raise ValueError('La respuesta de stock contiene renglones sin código o cantidad.')
    for row in rows:
        # El mapper general usa float; el snapshot legal conserva el decimal crudo.
        raw_row = row.get('raw') or {}
        for target, aliases in (
            ('realQuantity', ('Art_RealUM1', 'ArtRealUM1', 'RealUM1', 'realQuantity', 'Stock')),
            ('committedQuantity', ('Art_CompUM1', 'ArtCompUM1', 'CompUM1', 'committedQuantity')),
            ('availableQuantity', ('Art_DispUM1', 'ArtDispUM1', 'DispUM1', 'availableQuantity')),
        ):
            source = first_value(raw_row, aliases)
            row[target] = decimal(source) if source is not None else None
    if any(row.get('depositCode') and row['depositCode'] != deposit for row in rows):
        raise ValueError('El stock devuelto corresponde a otro depósito.')
    return rows


def uncertain_stock_keys():
    keys = set()
    for operation in query("SELECT request_payload,response_payload FROM repuestos_presupuesto_operaciones "
                           "WHERE estado IN ('running','failed_review','blocked')"):
        documents = (operation.get('response_payload') or {}).get('documents') or {}
        for item in operation['request_payload'].get('items', []):
            doc = documents.get(item.get('deposito') or 'VAL') or {}
            if doc.get('status') in ('sending', 'uncertain'):
                keys.add((item.get('repuesto_id'), item.get('deposito') or 'VAL'))
    for row in query("""
        SELECT c.repuesto_id,o.deposit_code AS deposito
          FROM production_order_components c
          JOIN production_orders o ON o.id=c.order_id
         WHERE o.status IN ('confirmando','requiere_revision')
           AND COALESCE(c.controla_stock,TRUE)
        UNION
        SELECT g.repuesto_id,o.deposit_code AS deposito
          FROM production_component_guards g
          JOIN production_orders o ON o.id=g.order_id
         WHERE g.order_id IS NOT NULL
    """):
        keys.add((row['repuesto_id'], row['deposito']))
    return keys


def publish_stock(deposit_rows, *, skip_keys=None, only_ids=None):
    """Publicar solo lecturas completas; una ausencia válida del volcado es cero."""
    catalog = query("SELECT id,bejerman_codigo,stock_on_hand FROM catalogo_repuestos "
                    "WHERE bejerman_codigo IS NOT NULL AND bejerman_controla_stock IS TRUE "
                    "AND COALESCE(tipo_articulo,'nuevo')='nuevo'")
    skip_keys = uncertain_stock_keys() if skip_keys is None else skip_keys
    differences = []
    for deposit, rows in deposit_rows.items():
        grouped = defaultdict(list)
        for row in rows:
            grouped[code_key(row['articleCode'])].append(row)
        for article in catalog:
            rid = article['id']
            if (rid, deposit) in skip_keys or (only_ids is not None and rid not in only_ids):
                continue
            matching = grouped[code_key(article['bejerman_codigo'])]
            totals = [row for row in matching if not row.get('partida')]
            details = [row for row in matching if row.get('partida')]
            effective = totals if totals else details
            real = sum((decimal(row['realQuantity']) for row in effective), decimal(0))
            committed = sum((decimal(row.get('committedQuantity')) for row in effective), decimal(0))
            available = sum((decimal(row.get('availableQuantity')) if row.get('availableQuantity') is not None
                             else decimal(row['realQuantity']) - decimal(row.get('committedQuantity'))
                             for row in effective), decimal(0))
            previous = query("SELECT stock_real FROM repuestos_stock_bejerman WHERE repuesto_id=%s "
                             "AND deposito=%s AND partida=''", [rid, deposit], one=True)
            if not previous or decimal(previous['stock_real']) != real:
                differences.append({'repuesto_id': rid, 'codigo': article['bejerman_codigo'], 'deposito': deposit,
                                    'antes': previous['stock_real'] if previous else None, 'despues': real,
                                    'saldo_local_anterior': article['stock_on_hand'] if not previous else None})
            execute('DELETE FROM repuestos_stock_bejerman WHERE repuesto_id=%s AND deposito=%s', [rid, deposit])
            entries = [('', real, committed, available, matching)]
            parts = defaultdict(list)
            for detail in details:
                parts[detail['partida']].append(detail)
            for partida, lines in parts.items():
                qty = sum((decimal(line['realQuantity']) for line in lines), decimal(0))
                comp = sum((decimal(line.get('committedQuantity')) for line in lines), decimal(0))
                disp = sum((decimal(line.get('availableQuantity')) if line.get('availableQuantity') is not None
                            else decimal(line['realQuantity']) - decimal(line.get('committedQuantity'))
                            for line in lines), decimal(0))
                entries.append((partida, qty, comp, disp, lines))
            for partida, qty, comp, disp, evidence in entries:
                execute("""INSERT INTO repuestos_stock_bejerman
                    (repuesto_id,deposito,partida,stock_real,stock_comprometido,stock_disponible,evidencia)
                    VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                        [rid, deposit, partida, qty, comp, disp, json_value(evidence)])
    # El campo legacy conserva el saldo legal confirmado, nunca una resta local.
    execute("""UPDATE catalogo_repuestos cr SET stock_on_hand=s.cantidad,updated_at=NOW()
        FROM (SELECT repuesto_id,SUM(stock_real) AS cantidad FROM repuestos_stock_bejerman
              WHERE partida='' GROUP BY repuesto_id HAVING COUNT(*)=2) s
        WHERE cr.id=s.repuesto_id AND cr.stock_on_hand IS DISTINCT FROM s.cantidad""")
    if differences:
        execute("INSERT INTO repuestos_conciliaciones(tipo,detalle) VALUES ('stock',%s::jsonb)", [json_value(differences)])
    return differences


def sync_stock(*, client=None):
    if client is None:
        from .repuestos_bejerman_reader import validate_repuestos_environment
        validate_repuestos_environment()
        client = BejermanSDKClient(company_key='SEPID', allow_system_credentials=True)
    with stock_lock():
        readings = {deposit: fetch_stock(client, deposit) for deposit in DEPOSITOS}
        with transaction.atomic():
            report = publish_stock(readings)
            execute("UPDATE repuestos_sync_estado SET last_stock_at=NOW(),last_error=NULL,updated_at=NOW() "
                    "WHERE company_key='SEPID'")
    return report


def _lot_date(value):
    text = str(value or '').strip()[:10]
    if not text:
        return None
    try:
        return dt.date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError('Bejerman devolvió una fecha de partida inválida; se conservan las fechas anteriores.') from exc


def sync_partidas(*, reader=None):
    """Fecha de cada lote con saldo en VAL y SAR (StockPar.stp_FechVtoIng).

    Bejerman guarda una sola fecha por partida: el vencimiento, o la fecha de
    ingreso cuando no se cargó vencimiento. Sirve para usar primero los lotes
    más viejos. Es una lectura completa: si falla, se conservan las anteriores.
    """
    reader = reader or read_bejerman_rows
    catalog = query("SELECT id,bejerman_codigo FROM catalogo_repuestos WHERE bejerman_codigo IS NOT NULL "
                    "AND bejerman_controla_partida IS TRUE AND COALESCE(tipo_articulo,'nuevo')='nuevo'")
    by_code = {code_key(row['bejerman_codigo']): row['id'] for row in catalog if code_key(row['bejerman_codigo'])}
    entries = {}
    if by_code:
        codes = ','.join("N'" + code.replace("'", "''") + "'" for code in sorted(by_code))
        rows = reader("""
            SELECT RTRIM(stpart_CodGen) AS codigo, RTRIM(stpdep_Cod) AS deposito,
                   RTRIM(stp_Partida) AS partida, CONVERT(varchar(10), stp_FechVtoIng, 23) AS fecha
              FROM {database}.dbo.StockPar
             WHERE RTRIM(stpdep_Cod) IN ('VAL','SAR') AND stp_CantUM1<>0
               AND RTRIM(stpart_CodEle1)='' AND RTRIM(stpart_CodEle2)='' AND RTRIM(stpart_CodEle3)=''
               AND UPPER(RTRIM(stpart_CodGen)) IN (__CODES__)
        """.replace('__CODES__', codes))
        if not isinstance(rows, list):
            raise ValueError('La lectura de partidas llegó incompleta; se conservan las fechas anteriores.')
        for row in rows:
            rid = by_code.get(code_key(row.get('codigo')))
            deposit = code_key(row.get('deposito'))
            partida = str(row.get('partida') or '').strip()
            if not rid or deposit not in DEPOSITOS or not partida:
                raise ValueError('La lectura de partidas contiene renglones incompletos; se conservan las fechas anteriores.')
            entries[(rid, deposit, partida)] = _lot_date(row.get('fecha'))
    payload = [{'repuesto_id': rid, 'deposito': deposit, 'partida': partida,
                'fecha': fecha.isoformat() if fecha else None}
               for (rid, deposit, partida), fecha in sorted(entries.items())]
    with transaction.atomic():
        execute('DELETE FROM repuestos_partidas_bejerman')
        if payload:
            execute("""INSERT INTO repuestos_partidas_bejerman(repuesto_id,deposito,partida,fecha_vto_ingreso)
                SELECT x.repuesto_id,x.deposito,x.partida,x.fecha
                  FROM jsonb_to_recordset(%s::jsonb) AS x(repuesto_id integer,deposito text,partida text,fecha date)""",
                    [json_value(payload)])
        execute("UPDATE repuestos_sync_estado SET last_partidas_at=NOW(),updated_at=NOW() WHERE company_key='SEPID'")
    return {'partidas': len(payload), 'con_fecha': sum(1 for row in payload if row['fecha'])}
