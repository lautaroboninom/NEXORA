"""OS abiertas en NEXORA cuyo equipo ya salió en Bejerman por venta (RT) o por alquiler (RTA).

Auditoría del 15-16/10/2026 de las OS abiertas contra Bejerman (pedido del usuario: "cerrar las OS que
Bejerman ya cerró"). Todas tienen el comprobante de salida POSTERIOR a su ingreso y ninguna es un cambio
de equipo. Los RTA no salieron por una orden de entrega de NEXORA, por eso nada marcó el alquiler.

- RTA: `_sync_rental_ingresos_delivery`, el helper del circuito: `alquilado`, cliente, remito y FECHA DEL
  COMPROBANTE, ubicación '-', evento. No pisa lo ya cargado.
- RT: lo mismo que «el equipo salió vendido» de la hoja de servicio (`EntregarIngresoView`):
  `vendido_entregado`, remito y factura del RT, fecha del RT, ubicación '-', sin datos de alquiler, evento.
  A los MG vendidos (7859 a RESPILIFE, 3486 a SOPORTE VITAL) además el registro de venta del equipo, como
  `DeviceMgVentaView` pero sin el mail patrimonial. El MG 7558 ya quedó vendido el 13/10 (sólo falta la OS).

Correr dentro del contenedor de producción:
    docker exec -i nexora-api python manage.py shell < cerrar_os_vendidas_alquiladas_20261016.py
Por defecto es una prueba (transacción revertida); APPLY=1 confirma.
"""
import os
from datetime import date, datetime, time

from django.db import connection, transaction
from django.utils import timezone

from service.bejerman_delivery import _dash_location_id
from service.delivery_orders import _sync_rental_ingresos_delivery

APPLY = os.environ.get("APPLY") == "1"
ACTOR = 2  # Lautaro, que pidió la regularización
CERRADOS = ("entregado", "alquilado", "vendido_entregado", "baja")

# OS, partida, remito, fecha, cliente
RTA = [
    (29590, "MZJ2P00074", "RTA R 00001-00023973", "2026-08-11", "PRAXAIR ARGENTINA S.R.L."),
    (29591, "H2120301236", "RTA R 00007-00000792", "2026-10-06", "PRAXAIR ARGENTINA S.R.L."),
    (29612, "H21BE506052", "RTA R 00007-00000792", "2026-10-06", "PRAXAIR ARGENTINA S.R.L."),
    (29664, "M16C11640002", "RTA R 00004-00005481", "2026-10-14", "ALCLA S.A.C.I.F.I.A."),
    (29675, "M16C11640031", "RTA R 00004-00005430", "2026-10-07", "ALCLA S.A.C.I.F.I.A."),
    (29705, "MZJ2P00078", "RTA R 00001-00026559", "2026-09-30", "JORGE AGUSTIN"),
    (29739, "MBB2214088", "RTA R 00004-00005423", "2026-10-07", "AGO S.R.L."),
    (29790, "N5144924", "RTA R 00004-00005417", "2026-10-06", "OXICASTHOMECARE S.R.L."),
    (29819, "M15B11090006", "RTA R 00004-00005462", "2026-10-13", "ALCLA S.A.C.I.F.I.A."),
    (29821, "G3GL70095", "RTA R 00004-00005430", "2026-10-07", "ALCLA S.A.C.I.F.I.A."),
    (29829, "G3GL70119", "RTA R 00004-00005481", "2026-10-14", "ALCLA S.A.C.I.F.I.A."),
]
# OS, partida, remito, factura, fecha, código del comprador en Bejerman, registrar la venta del MG
RT = [
    (29182, "Y662125150066", "RT R 00004-00004446", "FC A 00002-00009561", "2026-05-29", "TRAU", False),
    (29183, "MZJ10S167351", "RT R 00004-00004298", "FC A 00002-00009398", "2026-05-12", "SIED", False),
    (29295, "AJD18711215", "RT R 00004-00004470", "FC A 00002-00009601", "2026-06-03", "RESPI", True),
    (29531, "T8816452", "RT R 00004-00005372", "FC A 00002-00010261", "2026-09-30", "SOV", True),
    (29787, "MBB2600287", "RT R 00001-00026397", "FC A 00002-00010346", "2026-09-24", "NOV", False),
    (29827, "P11692771C24F", "RT R 00004-00005022", "FC A 00002-00009961", "2026-08-11", "DIA", False),
]


def mediodia(texto):
    return timezone.make_aware(datetime.combine(date.fromisoformat(texto), time(12, 0)), timezone.get_current_timezone())


def ficha(cur, ingreso_id):
    cur.execute(
        """
        SELECT i.estado::text, COALESCE(i.resolucion, ''), COALESCE(d.numero_serie, ''), d.id, COALESCE(d.numero_interno, ''),
               COALESCE(d.mg_estado, 'activo'), COALESCE(i.remito_salida, ''), i.fecha_entrega, COALESCE(i.alquiler_remito, '')
          FROM ingresos i JOIN devices d ON d.id = i.device_id WHERE i.id = %s
        """,
        [ingreso_id],
    )
    row = cur.fetchone()
    keys = ("estado", "resolucion", "serie", "device_id", "mg", "mg_estado", "remito_salida", "fecha_entrega", "alquiler_remito")
    return dict(zip(keys, row)) if row else {}


def apto(f, partida):
    return (
        f and f["estado"] not in CERRADOS and f["resolucion"] != "cambio"
        and f["serie"].replace(" ", "").upper() == partida.replace(" ", "").upper()
    )


class _Revertir(Exception):
    pass


print("MODO:", "APLICAR" if APPLY else "PRUEBA (transacción revertida)")
resumen = {"alquilado": 0, "vendido": 0, "mg_venta": 0, "salteado": 0}
try:
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SET LOCAL app.user_id = %s", [str(ACTOR)])
            cur.execute("SET LOCAL app.user_role = 'jefe'")
            dash_id = _dash_location_id()

            print("\n== RTA -> alquilado")
            for ingreso_id, partida, remito, fecha, cliente in RTA:
                f = ficha(cur, ingreso_id)
                if not apto(f, partida):
                    print(f"   OS {ingreso_id} SALTEADO: {f}")
                    resumen["salteado"] += 1
                    continue
                hechos = _sync_rental_ingresos_delivery(
                    [ingreso_id], remito, ACTOR, alquiler_a=cliente, alquiler_fecha=mediodia(fecha)
                )
                despues = ficha(cur, ingreso_id)
                print(f"   OS {ingreso_id} {f['estado']} -> {despues['estado']} | {despues['alquiler_remito']} {fecha} {cliente}"
                      f" | {'OK' if hechos else 'SIN CAMBIOS'}")
                resumen["alquilado"] += bool(hechos)

            print("\n== RT -> vendido_entregado")
            for ingreso_id, partida, remito, factura, fecha, cod, venta_mg in RT:
                f = ficha(cur, ingreso_id)
                if not apto(f, partida):
                    print(f"   OS {ingreso_id} SALTEADO: {f}")
                    resumen["salteado"] += 1
                    continue
                cur.execute(
                    """
                    UPDATE ingresos
                       SET estado = 'vendido_entregado',
                           remito_salida = COALESCE(NULLIF(remito_salida, ''), %s),
                           factura_numero = COALESCE(NULLIF(factura_numero, ''), %s),
                           fecha_entrega = COALESCE(fecha_entrega, %s),
                           ubicacion_id = COALESCE(%s, ubicacion_id),
                           alquilado = FALSE, alquiler_a = NULL, alquiler_remito = NULL, alquiler_fecha = NULL
                     WHERE id = %s
                    """,
                    [remito, factura, mediodia(fecha), dash_id, ingreso_id],
                )
                cur.execute(
                    """
                    INSERT INTO ingreso_events (ticket_id, a_estado, usuario_id, comentario)
                    SELECT %s, 'vendido_entregado', %s, %s
                     WHERE NOT EXISTS (SELECT 1 FROM ingreso_events WHERE ticket_id = %s AND a_estado = 'vendido_entregado')
                    """,
                    [ingreso_id, ACTOR, f"Entrega de venta registrada por RT Bejerman {remito} (regularización 16/10/2026)", ingreso_id],
                )
                resumen["vendido"] += 1
                linea = f"   OS {ingreso_id} {f['estado']} -> vendido_entregado | {remito} {factura} {fecha}"
                if venta_mg and f["mg_estado"] != "inactivo_venta":
                    cur.execute("SELECT id FROM customers WHERE UPPER(TRIM(cod_empresa)) = %s ORDER BY id LIMIT 1", [cod])
                    comprador = cur.fetchone()
                    if not comprador:
                        linea += f" | MG {f['mg']}: comprador {cod} no está en NEXORA, venta del equipo NO registrada"
                    else:
                        cur.execute(
                            """
                            UPDATE devices
                               SET mg_estado = 'inactivo_venta', mg_inactivo_desde = %s, mg_venta_fecha = %s,
                                   mg_venta_factura_numero = %s, mg_venta_remito_numero = %s,
                                   mg_venta_observaciones = 'Regularización 16/10/2026 desde Bejerman',
                                   mg_venta_usuario_id = %s, mg_venta_customer_id = %s,
                                   alquilado = FALSE, alquiler_a = NULL, ubicacion_id = COALESCE(%s, ubicacion_id)
                             WHERE id = %s
                            """,
                            [mediodia(fecha), mediodia(fecha), factura, remito, ACTOR, comprador[0], dash_id, f["device_id"]],
                        )
                        cur.execute(
                            """
                            INSERT INTO device_mg_events (device_id, accion, numero_interno_snapshot, fecha_evento, factura_numero,
                                                          remito_numero, observaciones, usuario_id, ingreso_id, venta_customer_id, source)
                            VALUES (%s, 'venta', %s, %s, %s, %s, 'Regularización 16/10/2026 desde Bejerman', %s, %s, %s, 'equipos')
                            """,
                            [f["device_id"], f["mg"], mediodia(fecha), factura, remito, ACTOR, ingreso_id, comprador[0]],
                        )
                        resumen["mg_venta"] += 1
                        linea += f" | MG {f['mg']} vendido a {cod} (cliente {comprador[0]})"
                print(linea)
        if not APPLY:
            raise _Revertir()
except _Revertir:
    print("\n(prueba: transacción revertida)")
print("\nRESUMEN:", resumen)
