"""Bejerman: polígrafo fantasma en STR con la partida del humidificador MG 7992 (OS 29837).

El RIS R 00004-00005305 del 15/09/2026 (cargado a mano en Bejerman, cliente INO) ingresó a STR el
calentador humidificador BMC H60 N/S H21BD502189 con el artículo 1110001 (Polígrafo portátil Polywatch
YH-600B Pro) en lugar del 1111001: un dígito de diferencia. El mismo equipo volvió a entrar el 06/10/2026
con el RD R 00004-00005414, esta vez a VAL y con el artículo correcto. La unidad de 1110001 en STR no
existe físicamente en ningún escenario: se saca con una SAL cuyo IdOrigen cita el RIS.

La unidad de 1111001 en VAL NO se toca: depende de si el equipo salió vendido con el CPAP MG 7991
(RT R 00001-00026429, que no está cargado en Bejerman) o si está en la estantería de alquiler.
Mismo circuito que regularizar_entrega_os28538_bejerman_20261027.py.

Correr dentro del contenedor de producción (dev escribe en SBDPSEP):
    docker exec -i nexora-api python manage.py shell < regularizar_mg7992_poligrafo_bejerman_20261027.py
Por defecto es una prueba: muestra el stock y lo que emitiría, sin escribir.
APPLY=1 emite. REVERTIR=1 (con APPLY=1) emite el ENT inverso.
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
RUN_ID = "MG7992-20261027R" if REVERTIR else "MG7992-20261027"

OS_REF, SERIAL, ART, COMP = 29837, "H21BD502189", "1110001", "RIS5305"
POLIGRAFO_STR = (ART, "STR", 1.0)
HUMIDIFICADOR_VAL = ("1111001", "VAL", 1.0)


def stock(client):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", SERIAL), SERIAL))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) > 0)


def estado_os():
    with connection.cursor() as cur:
        cur.execute("SELECT estado::text FROM ingresos WHERE id = %s", [OS_REF])
        row = cur.fetchone()
        return row[0] if row else None


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", ("APLICAR" if APPLY else "PRUEBA (no escribe)") + (" / REVERTIR" if REVERTIR else ""))

antes = stock(client)
if REVERTIR:
    esperado_stock = [HUMIDIFICADOR_VAL]
    tipo, cantidad, origen = "ENT", 1, f"NEXORA-REV-{COMP}-{SERIAL}-{ART}"
else:
    esperado_stock = [POLIGRAFO_STR, HUMIDIFICADOR_VAL]
    tipo, cantidad, origen = "SAL", -1, f"NEXORA-FIX-{COMP}-{SERIAL}-{ART}"

print(f"OS {OS_REF} ({estado_os()}) {SERIAL} | stock {antes}")
if antes != esperado_stock:
    print(f"SALTEADO: se esperaba stock {esperado_stock}")
    raise SystemExit(0)

payload = build_stock_correction_sal_payload(
    numero_serie=SERIAL, articulo=ART, deposito="STR", cantidad=1, run_id=RUN_ID, sequence=1
)
item = payload[0]
item["Comprobante_Tipo"] = tipo
item["Comprobante_CantidadUM1"] = cantidad
item["Comprobante_CantidadUM2"] = cantidad
item["Comprobante_IdOrigen"] = origen[:50]
print("  ", item["Comprobante_Tipo"], item["Comprobante_ArtDeposito"], item["Comprobante_Art_CodGen"],
      item["Comprobante_ArtPartida"], item["Comprobante_CantidadUM1"], item["Comprobante_Numero"],
      item["Comprobante_IdOrigen"], item.get("Partida_Observaciones"))
if APPLY:
    try:
        print("   respuesta:", str(client.ingresar_lista_comprobantes_json(payload))[:80])
    except Exception as exc:
        print("   RECHAZADO:", str(exc)[:300])
    time.sleep(1)
    print("stock después:", stock(client))
