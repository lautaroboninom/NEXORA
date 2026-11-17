"""Equipos propios en el taller o en la estantería cuyo stock de Bejerman no está en el depósito de su ubicación.

Regla del usuario (16/10/2026): los equipos propios no se liberan; la ubicación decide el depósito
(`constants.LOCATION_BEJERMAN_DEPOSITS`: Taller -> STR, Sarmiento -> SAR, Estantería de Alquiler -> STL) y el
cambio de ubicación a la estantería es el que hace el movimiento STR -> STL.

A) 48 equipos propios (MG) en la Estantería de Alquiler con la unidad en STR: se encola el mismo traslado que
   dispara el cambio de ubicación (`enqueue_location_transfer_for_ingreso`, origen estricto: si Bejerman no
   confirma la unidad en STR, el worker bloquea el trabajo sin emitir nada). Quedan afuera los marcados como
   alquilados (24920, 29590) y los cambios de equipo. El MG 6155 (H2120222277) tiene dos OS abiertas
   (27584 y 28010): se traslada una sola vez, con la 28010.
B) 29236 (n568930, Estantería) y 29270 (MZJ2P00096 / MG 7332, Taller): la limpieza de ENT fantasma del
   15/09 (SAL SPST1 93889498 y 97389774) les sacó la única unidad. ENT en el depósito de su ubicación.

Correr dentro del contenedor de producción:
    docker exec -i nexora-api python manage.py shell < regularizar_stock_ubicacion_20261016.py
Por defecto es una prueba; APPLY=1 encola los traslados y emite los ENT. Cada caso exige su stock exacto.
"""
import os

from django.db import connection

from service.bejerman_stock_corrections import (
    _group_stock,
    _stock_rows_for_serial,
    build_stock_correction_sal_payload,
)
from service.bejerman_sync import (
    BejermanSDKClient,
    enqueue_location_transfer_for_ingreso,
    validate_bejerman_config,
)

APPLY = os.environ.get("APPLY") == "1"

TRASLADOS_STL = [
    26953, 26970, 27356, 27358, 27359, 27363, 27558, 27572, 27575, 27585, 27586, 27595, 27768, 27775, 27796,
    27797, 27812, 27828, 27829, 27836, 27840, 27846, 27847, 27851, 27854, 27857, 27859, 28015, 28016, 28107,
    28376, 28391, 28835, 28836, 28837, 28838, 28840, 28842, 28852, 28882, 28888, 29059, 29090, 29388, 29611,
    29790, 29821, 28010,
]
# OS, partida, artículo, depósito de la ubicación, SAL del 15/09 que la vació
REPOSICIONES = [
    (29236, "n568930", "1115007", "STL", "93889498"),
    (29270, "MZJ2P00096", "1112004", "STR", "97389774"),
]


def stock(client, serial):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", serial), serial))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) != 0)


def contexto(ingreso_id):
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT i.estado::text, COALESCE(l.nombre, ''), COALESCE(d.numero_serie, ''), COALESCE(d.numero_interno, ''),
                   COALESCE(i.alquilado, FALSE), COALESCE(i.resolucion, ''),
                   (SELECT count(*) FROM bejerman_sync_jobs j WHERE j.ingreso_id = i.id
                       AND j.sync_type = 'stock_location_transfer' AND j.status IN ('pending', 'running'))
              FROM ingresos i JOIN devices d ON d.id = i.device_id LEFT JOIN locations l ON l.id = i.ubicacion_id
             WHERE i.id = %s
            """,
            [ingreso_id],
        )
        row = cur.fetchone()
    keys = ("estado", "ubicacion", "serie", "mg", "alquilado", "resolucion", "traslados_en_curso")
    return dict(zip(keys, row)) if row else {}


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", "APLICAR" if APPLY else "PRUEBA (no escribe)")

resumen = {"encolados": 0, "repuestos": 0, "salteados": 0}
print(f"\n== A) Traslados STR -> STL ({len(TRASLADOS_STL)})")
for ingreso_id in TRASLADOS_STL:
    ctx = contexto(ingreso_id)
    actual = stock(client, ctx.get("serie"))
    ok = (
        "alquiler" in ctx.get("ubicacion", "").lower()
        and not ctx.get("alquilado")
        and ctx.get("resolucion") != "cambio"
        and not ctx.get("traslados_en_curso")
        and len(actual) == 1 and actual[0][1] == "STR" and actual[0][2] == 1.0
    )
    print(f"   OS {ingreso_id} {ctx.get('mg')} {ctx.get('serie')} | {ctx.get('ubicacion')} | stock {actual} -> {'OK' if ok else 'SALTEADO'}")
    if not ok:
        resumen["salteados"] += 1
        continue
    if APPLY:
        job = enqueue_location_transfer_for_ingreso(
            ingreso_id,
            source_deposit="STR",
            target_deposit="STL",
            source_location="Taller",
            target_location="Estantería de Alquiler",
        )
        print(f"      job {job.get('id')} {job.get('status')}")
    resumen["encolados"] += 1

print("\n== B) Reposición de lo que sacó la limpieza del 15/09")
for ingreso_id, serial, articulo, deposito, sal in REPOSICIONES:
    ctx = contexto(ingreso_id)
    actual = stock(client, serial)
    ok = not actual and ctx.get("serie") == serial and ctx.get("resolucion") != "cambio"
    print(f"   OS {ingreso_id} {serial} art {articulo} -> {deposito} | {ctx.get('estado')} en {ctx.get('ubicacion')} | stock {actual} -> {'OK' if ok else 'SALTEADO'}")
    if not ok:
        resumen["salteados"] += 1
        continue
    payload = build_stock_correction_sal_payload(
        numero_serie=serial, articulo=articulo, deposito=deposito, cantidad=1, run_id="REPO20261016", sequence=1
    )
    payload[0]["Comprobante_Tipo"] = "ENT"
    payload[0]["Comprobante_CantidadUM1"] = 1
    payload[0]["Comprobante_CantidadUM2"] = 1
    payload[0]["Comprobante_IdOrigen"] = f"NEXORA-REPO-{deposito}-OS{ingreso_id}-SAL{sal}"[:50]
    print("      ENT", deposito, payload[0]["Comprobante_Numero"], payload[0]["Comprobante_IdOrigen"])
    if APPLY:
        print("      respuesta:", str(client.ingresar_lista_comprobantes_json(payload))[:60])
        print("      stock después:", stock(client, serial))
    resumen["repuestos"] += 1

print("\nRESUMEN:", resumen)
