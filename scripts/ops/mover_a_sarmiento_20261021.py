"""Equipos que se mandaron a Sarmiento sin registrarlo (aviso del usuario, 21/10/2026).

Pedido: "estos equipos se mandaron a Sarmiento, deberían aparecer con esa ubicación tanto en NEXORA como en
Bejerman". Para cada OS: ubicación Sarmiento en NEXORA y el mismo traslado de stock que encola el cambio de
ubicación desde la hoja de servicio (`enqueue_location_transfer_for_ingreso`, STR -> SAR, origen estricto: si
Bejerman no confirma la unidad en STR el job se bloquea sin emitir nada).

La OS 27497 (MZJ5S121692, MG 4779) además se reabre: el equipo volvió de SIED el 09/04/2025 (RDN
00001-00024890) y nunca volvió a salir, pero el 27/11/2025 un proceso automático la pasó a `alquilado` con los
datos del alquiler anterior (2024).

Quedan afuera, para decidir: MZJ5S121760 (MG 4587, sin OS de la vuelta y con el alquiler de LANCET abierto en
Bejerman) y D4935 (PAN AS, sin OS desde 2023 y sin partida en Bejerman).

Correr dentro del contenedor de producción:
    docker exec -i nexora-api python manage.py shell < mover_a_sarmiento_20261021.py
Por defecto es una prueba; APPLY=1 escribe.
"""
import os

from django.db import connection, transaction

from service.bejerman_stock_corrections import _group_stock, _stock_rows_for_serial
from service.bejerman_sync import (
    BejermanSDKClient,
    enqueue_location_transfer_for_ingreso,
    process_bejerman_jobs,
    validate_bejerman_config,
)

APPLY = os.environ.get("APPLY") == "1"
ACTOR = 2
CERRADOS = ("entregado", "alquilado", "baja", "vendido_entregado", "vendido_pendiente_entrega", "liberado")

# OS, serie esperada en NEXORA, artículo en Bejerman
MOVER = [
    (29783, "mzj5s416977", "1115003"),
    (29784, "mzj5s416953", "1115003"),
    (29785, "D6993", "1115003"),
    (29775, "122177", "1115005"),
    (29776, "117740", "1115005"),
    (29056, "MZJ5S121932", "1115003"),
    (28127, "MC22040040014", "1115001"),
    (28174, "MZJ5S121764", "1115003"),
    (29041, "MZJ5S121858", "1115003"),
]
REABRIR = (27497, "MZJ5S121692", "1115003")


def stock(client, serial):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", serial), serial))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) != 0)


def contexto(ingreso_id):
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT i.estado::text, COALESCE(l.nombre, ''), COALESCE(d.numero_serie, ''), COALESCE(i.resolucion, ''),
                   (SELECT count(*) FROM bejerman_sync_jobs j WHERE j.ingreso_id = i.id
                       AND j.sync_type = 'stock_location_transfer' AND j.status IN ('pending', 'running'))
              FROM ingresos i JOIN devices d ON d.id = i.device_id LEFT JOIN locations l ON l.id = i.ubicacion_id
             WHERE i.id = %s
            """,
            [ingreso_id],
        )
        row = cur.fetchone()
    return dict(zip(("estado", "ubicacion", "serie", "resolucion", "traslados"), row)) if row else {}


def sarmiento_id():
    with connection.cursor() as cur:
        cur.execute("SELECT id FROM locations WHERE nombre = 'Sarmiento'")
        return cur.fetchone()[0]


def mover(client, ingreso_id, art, reabrir=False):
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT set_config('app.user_id', %s, true)", [str(ACTOR)])
            cur.execute("SELECT set_config('app.user_role', 'jefe', true)")
            if reabrir:
                cur.execute(
                    """
                    INSERT INTO ingreso_events (ticket_id, de_estado, a_estado, usuario_id, comentario)
                    VALUES (%s, 'alquilado', 'ingresado', %s, %s)
                    """,
                    [ingreso_id, ACTOR,
                     "OS reabierta el 21/10/2026: el equipo volvió de SIED el 09/04/2025 (RDN 00001-00024890) y no volvió "
                     "a salir; el 27/11/2025 un proceso automático la había pasado a alquilado con los datos del alquiler "
                     "de 2024. Está en Sarmiento."],
                )
                cur.execute(
                    """
                    UPDATE ingresos SET estado = 'ingresado', alquilado = FALSE, alquiler_a = NULL, alquiler_remito = NULL,
                           alquiler_fecha = NULL, ubicacion_id = %s
                     WHERE id = %s AND estado = 'alquilado'
                    """,
                    [sarmiento_id(), ingreso_id],
                )
            else:
                cur.execute("UPDATE ingresos SET ubicacion_id = %s WHERE id = %s", [sarmiento_id(), ingreso_id])
            if cur.rowcount != 1:
                raise RuntimeError(f"OS {ingreso_id}: no se actualizó la ubicación")
        job = enqueue_location_transfer_for_ingreso(
            ingreso_id,
            source_deposit="STR",
            target_deposit="SAR",
            source_location="Taller",
            target_location="Sarmiento",
            actor_user_id=ACTOR,
        )
    print(f"      NEXORA: ubicación Sarmiento{' y OS reabierta' if reabrir else ''} | job {job.get('id')} {job.get('status')}")
    print("      proceso:", process_bejerman_jobs(job_id=int(job["id"]), client=client))


validate_bejerman_config()
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", "APLICAR" if APPLY else "PRUEBA (no escribe)")
resumen = {"movidos": 0, "salteados": 0}

casos = [(os_id, serie, art, False) for os_id, serie, art in MOVER] + [(*REABRIR, True)]
for ingreso_id, serie, art, reabrir in casos:
    ctx = contexto(ingreso_id)
    antes = stock(client, ctx.get("serie"))
    estado_ok = ctx.get("estado") == "alquilado" if reabrir else ctx.get("estado") not in CERRADOS
    ubic_ok = reabrir or ctx.get("ubicacion") == "Taller"
    ok = (estado_ok and ubic_ok and ctx.get("serie") == serie and ctx.get("resolucion") != "cambio"
          and not ctx.get("traslados") and antes == [(art, "STR", 1.0)])
    print(f"\n   OS {ingreso_id} {serie} | {ctx.get('estado')} en {ctx.get('ubicacion')} | stock {antes} -> {'OK' if ok else 'SALTEADO'}")
    if not ok:
        resumen["salteados"] += 1
        continue
    if APPLY:
        mover(client, ingreso_id, art, reabrir=reabrir)
        print("      stock después:", stock(client, serie), "| NEXORA:", contexto(ingreso_id).get("ubicacion"))
    resumen["movidos"] += 1

print("\nRESUMEN:", resumen)
