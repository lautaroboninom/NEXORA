"""Simulacros de lo hecho el 15/10/2026 con las entregas sin RSS, contra la empresa de PRUEBA (SBDPSEP).

A) La limpieza de STC: corre el script real `stock_stc_entregas_sin_rss_20261015.py` con casos de
   simulacro en lugar de las partidas de producción (SAL de STC, CPAP + humidificador, transferencia
   STC -> STR y sus dos guardas: OS abierta y stock distinto del esperado).
B) El corte de la entrega manual (`entrega_rss_gate` + `EntregarIngresoView`): POST real a la vista con
   un JWT de un admin de dev, y un RSS real emitido en SBDPSEP con el mismo constructor que usa la
   Orden de Entrega (`build_delivery_remito_comprobante`).

Todo lo que se escribe en la base de NEXORA de dev va dentro de una transacción que se revierte al
final. Lo de Bejerman queda en SBDPSEP (empresa de prueba). Aborta si el WSDL no es el de prueba o si
la búsqueda por SQL no apunta a SBDPSEP.

Cómo correrlo (desde la raíz del repo, con el stack de dev levantado):
    tar -cf - --exclude=__pycache__ -C api manage.py app service | docker exec -i nexora-dev-api-1 \
        sh -c 'rm -rf /tmp/nxentrega && mkdir -p /tmp/nxentrega && tar -xf - -C /tmp/nxentrega'
    docker cp scripts/ops/stock_stc_entregas_sin_rss_20261015.py nexora-dev-api-1:/tmp/nxentrega/
    docker cp scripts/ops/simulacros_entrega_rss_sbdpsep.py nexora-dev-api-1:/tmp/nxentrega/simulacros.py
    docker exec -e BEJERMAN_SQL_DATABASE_SEPID=SBDPSEP -w /tmp/nxentrega nexora-dev-api-1 \
        sh -c 'python manage.py shell < simulacros.py'
Después verificar por SQL en SBDPSEP (scripts/samtronic_sql.py) las partidas NXENT-* y borrar /tmp/nxentrega.
"""
import json
import os
import time
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from service.auth import User, issue_token
from service.bejerman_delivery import _bejerman_sql_database_for_company
from service.bejerman_sdk import BejermanSDKClient as ClienteReal
from service.bejerman_sdk import (
    build_delivery_remito_comprobante,
    delivery_remito_config,
    is_ok_response,
    parse_remito_response,
    resolve_customer_document_fields,
)
from service.bejerman_stock_corrections import _group_stock, _stock_rows_for_serial
from service.bejerman_sync import BejermanSDKClient as ClienteSync
from service.views.ingresos_views import EntregarIngresoView

if "WS-TEST" not in settings.BEJERMAN_WSDL_URL.upper():
    raise SystemExit("ABORTADO: el WSDL no es el SDK de prueba")
if _bejerman_sql_database_for_company("SEPID") != "SBDPSEP":
    raise SystemExit("ABORTADO: la búsqueda de RSS por SQL no apunta a SBDPSEP (BEJERMAN_SQL_DATABASE_SEPID)")
print("WSDL:", settings.BEJERMAN_WSDL_URL, "| SQL:", _bejerman_sql_database_for_company("SEPID"))

TS = time.strftime("%H%M%S")
HOY = timezone.localdate().isoformat()
POLIGRAFO = "1110001"
CPAP, HUMIDIFICADOR = "1105013", "1111009"
CLIENTE_DEV = 1906  # «Cliente Bejerman» de la base de dev: equipo de cliente, no MG
ADMIN_DEV = 4
_mov = [0]
resultados = []


class _Revertir(Exception):
    pass


def cliente():
    return ClienteReal(company_key="SEPID", allow_system_credentials=True)


def partida(n):
    return f"NXENT-{TS}-{n}"


def stock(serial):
    # El cliente de bejerman_sync, el mismo que usa el script de corrección para leer el stock.
    lector = ClienteSync(company_key="SEPID", allow_system_credentials=True)
    grupos = _group_stock(_stock_rows_for_serial(lector.stock_by_deposit_partida("", serial), serial))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in grupos if float(g["cantidad"]) > 0)


def mov_stock(tipo, part, articulo, deposito, cantidad):
    """Condición previa: ENT/SAL por el circuito STOCK, como el arnés de RIS."""
    _mov[0] += 1
    numero = f"96{int(TS) % 10000:04d}{_mov[0]:02d}"
    item = {
        "Comprobante_FechaEmision": HOY,
        "Comprobante_Tipo": tipo,
        "Comprobante_Letra": "",
        "Comprobante_PtoVenta": "",
        "Comprobante_Numero": numero,
        "Comprobante_Art_CodGen": articulo,
        "Comprobante_ArtPartida": part,
        "Comprobante_DescArticulo": f"SIMULACRO {part}"[:50],
        "Comprobante_ArtCodTipo": "1",
        "Comprobante_ArtDeposito": deposito,
        "Comprobante_CantidadUM1": cantidad,
        "Comprobante_CantidadUM2": cantidad,
        "Comprobante_PrecioTotalMonLocal": 0,
        "Comprobante_IdOrigen": f"NXENT-PRE-{numero}-{part}"[:50],
    }
    respuesta = cliente().ingresar_lista_comprobantes_stock_json([item], numera_flex="N")
    if not is_ok_response(respuesta):
        raise RuntimeError(f"precondición {tipo} {part} {articulo} {deposito}: {respuesta}")


def sembrar_os(serial, *, estado, numero_interno="", remito_ingreso="", motivo="reparación", tipo="Polígrafo"):
    with connection.cursor() as cur:
        cur.execute(
            """
            INSERT INTO devices (customer_id, numero_serie, numero_interno, tipo_equipo)
            VALUES (%s, %s, NULLIF(%s, ''), %s) RETURNING id
            """,
            [CLIENTE_DEV, serial, numero_interno, tipo],
        )
        device_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO ingresos (device_id, estado, motivo, fecha_ingreso, remito_ingreso, resolucion,
                                  presupuesto_estado, empresa_bejerman, empresa_facturar)
            VALUES (%s, %s::ticket_state, %s::motivo_ingreso, now(), NULLIF(%s, ''), 'reparado',
                    'no_aplica'::quote_estado, 'SEPID', 'SEPID')
            RETURNING id
            """,
            [device_id, estado, motivo, remito_ingreso],
        )
        return device_id, cur.fetchone()[0]


def fila(sql, params):
    with connection.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        return dict(zip([c[0] for c in cur.description], row)) if row else {}


def registrar(nombre, esperado, ok, detalle):
    marca = "OK " if ok else "FALLA"
    print(f"\n[{marca}] {nombre}\n    esperado: {esperado}\n    obtenido: {detalle}")
    resultados.append({"escenario": nombre, "ok": bool(ok), "detalle": detalle})


# ---------------------------------------------------------------------------------------------
# A) La limpieza de STC con el script real
# ---------------------------------------------------------------------------------------------
def parte_a():
    pa1, pa2, pa3, pa4, pa5 = (partida(f"A{n}") for n in range(1, 6))
    mov_stock("ENT", pa1, POLIGRAFO, "STC", 1)  # fantasma de una OS entregada
    mov_stock("ENT", pa2, POLIGRAFO, "STC", 1)  # STC con la OS todavía liberada
    mov_stock("ENT", pa3, POLIGRAFO, "STC", 1)  # STC + STR: no coincide con lo esperado
    mov_stock("ENT", pa3, POLIGRAFO, "STR", 1)
    mov_stock("ENT", pa4, CPAP, "STC", 1)  # CPAP + humidificador con la misma partida
    mov_stock("ENT", pa4, HUMIDIFICADOR, "STC", 1)
    mov_stock("ENT", pa5, POLIGRAFO, "STC", 1)  # mal ubicado: la OS sigue en taller

    _, os1 = sembrar_os(pa1, estado="entregado")
    _, os2 = sembrar_os(pa2, estado="liberado")
    _, os3 = sembrar_os(pa3, estado="entregado")
    _, os4 = sembrar_os(pa4, estado="entregado", tipo="Auto CPAP")
    _, os5 = sembrar_os(pa5, estado="ingresado")

    fuente = Path("stock_stc_entregas_sin_rss_20261015.py").read_text(encoding="utf-8")
    corte = fuente.index("\nvalidate_bejerman_config()\n")
    ns = {"__name__": "simulacro_stc"}
    exec(compile(fuente[:corte], "stock_stc_entregas_sin_rss_20261015.py", "exec"), ns)
    ns["APPLY"] = True
    ns["RUN_ID"] = f"SIM{TS}"
    ns["CASOS"] = [
        (os1, pa1, [POLIGRAFO], [(POLIGRAFO, "STC", 1.0)]),
        (os2, pa2, [POLIGRAFO], [(POLIGRAFO, "STC", 1.0)]),
        (os3, pa3, [POLIGRAFO], [(POLIGRAFO, "STC", 1.0)]),
        (os4, pa4, [CPAP, HUMIDIFICADOR], [(CPAP, "STC", 1.0), (HUMIDIFICADOR, "STC", 1.0)]),
    ]
    ns["TRANSFERIR"] = (os5, pa5, POLIGRAFO, [(POLIGRAFO, "STC", 1.0)])
    print("\n----- salida del script real -----")
    exec(compile(fuente[corte:], "stock_stc_entregas_sin_rss_20261015.py", "exec"), ns)
    print("----- fin del script real -----")

    casos = [
        ("A1 fantasma de OS entregada", "sale de STC; sin stock", pa1, []),
        ("A2 OS todavía liberada (guarda)", "SALTEADO; STC=1 intacto", pa2, [(POLIGRAFO, "STC", 1.0)]),
        ("A3 stock distinto del esperado (guarda)", "SALTEADO; STC=1 y STR=1 intactos", pa3,
         [(POLIGRAFO, "STC", 1.0), (POLIGRAFO, "STR", 1.0)]),
        ("A4 CPAP + humidificador", "salen los dos artículos de STC", pa4, []),
        ("A5 transferencia STC -> STR", "STR=1, STC=0", pa5, [(POLIGRAFO, "STR", 1.0)]),
    ]
    for nombre, esperado, part, final in casos:
        real = stock(part)
        registrar(nombre, esperado, real == sorted(final), {"partida": part, "stock": real})


# ---------------------------------------------------------------------------------------------
# B) El corte de la entrega manual, por la vista real
# ---------------------------------------------------------------------------------------------
TOKEN = None


def entregar(ingreso_id, remito, **extra):
    factory = APIRequestFactory()
    request = factory.post(
        f"/api/ingresos/{ingreso_id}/entregar/",
        {"remito_salida": remito, **extra},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
    )
    response = EntregarIngresoView.as_view()(request, ingreso_id=ingreso_id)
    return response.status_code, getattr(response, "data", None)


def estado_os(ingreso_id):
    return fila(
        """
        SELECT i.estado::text AS estado, i.remito_salida,
               (SELECT count(*) FROM ingreso_events e WHERE e.ticket_id = i.id AND e.a_estado = 'entregado') AS eventos,
               (SELECT count(*) FROM bejerman_sync_jobs j WHERE j.ingreso_id = i.id) AS jobs
          FROM ingresos i WHERE i.id = %s
        """,
        [ingreso_id],
    )


def emitir_rss(part, articulo, ingreso_id):
    """RSS real en SBDPSEP con el constructor de la Orden de Entrega."""
    client = cliente()
    customer_fields = resolve_customer_document_fields(client, "DIA")
    request = {
        "groupId": f"SIMRSS-{TS}",
        "companyKey": "SEPID",
        "issueDate": HOY,
        "customerCode": "DIA",
        "customerName": "DIAGNOSTIC MEDIC S.A.",
        "sellerCode": "ADM",
        "paymentTermCode": "30",
        "orders": [
            {
                "orderNumber": f"OES-SIM-{TS}",
                "deliveryType": "service_release",
                "ingresoId": ingreso_id,
                "serviceResolution": "reparado",
                "items": [
                    {
                        "articleCode": articulo,
                        "articleName": "Polígrafo (simulacro)",
                        "description": "Polígrafo (simulacro)",
                        "quantity": 1,
                        "unitPrice": 0,
                        "partida": part,
                        "stockDepositCode": "STC",
                        "ingresoId": ingreso_id,
                    }
                ],
            }
        ],
    }
    perfil = {"type": "RSS", "operation": "REP", "deposit": "STC", "pointOfSale": "00004", "companyKey": "SEPID"}
    built = build_delivery_remito_comprobante(
        request, delivery_remito_config(perfil), customer_fields, {articulo: {"salesVatType": "1", "salesVatRate": 21}}
    )
    respuesta = client.ingresar_comprobante_ventas_json(
        built["comprobante"], circuito="VENTAS", operacion="IngresarComprobanteJSON", numera_flex="S", emite_reg="E"
    )
    if not is_ok_response(respuesta):
        raise RuntimeError(f"no se pudo emitir el RSS de simulacro: {respuesta}")
    return parse_remito_response(respuesta).get("remitoNumber")


def parte_b():
    global TOKEN
    TOKEN = issue_token(User.objects.get(id=ADMIN_DEV))
    pb1, pb2, pb3, pb4, pb5 = (partida(f"B{n}") for n in range(1, 6))
    mov_stock("ENT", pb1, POLIGRAFO, "STC", 1)

    # B1: el número de la OS como remito (el caso N5161791 / OS 29353).
    _, os1 = sembrar_os(pb1, estado="liberado", remito_ingreso="RIS R 00004-00009999")
    with connection.cursor() as cur:
        cur.execute(
            """
            INSERT INTO delivery_orders (id, order_number, delivery_type, status, customer_name)
            VALUES (%s, %s, 'service_release', 'armado_pendiente_entrega', 'Cliente Bejerman')
            """,
            [f"dosim-{TS}", f"OS-SIM{TS}"],
        )
        cur.execute(
            "INSERT INTO delivery_order_items (id, order_id, ingreso_id, description) VALUES (%s, %s, %s, 'simulacro')",
            [f"doisim-{TS}", f"dosim-{TS}", os1],
        )
    codigo, data = entregar(os1, str(os1))
    despues = estado_os(os1)
    registrar(
        "B1 número de OS como remito",
        "409 ENTREGA_RSS_INVALIDO, con la orden agrupada en el mensaje; la OS sigue liberada y STC=1",
        codigo == 409 and (data or {}).get("code") == "ENTREGA_RSS_INVALIDO"
        and f"OS-SIM{TS}" in (data or {}).get("detail", "")
        and despues["estado"] == "liberado" and despues["eventos"] == 0 and despues["jobs"] == 0
        and stock(pb1) == [(POLIGRAFO, "STC", 1.0)],
        {"http": codigo, "data": data, "os": despues, "stock": stock(pb1)},
    )

    # B2: remito de papel que Bejerman no tiene para esa partida (el caso OS 29589).
    codigo, data = entregar(os1, "0001-00026386")
    registrar(
        "B2 remito de papel no registrado",
        "409 ENTREGA_RSS_INVALIDO; la OS sigue liberada",
        codigo == 409 and (data or {}).get("code") == "ENTREGA_RSS_INVALIDO" and estado_os(os1)["estado"] == "liberado",
        {"http": codigo, "data": data},
    )

    # B3: RSS real emitido en SBDPSEP; se carga escrito corto y se guarda como lo tiene Bejerman.
    remito = emitir_rss(pb1, POLIGRAFO, os1)
    punto, numero = remito.split()[-1].split("-")
    corto = f"{int(punto)}-{numero}"  # sin tipo, sin letra y con el punto sin ceros
    codigo, data = entregar(os1, corto)
    despues = estado_os(os1)
    registrar(
        "B3 RSS real de Bejerman, tipeado corto",
        f"200; estado entregado; remito_salida = {remito}; STC=0 por el RSS",
        codigo == 200 and despues["estado"] == "entregado" and despues["remito_salida"] == remito
        and despues["eventos"] == 1 and stock(pb1) == [],
        {"http": codigo, "rss": remito, "tipeado": corto, "os": despues, "stock": stock(pb1)},
    )

    # B4: repetir la entrega de la OS ya entregada (lo que hace test_entrega_cliente_encola...).
    codigo, data = entregar(os1, "RSS-0001")
    registrar("B4 reenvío sobre OS ya entregada", "200 (idempotente)", codigo == 200, {"http": codigo, "data": data})

    # B5: Bejerman no contesta la búsqueda (falla inyectada en el canal SQL).
    mov_stock("ENT", pb2, POLIGRAFO, "STC", 1)
    _, os2 = sembrar_os(pb2, estado="liberado", remito_ingreso="RIS R 00004-00009998")

    def sql_caido(sql, *, timeout_seconds=35, company_key=None, outcome=None):
        if outcome is not None:
            outcome.update({"status": "connection_failed"})
        return []

    with patch("service.bejerman_delivery._remote_bejerman_sql_csv", side_effect=sql_caido):
        codigo, data = entregar(os2, "RSS R 00004-00001234")
    registrar(
        "B5 Bejerman no responde",
        "409 ENTREGA_RSS_NO_VERIFICABLE (no 503); la OS sigue liberada",
        codigo == 409 and (data or {}).get("code") == "ENTREGA_RSS_NO_VERIFICABLE" and estado_os(os2)["estado"] == "liberado",
        {"http": codigo, "data": data},
    )

    # B6: OS que nunca entró a Bejerman (sin RIS ni transferencias): cierra con lo que sea.
    _, os3 = sembrar_os(pb3, estado="reparado")
    codigo, data = entregar(os3, "12345")
    registrar(
        "B6 OS sin rastro en Bejerman", "200, sin consultar Bejerman", codigo == 200 and estado_os(os3)["estado"] == "entregado",
        {"http": codigo, "data": data},
    )

    # B7: venta con RT sobre una OS con rastro: el corte no aplica (el RT ya movió el stock).
    _, os4 = sembrar_os(pb4, estado="liberado", remito_ingreso="RIS R 00004-00009997")
    codigo, data = entregar(os4, "RT R 00004-00001234", venta=True)
    registrar(
        "B7 venta con RT", "200 y vendido_entregado: el corte no aplica",
        codigo == 200 and estado_os(os4)["estado"] == "vendido_entregado", {"http": codigo, "data": data},
    )

    # B8: equipo propio (MG) que vuelve al alquiler con RTN: el corte no aplica.
    _, os5 = sembrar_os(pb5, estado="liberado", numero_interno="MG 9971", remito_ingreso="RIS R 00004-00009996")
    codigo, data = entregar(os5, "RTN R 00004-00001234")
    registrar(
        "B8 MG al alquiler con RTN", "200 y alquilado: el corte no aplica",
        codigo == 200 and estado_os(os5)["estado"] == "alquilado", {"http": codigo, "data": data},
    )
    return [pb1, pb2]


partidas_b = []
try:
    with transaction.atomic():
        for nombre, parte in (("A", parte_a), ("B", parte_b)):
            try:
                with transaction.atomic():  # savepoint: un error de base en una parte no aborta la otra
                    salida = parte()
                if nombre == "B":
                    partidas_b = salida
            except Exception as exc:  # que una parte rota no tape a la otra
                import traceback

                traceback.print_exc()
                registrar(f"PARTE {nombre}", "sin errores", False, f"{type(exc).__name__}: {str(exc)[:300]}")
        raise _Revertir()
except _Revertir:
    print("\nBase de NEXORA de dev: transacción revertida (no quedó nada sembrado).")

ok = sum(1 for r in resultados if r["ok"])
print(f"\nRESULTADO: {ok}/{len(resultados)} OK  | partidas en SBDPSEP: NXENT-{TS}-*")
print("RESUMEN_JSON " + json.dumps(resultados, ensure_ascii=False, default=str))
