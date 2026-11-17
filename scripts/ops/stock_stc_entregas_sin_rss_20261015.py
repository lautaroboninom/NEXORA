"""Equipos de clientes ya entregados que siguen con stock en STC (ST liberados) en Bejerman.

Diagnóstico 15/10/2026 (SBDASEP + NEXORA). Se partió de las OS en `entregado` cuyo `remito_salida` no
es un RSS (casi siempre el número de la propia OS, cargado a mano desde la hoja de servicio) y cuyo job
`stock_str_to_stc` quedó `succeeded`: 83 OS, 60 con la partida todavía en STC. Ningún comprobante
sacó esa unidad de STC. Hay tres orígenes:
  - ENT a STC numerado con la OS, hecho DESPUÉS de la entrega: el backfill de liberados del 08/06
    (OS entregadas hasta en 2021) o un job que se resolvió tarde (OS 29116, 29473, 29589).
  - ENT a STC de la liberación y entrega sin RSS (la OS se cerró a mano con su número como remito).
  - ENT a STC del 08/06 posterior a un RSS real que ya había descontado (RSS 4388, 4476, 4478), y la
    corrección de stock del 29/07 de S221D908049, posterior al RSS 4730.
Para cada partida, todas las OS de NEXORA con esa serie (en cualquier ficha) están cerradas.

Quedan afuera:
  - N5161791: la OS 29874 se liberó hoy después de la corrección de la mañana; su STC es real.
  - S222D802013: la liberación de la OS 29606 se revirtió el 09/09 (queda en STC por convención).
  - 060511221070A1V: no sobra, está mal ubicada. La OS 29489 sigue en Taller y su STR quedó en 0
    porque el RIS 4786 (+1 en el renglón = salida) sacó lo que había puesto el RIS 4537. Se
    transfiere STC -> STR (ENT primero, SAL después) en TRANSFERIR.

Correr dentro del contenedor de producción:
    docker exec -i nexora-api python manage.py shell < stock_stc_entregas_sin_rss_20261015.py
Por defecto es una prueba; APPLY=1 emite. Cada partida exige su stock completo esperado y que no
haya ninguna OS abierta con esa serie (salvo la esperada en TRANSFERIR).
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
RUN_ID = "STC20261015B"
ESTADOS_CERRADOS = ("entregado", "baja", "vendido_entregado")

# OS cuyo ENT dejó la unidad, partida, artículos a sacar de STC, stock completo esperado
CASOS = [
    (22854, "N5157721", ["1115007"], [("1115007", "STC", 1.0)]),
    (26748, "180540321081A1V", ["1107008"], [("1107008", "STC", 1.0)]),
    (27069, "805446", ["1115007"], [("1115007", "STC", 1.0)]),
    (27399, "53641", ["1101017"], [("1101017", "STC", 1.0)]),
    (27903, "922975", ["1115007"], [("1115007", "STC", 1.0)]),
    (28539, "es1bda03611", ["1105002"], [("1105002", "STC", 1.0)]),
    (28601, "Ma23060040025", ["1101002"], [("1101002", "STC", 1.0)]),
    (28685, "A4-0240", ["1101003"], [("1101003", "STC", 1.0)]),
    (28688, "C1-1044", ["1101003"], [("1101003", "STC", 1.0)]),
    (29303, "C1-1029", ["1101003"], [("1101003", "STC", 1.0)]),
    (28905, "0019936", ["1115014"], [("1115014", "STC", 1.0)]),
    (28913, "CSX1965K088", ["1105005"], [("1105005", "STC", 1.0)]),
    (28914, "ES423803076", ["1105002"], [("1105002", "STC", 1.0)]),
    (28926, "CJD19631196", ["1105005"], [("1105005", "STC", 1.0)]),
    (28988, "40966E0483", ["1107006"], [("1107006", "STC", 1.0)]),
    (29004, "0009352", ["1115014"], [("1115014", "STC", 1.0)]),
    (29009, "N5158623", ["1115007"], [("1115007", "STC", 1.0)]),
    (29022, "A3123630077", ["1105003"], [("1105003", "STC", 1.0)]),
    (29050, "N5152594", ["1115007"], [("1115007", "STC", 1.0)]),
    (29051, "545516", ["1115007"], [("1115007", "STC", 1.0)]),
    (29060, "MC22040040083", ["1115001"], [("1115001", "STC", 1.0)]),
    (29062, "H21BD502243", ["1111001"], [("1111001", "STC", 1.0)]),
    (29068, "MZJ10S15275", ["1115004"], [("1115004", "STC", 1.0)]),
    (29071, "MZJ5S79790", ["1115003"], [("1115003", "STC", 1.0)]),
    (29116, "19216801", ["1199052"], [("1199052", "STC", 1.0)]),
    (29123, "0011287", ["1115014"], [("1115014", "STC", 1.0)]),
    (29158, "20080091", ["1115016"], [("1115016", "STC", 1.0)]),
    (29163, "N5158302", ["1115007"], [("1115007", "STC", 1.0)]),
    (29165, "A6-0393", ["1101003"], [("1101003", "STC", 1.0)]),
    (29199, "MA23031000026", ["1115001"], [("1115001", "STC", 1.0)]),
    (29200, "22093889", ["1112006"], [("1112006", "STC", 1.0)]),
    (29202, "T9316291", ["1113004"], [("1113004", "STC", 1.0)]),
    (29203, "T9117162", ["1113004"], [("1113004", "STC", 1.0)]),
    (29204, "g03844548", ["1109032"], [("1109032", "STC", 1.0)]),
    (29205, "A8-00295", ["1111003"], [("1111003", "STC", 1.0)]),
    (29206, "0013082", ["1115014"], [("1115014", "STC", 1.0)]),
    (29207, "0007564", ["1115014"], [("1115014", "STC", 1.0)]),
    (29208, "0001832", ["1115014"], [("1115014", "STC", 1.0)]),
    (29212, "MA24040080064", ["1115001"], [("1115001", "STC", 1.0)]),
    (29213, "P-11-88-18-A", ["1101004"], [("1101004", "STC", 1.0)]),
    (29221, "MZJ5S121179", ["1115003"], [("1115003", "STC", 1.0)]),
    (29245, "19335077", ["1112006"], [("1112006", "STC", 1.0)]),
    (29249, "0019555", ["1115014"], [("1115014", "STC", 1.0)]),
    (29250, "2002050010", ["1115016"], [("1115016", "STC", 1.0)]),
    (29256, "E2121905568", ["1103001"], [("1103001", "STC", 1.0)]),
    (29257, "E2322906125", ["1105001"], [("1105001", "STC", 1.0)]),
    (29258, "E2321905435", ["1105001"], [("1105001", "STC", 1.0)]),
    (29268, "170440131083A1V", ["1107009"], [("1107009", "STC", 1.0)]),
    (29281, "MA23080040085", ["1101002"], [("1101002", "STC", 1.0)]),
    (29282, "MA23080040058", ["1101002"], [("1101002", "STC", 1.0)]),
    (29301, "A7-0414", ["1101003"], [("1101003", "STC", 1.0)]),
    (29302, "A2-0187", ["1101003"], [("1101003", "STC", 1.0)]),
    (29362, "S221D908049", ["1110001"], [("1110001", "STC", 1.0)]),
    (29473, "E2120301097", ["1103001"], [("1103001", "STC", 1.0)]),
    (29567, "H223301001D", ["1110003"], [("1110003", "STC", 1.0)]),
    (29589, "22151772959", ["1103020", "1111008"], [("1103020", "STC", 1.0), ("1111008", "STC", 1.0)]),
]

# OS abierta que justifica la unidad, partida, artículo, stock esperado antes
TRANSFERIR = (29489, "060511221070A1V", "1107009", [("1107009", "STC", 1.0)])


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
          item["Comprobante_CantidadUM1"], item["Comprobante_Numero"], item["Comprobante_IdOrigen"])
    if not APPLY:
        return True
    try:
        print("   respuesta:", str(client.ingresar_lista_comprobantes_json(payload))[:60])
        return True
    except Exception as exc:
        print("   RECHAZADO:", str(exc)[:300])
        return False
    finally:
        time.sleep(1)


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
client = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", "APLICAR" if APPLY else "PRUEBA (no escribe)")

resumen = {"ok": 0, "salteado": 0, "rechazado": 0}
seq = 0
for os_ref, serial, sacar, esperado in CASOS:
    print(f"\n== OS {os_ref} {serial} | sacar STC {sacar}")
    antes = stock(client, serial)
    abiertas = os_abiertas(serial)
    if antes != sorted(esperado) or abiertas:
        print(f"   SALTEADO: stock {antes} (se esperaba {sorted(esperado)}); OS abiertas {abiertas}")
        resumen["salteado"] += 1
        continue
    todo_ok = True
    for art in sacar:
        seq += 1
        origen = f"NEXORA-SOB-STC-OS{os_ref}-{serial}-{art}"
        todo_ok = emitir(client, movimiento(serial, art, "STC", "SAL", -1, origen, seq)) and todo_ok
    resumen["ok" if todo_ok else "rechazado"] += 1
    if APPLY:
        print("   stock después:", stock(client, serial) or "sin stock")

os_ref, serial, art, esperado = TRANSFERIR
print(f"\n== TRANSFERIR OS {os_ref} {serial} art {art}: STC -> STR")
antes = stock(client, serial)
abiertas = os_abiertas(serial)
if antes != sorted(esperado) or [a[0] for a in abiertas] != [os_ref]:
    print(f"   SALTEADO: stock {antes} (se esperaba {sorted(esperado)}); OS abiertas {abiertas}")
    resumen["salteado"] += 1
else:
    seq += 1
    if emitir(client, movimiento(serial, art, "STR", "ENT", 1, f"NEXORA-MOV-STR-OS{os_ref}-{serial}", seq)):
        seq += 1
        ok = emitir(client, movimiento(serial, art, "STC", "SAL", -1, f"NEXORA-MOV-STC-OS{os_ref}-{serial}", seq))
        resumen["ok" if ok else "rechazado"] += 1
    else:
        resumen["rechazado"] += 1
    if APPLY:
        print("   stock después:", stock(client, serial) or "sin stock")

print("\nRESUMEN:", resumen)
