"""N5161791 (AirSep NewLife Elite de NOVAMED, art. 1115007): unidad fantasma en STC.

Caso del 15/10/2026 (OS 29874 mostraba la partida en STC y en STR a la vez):
  - OS 29353 ingresó el 05/06 con RIS 00004-00004489 (+1 en STR) y se liberó el 22/07 (SAL/ENT
    00029353, STR -> STC).
  - Se entregó a mano el 19/08 desde la hoja de servicio con "remito de salida" 29353 (el número de
    la OS, no un RSS). Ningún comprobante de Bejerman la sacó de STC: no hay RSS de esa partida ni
    salida de STC del artículo sin partida en jul-sep.
  - Volvió el 13/10 como OS 29874 (RIS 00004-00005467, ENT/SAL/ENT de la recuperación: STR = 1).
Quedó STC = 1 sin equipo que lo respalde. El STR es el real (OS 29874 abierta). Se saca sólo el STC.

Correr dentro del contenedor de producción:
    docker exec -i nexora-api python manage.py shell < stock_stc_entrega_sin_rss_N5161791_20261015.py
Por defecto es una prueba; APPLY=1 emite. Exige el stock completo esperado de la partida.
"""
import os

from service.bejerman_stock_corrections import (
    _group_stock,
    _stock_rows_for_serial,
    build_stock_correction_sal_payload,
)
from service.bejerman_sync import BejermanSDKClient, validate_bejerman_config

APPLY = os.environ.get("APPLY") == "1"

SERIAL = "N5161791"
ARTICULO = "1115007"
SACAR = "STC"
REFERENCIA = "OS29353-entrega-sin-RSS"
ESPERADO = sorted([(ARTICULO, "STC", 1.0), (ARTICULO, "STR", 1.0)])


def stock(client, serial):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", serial), serial))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) > 0)


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", "APLICAR" if APPLY else "PRUEBA (no escribe)")

antes = stock(client, SERIAL)
print(f"== {SERIAL} art {ARTICULO} | sacar {SACAR} | {REFERENCIA}")
print("   stock antes:", antes)
if antes != ESPERADO:
    print(f"   SALTEADO: se esperaba {ESPERADO}")
else:
    payload = build_stock_correction_sal_payload(
        numero_serie=SERIAL, articulo=ARTICULO, deposito=SACAR, cantidad=1, run_id="STC20261015", sequence=1
    )
    payload[0]["Comprobante_IdOrigen"] = f"NEXORA-SOB-{SACAR}-{REFERENCIA}-{SERIAL}"[:50]
    print("   SAL", SACAR, payload[0]["Comprobante_Numero"], payload[0]["Comprobante_IdOrigen"])
    print("   payload:", payload[0])
    if APPLY:
        print("   respuesta:", str(client.ingresar_lista_comprobantes_json(payload))[:200])
        print("   stock después:", stock(client, SERIAL) or "sin stock")
