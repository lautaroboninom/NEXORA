"""Bejerman: stock de la hoja manuscrita del 20/10/2026 ("equipos que ya salieron entregados o alquilados").

Complementa sql/ops/regularizar_hoja_entregados_20261020_aplicar.sql: correr DESPUÉS de ese script.

1) Cinco equipos de cliente entregados en 2025 sin RSS siguen con una unidad en STC: la cargó el ENT del
   08/06/2026 numerado con la OS (backfill de liberados), después de la entrega real. Se saca con una SAL de
   STC cuyo IdOrigen cita el comprobante de la entrega. Mismo circuito que la limpieza del 15/10/2026
   (stock_stc_entregas_sin_rss_20261015.py).
2) Konsung KSOC-5 de URBANI (OS 28127, abierta en el taller): la unidad de STR quedó en la partida mal
   tipeada MC2200040014 (ENT del 02/07/2026). NEXORA ya tiene la serie real, MC22040040014: la unidad pasa a
   la partida real (ENT STR primero, SAL STR después).

Correr dentro del contenedor de producción (dev escribe en SBDPSEP):
    docker exec -i nexora-api python manage.py shell < regularizar_hoja_entregados_bejerman_20261020.py
Por defecto es una prueba: muestra el stock y lo que emitiría, sin escribir.
APPLY=1 emite. REVERTIR=1 (con APPLY=1) emite los movimientos inversos; correrlo DESPUÉS de
sql/ops/regularizar_hoja_entregados_20261020_revertir.sql, que devuelve la serie vieja al Konsung.
Cada partida exige su stock exacto antes y, para las entregas, que no quede ninguna OS abierta con esa serie.
"""
import os
import time

from django.db import connection

from service.bejerman_stock_corrections import (
    _group_stock,
    _stock_rows_for_serial,
    build_stock_correction_sal_payload,
)
from service.bejerman_sync import BejermanSDKClient, validate_bejerman_config

APPLY = os.environ.get("APPLY") == "1"
REVERTIR = os.environ.get("REVERTIR") == "1"
RUN_ID = "HOJA20261020R" if REVERTIR else "HOJA20261020"
ESTADOS_CERRADOS = ("entregado", "alquilado", "baja", "vendido_entregado")

# OS, partida, artículo, comprobante de la entrega (para el IdOrigen)
ENTREGAS = [
    (28075, "MZJ5S121242", "1115003", "RT25226"),
    (28229, "N5136762", "1115007", "FC7944"),
    (28200, "N5136761", "1115007", "FC8126"),
    (28399, "N5136792", "1115007", "FC8126"),
    (28400, "BUB0115490288", "1115007", "FC8126"),
]
# OS abierta, partida mal tipeada, partida real, artículo
PARTIDA = (28127, "MC2200040014", "MC22040040014", "1115001")


def stock(client, serial):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", serial), serial))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) > 0)


def os_abiertas(serial):
    """OS de cualquier ficha con esa serie (normalizada como el índice único) que no estén cerradas."""
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT i.id, i.estado
              FROM ingresos i JOIN devices d ON d.id = i.device_id
             WHERE UPPER(REPLACE(REPLACE(d.numero_serie, ' ', ''), '-', ''))
                   IN (UPPER(REPLACE(REPLACE(%s, ' ', ''), '-', '')),
                       'N' || UPPER(REPLACE(REPLACE(%s, ' ', ''), '-', '')))
               AND i.estado::text <> ALL(%s)
             ORDER BY i.id
            """,
            [serial, serial, list(ESTADOS_CERRADOS)],
        )
        return [(row[0], row[1]) for row in cur.fetchall()]


def serie_de_la_os(ingreso_id):
    with connection.cursor() as cur:
        cur.execute(
            "SELECT d.numero_serie, i.estado::text FROM ingresos i JOIN devices d ON d.id = i.device_id WHERE i.id = %s",
            [ingreso_id],
        )
        return cur.fetchone()


def movimiento(serial, art, deposito, tipo, cantidad, origen, seq):
    payload = build_stock_correction_sal_payload(
        numero_serie=serial, articulo=art, deposito=deposito, cantidad=1, run_id=RUN_ID, sequence=seq
    )
    payload[0]["Comprobante_Tipo"] = tipo
    payload[0]["Comprobante_CantidadUM1"] = cantidad
    payload[0]["Comprobante_CantidadUM2"] = cantidad
    payload[0]["Comprobante_IdOrigen"] = origen[:50]
    return payload


def emitir(client, payload):
    item = payload[0]
    print("  ", item["Comprobante_Tipo"], item["Comprobante_ArtDeposito"], item["Comprobante_Art_CodGen"],
          item["Comprobante_ArtPartida"], item["Comprobante_CantidadUM1"], item["Comprobante_Numero"],
          item["Comprobante_IdOrigen"])
    if not APPLY:
        return True
    try:
        print("   respuesta:", str(client.ingresar_lista_comprobantes_json(payload))[:80])
        return True
    except Exception as exc:
        print("   RECHAZADO:", str(exc)[:300])
        return False
    finally:
        time.sleep(1)


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", ("APLICAR" if APPLY else "PRUEBA (no escribe)") + (" / REVERTIR" if REVERTIR else ""))

resumen = {"ok": 0, "salteado": 0, "rechazado": 0}
seq = 0

print("\n== 1) Entregas sin RSS: SAL de STC")
for os_ref, serial, art, comp in ENTREGAS:
    antes = stock(client, serial)
    abiertas = os_abiertas(serial)
    esperado = [] if REVERTIR else [(art, "STC", 1.0)]
    print(f"\n   OS {os_ref} {serial} art {art} | stock {antes} | OS abiertas {abiertas}")
    # Al revertir, la reversión de NEXORA ya reabrió la OS: no se exige que esté cerrada.
    if antes != esperado or (abiertas and not REVERTIR):
        print(f"   SALTEADO: se esperaba {esperado} y ninguna OS abierta")
        resumen["salteado"] += 1
        continue
    seq += 1
    if REVERTIR:
        ok = emitir(client, movimiento(serial, art, "STC", "ENT", 1, f"NEXORA-REV-{comp}-OS{os_ref}-{serial}", seq))
    else:
        ok = emitir(client, movimiento(serial, art, "STC", "SAL", -1, f"NEXORA-ENT-{comp}-OS{os_ref}-{serial}", seq))
    resumen["ok" if ok else "rechazado"] += 1
    if APPLY:
        print("   stock después:", stock(client, serial) or "sin stock")

print("\n== 2) Konsung de URBANI: la unidad de STR pasa a la partida real")
os_ref, viejo, real, art = PARTIDA
fila = serie_de_la_os(os_ref)
desde, hacia = (real, viejo) if REVERTIR else (viejo, real)
st_desde, st_hacia = stock(client, desde), stock(client, hacia)
print(f"   OS {os_ref} serie NEXORA {fila} | {desde}: {st_desde} | {hacia}: {st_hacia}")
serie_ok = fila and fila[0] == (viejo if REVERTIR else real) and fila[1] not in ESTADOS_CERRADOS
if not serie_ok or st_desde != [(art, "STR", 1.0)] or st_hacia:
    print(f"   SALTEADO: se esperaba la OS abierta con la serie {hacia}, {desde} STR=1 y {hacia} sin stock")
    resumen["salteado"] += 1
else:
    seq += 1
    if emitir(client, movimiento(hacia, art, "STR", "ENT", 1, f"NEXORA-SERIE-OS{os_ref}-{hacia}", seq)):
        seq += 1
        ok = emitir(client, movimiento(desde, art, "STR", "SAL", -1, f"NEXORA-SERIE-OS{os_ref}-{desde}", seq))
        resumen["ok" if ok else "rechazado"] += 1
    else:
        resumen["rechazado"] += 1
    if APPLY:
        print(f"   stock después: {desde}: {stock(client, desde) or 'sin stock'} | {hacia}: {stock(client, hacia)}")

print("\nRESUMEN:", resumen)
