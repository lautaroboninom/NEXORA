"""Bejerman: reingreso a VAL del concentrador Inogen At Home MG 4962 (N/S 18075668, OS 24044).

El equipo nunca existió en Bejerman: ni movimientos de stock, ni stock, ni comprobantes de venta o
compra con esa partida, en SEPID ni en MG BIO (consulta SQL del 24/11/2026). Las dos OS que tiene en
NEXORA (23497 y 24044) son de 2022 y vienen del sistema anterior; cuando se hizo la carga inicial de
Bejerman (04/2024) el equipo estaba de baja y no se cargó. Por eso el alta desde la hoja de servicio
del 24/11/2026 (job 2045, AUTO -> STR) quedó bloqueada: no hay ninguna unidad que mover.

Este script lo ingresa con una ENT de una unidad en VAL (artículo 1115009), con la observación de
partida = MG del equipo. El IdOrigen cita la OS y la serie.

Correr dentro del contenedor de producción (dev escribe en SBDPSEP):
    docker exec -i nexora-api python manage.py shell < reingreso_mg4962_val_20261124.py
Por defecto es una prueba: muestra el stock y lo que emitiría, sin escribir.
APPLY=1 emite. REVERTIR=1 (con APPLY=1) emite la SAL inversa de VAL.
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
RUN_ID = "MG4962-20261124R" if REVERTIR else "MG4962-20261124"

OS_REF, SERIAL, ART, MG, DEPOSITO = 24044, "18075668", "1115009", "MG 4962", "VAL"
EN_VAL = (ART, DEPOSITO, 1.0)


def stock(client):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", SERIAL), SERIAL))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) > 0)


def fichas():
    """Todas las fichas con esa serie (normalizada como el índice único)."""
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT d.id, d.numero_interno, d.mg_estado, d.mg_venta_fecha IS NOT NULL
              FROM devices d
             WHERE UPPER(REPLACE(REPLACE(d.numero_serie, ' ', ''), '-', '')) = %s
             ORDER BY d.id
            """,
            [SERIAL],
        )
        return cur.fetchall()


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
client_mgbio = BejermanSDKClient(company_key="MGBIO", allow_system_credentials=True)
print("MODO:", ("APLICAR" if APPLY else "PRUEBA (no escribe)") + (" / REVERTIR" if REVERTIR else ""))

filas = fichas()
antes, antes_mgbio = stock(client), stock(client_mgbio)
print(f"OS {OS_REF} {MG} {SERIAL} | fichas {filas}")
print(f"stock SEPID {antes} | stock MG BIO {antes_mgbio}")

if len(filas) != 1 or filas[0][1] != MG or filas[0][2] != "activo" or filas[0][3]:
    print(f"SALTEADO: se esperaba una sola ficha {MG} activa y sin venta")
    raise SystemExit(0)
if antes_mgbio:
    print("SALTEADO: la partida tiene stock en MG BIO")
    raise SystemExit(0)

if REVERTIR:
    esperado, tipo, cantidad, origen = [EN_VAL], "SAL", -1, f"NEXORA-REV-REING-OS{OS_REF}-{SERIAL}"
else:
    esperado, tipo, cantidad, origen = [], "ENT", 1, f"NEXORA-REING-OS{OS_REF}-{SERIAL}"
if antes != esperado:
    print(f"SALTEADO: se esperaba stock SEPID {esperado}")
    raise SystemExit(0)

payload = build_stock_correction_sal_payload(
    numero_serie=SERIAL, articulo=ART, deposito=DEPOSITO, cantidad=1, run_id=RUN_ID, sequence=1
)
item = payload[0]
item["Comprobante_Tipo"] = tipo
item["Comprobante_CantidadUM1"] = cantidad
item["Comprobante_CantidadUM2"] = cantidad
item["Comprobante_IdOrigen"] = origen[:50]
print("  ", item["Comprobante_Tipo"], item["Comprobante_ArtDeposito"], item["Comprobante_Art_CodGen"],
      item["Comprobante_ArtPartida"], item["Comprobante_CantidadUM1"], item["Comprobante_Numero"],
      item["Comprobante_IdOrigen"], item.get("Partida_Observaciones"))
if item.get("Partida_Observaciones") != MG:
    print(f"SALTEADO: la observación de partida debería ser {MG}")
    raise SystemExit(0)
if APPLY:
    try:
        print("   respuesta:", str(client.ingresar_lista_comprobantes_json(payload))[:80])
    except Exception as exc:
        print("   RECHAZADO:", str(exc)[:300])
    time.sleep(1)
    print("stock después:", stock(client))
