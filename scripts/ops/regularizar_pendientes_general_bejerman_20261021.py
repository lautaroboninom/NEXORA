"""Bejerman: stock de las OS de "Pendientes general" regularizadas el 21/10/2026.

Complementa sql/ops/regularizar_pendientes_general_20261021_aplicar.sql: correr DESPUÉS de ese script.

1) OS 29600, respirador 3670 (MG 7360): está alquilado a ALCLA (RTA R 00001-00026361 del 07/08/2026) y en
   SEPID le sobra una unidad en STR (el ENT de NEXORA de la OS duplicó el RDA del mismo día). Como pidió el
   usuario para los alquilados: traslado STR -> STL (job stock_str_to_stl) y una SAL de STL cuyo IdOrigen cita
   el RTA. Mismo circuito que stock_alquiler_remito_sin_descontar_20261013.py.
2) OS 28727, CPAP M003693482 (MG 1620): dado de baja como irreparable el 25/11/2025. Su unidad de STR va a DES
   con el job de baja (stock_to_desguace), el mismo que encola la baja desde la hoja de servicio.

Correr dentro del contenedor de producción:
    docker exec -i nexora-api python manage.py shell < regularizar_pendientes_general_bejerman_20261021.py
Por defecto es una prueba (muestra stock y jobs, no escribe). APPLY=1 emite.
Cada paso exige el stock exacto antes y verifica el resultado.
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
    enqueue_stock_baja_for_ingreso,
    enqueue_stock_transfer_for_ingreso,
    process_bejerman_jobs,
    validate_bejerman_config,
)

APPLY = os.environ.get("APPLY") == "1"
ACTOR = 2


def stock(client, serial):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", serial), serial))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) > 0)


def jobs(ingreso_id):
    with connection.cursor() as cur:
        cur.execute(
            "SELECT id, sync_type, status, source_deposit, target_deposit FROM bejerman_sync_jobs "
            "WHERE ingreso_id = %s ORDER BY id",
            [ingreso_id],
        )
        return cur.fetchall()


def estado_os(ingreso_id):
    with connection.cursor() as cur:
        cur.execute("SELECT estado::text FROM ingresos WHERE id = %s", [ingreso_id])
        row = cur.fetchone()
        return row[0] if row else None


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", "APLICAR" if APPLY else "PRUEBA (no escribe)")

print("\n== 1) OS 29600, 3670 (MG 7360): STR -> STL y SAL de STL por el RTA R 00001-00026361")
serial, art = "3670", "1107003"
antes = stock(client, serial)
print("   estado OS:", estado_os(29600), "| jobs:", jobs(29600))
print("   stock antes:", antes)
if estado_os(29600) != "alquilado" or antes != [(art, "STR", 1.0)]:
    print("   SALTEADO: se esperaba la OS alquilada y STR=1")
elif not APPLY:
    print("   emitiría traslado STR->STL (job stock_str_to_stl) y SAL STL NEXORA-ALQ-RTAR00001-00026361-3670")
else:
    job = enqueue_stock_transfer_for_ingreso(29600, actor_user_id=ACTOR)
    print("   job", job.get("id"), job.get("status"))
    print("   proceso:", process_bejerman_jobs(job_id=int(job["id"]), client=client))
    medio = stock(client, serial)
    print("   stock después del traslado:", medio)
    if medio != [(art, "STL", 1.0)]:
        print("   FRENADO: el traslado no dejó la unidad en STL; no se emite la SAL")
    else:
        payload = build_stock_correction_sal_payload(
            numero_serie=serial, articulo=art, deposito="STL", cantidad=1, run_id="PG20261021"
        )
        payload[0]["Comprobante_IdOrigen"] = "NEXORA-ALQ-RTAR00001-00026361-3670"
        print("   SAL STL:", payload[0]["Comprobante_Numero"], payload[0]["Comprobante_IdOrigen"])
        print("   respuesta:", str(client.ingresar_lista_comprobantes_json(payload))[:80])
        print("   stock después:", stock(client, serial) or "sin stock (OK)")

print("\n== 2) OS 28727, M003693482 (MG 1620): STR -> DES por la baja")
serial, art = "M003693482", "1103011"
antes = stock(client, serial)
print("   estado OS:", estado_os(28727), "| jobs:", jobs(28727))
print("   stock antes:", antes)
if estado_os(28727) != "baja" or antes != [(art, "STR", 1.0)]:
    print("   SALTEADO: se esperaba la OS en baja y STR=1")
elif not APPLY:
    print("   encolaría el job de baja (STR -> DES) y lo procesaría")
else:
    job = enqueue_stock_baja_for_ingreso(28727, actor_user_id=ACTOR)
    print("   job", job.get("id"), job.get("status"))
    print("   proceso:", process_bejerman_jobs(job_id=int(job["id"]), client=client))
    print("   stock después:", stock(client, serial))
    print("   jobs:", jobs(28727))
