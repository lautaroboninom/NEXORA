"""Bejerman: stock fantasma de STC de la OS 28538 (Covidien PB 560, N/S 40966F0527, AVIL SALUD S.R.L).

Complementa sql/ops/regularizar_entrega_os28538_20261027_aplicar.sql: correr DESPUÉS de ese script.

El equipo salió el 21/10/2025 junto con la OS 28537 sin RSS (FC A 00002-00008260). La unidad de STC la
cargó después el ENT 00028538 del 08/06/2026 (backfill de liberados, job 537). Se saca con una SAL de STC
cuyo IdOrigen cita la factura. Mismo circuito que regularizar_hoja_entregados_bejerman_20261020.py.

La unidad de STR NO se toca: es el reingreso del 27/10/2026 (OS 29909, ENT 00029909).

Correr dentro del contenedor de producción (dev escribe en SBDPSEP):
    docker exec -i nexora-api python manage.py shell < regularizar_entrega_os28538_bejerman_20261027.py
Por defecto es una prueba: muestra el stock y lo que emitiría, sin escribir.
APPLY=1 emite. REVERTIR=1 (con APPLY=1) emite el ENT inverso; correrlo DESPUÉS de
sql/ops/regularizar_entrega_os28538_20261027_revertir.sql, que reabre la OS.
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
RUN_ID = "OS28538-20261027R" if REVERTIR else "OS28538-20261027"

OS_REF, SERIAL, ART, COMP = 28538, "40966F0527", "1107006", "FC8260"
REINGRESO = 29909
STR = (ART, "STR", 1.0)
STC = (ART, "STC", 1.0)


def stock(client):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", SERIAL), SERIAL))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) > 0)


def os_de_la_serie():
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT i.id, i.estado::text
              FROM ingresos i JOIN devices d ON d.id = i.device_id
             WHERE UPPER(REPLACE(REPLACE(d.numero_serie, ' ', ''), '-', '')) = %s
               AND i.estado::text NOT IN ('entregado', 'alquilado', 'baja', 'vendido_entregado')
             ORDER BY i.id
            """,
            [SERIAL],
        )
        return [(row[0], row[1]) for row in cur.fetchall()]


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", ("APLICAR" if APPLY else "PRUEBA (no escribe)") + (" / REVERTIR" if REVERTIR else ""))

antes = stock(client)
abiertas = os_de_la_serie()
if REVERTIR:
    esperado_stock, esperado_os = [STR], [(OS_REF, "liberado"), (REINGRESO, "ingresado")]
    tipo, cantidad, origen = "ENT", 1, f"NEXORA-REV-{COMP}-OS{OS_REF}-{SERIAL}"
else:
    esperado_stock, esperado_os = [STC, STR], [(REINGRESO, "ingresado")]
    tipo, cantidad, origen = "SAL", -1, f"NEXORA-ENT-{COMP}-OS{OS_REF}-{SERIAL}"

print(f"OS {OS_REF} {SERIAL} art {ART} | stock {antes} | OS abiertas {abiertas}")
if antes != esperado_stock or abiertas != esperado_os:
    print(f"SALTEADO: se esperaba stock {esperado_stock} y OS abiertas {esperado_os}")
    raise SystemExit(0)

payload = build_stock_correction_sal_payload(
    numero_serie=SERIAL, articulo=ART, deposito="STC", cantidad=1, run_id=RUN_ID, sequence=1
)
item = payload[0]
item["Comprobante_Tipo"] = tipo
item["Comprobante_CantidadUM1"] = cantidad
item["Comprobante_CantidadUM2"] = cantidad
item["Comprobante_IdOrigen"] = origen[:50]
print("  ", item["Comprobante_Tipo"], item["Comprobante_ArtDeposito"], item["Comprobante_Art_CodGen"],
      item["Comprobante_ArtPartida"], item["Comprobante_CantidadUM1"], item["Comprobante_Numero"],
      item["Comprobante_IdOrigen"])
if APPLY:
    try:
        print("   respuesta:", str(client.ingresar_lista_comprobantes_json(payload))[:80])
    except Exception as exc:
        print("   RECHAZADO:", str(exc)[:300])
    time.sleep(1)
    print("stock después:", stock(client))
