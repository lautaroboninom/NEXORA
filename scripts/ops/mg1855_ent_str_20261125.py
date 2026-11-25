"""MG 1855 (M006005598): ENT de corrección en STR de SEPID (25/11/2026).

La partida quedó como 1104018 con DES=1 (está bien: el equipo se dio de baja por obsoleto el 11/11/2026),
STL=0 y STR=-1: hay una SAL de STR de más. Este ENT deja STR en 0. Usa las mismas piezas que
«Corregir en Bejerman» (`_stock_transfer_item` y `_send_stock_comprobantes`), con causa ERR (Error de
carga) en la clave que el importador de STOCK sí guarda (`Comprobante_CausaEmisión`).

Se corre una sola vez dentro de nexora-api:
    docker exec -i nexora-api python manage.py shell < scripts/ops/mg1855_ent_str_20261125.py
Sin APLICAR=1 sólo muestra el comprobante que mandaría. El IdOrigen es fijo: si se vuelve a correr,
Bejerman contesta «ya existe» y no se duplica.
Reversión: una SAL de STR de la misma partida y artículo.
"""
import json
import os
import zlib

from service.bejerman_sync import (
    BejermanSDKClient,
    _send_stock_comprobantes,
    _setting,
    _stock_transfer_item,
    validate_bejerman_config,
)
from service.repuestos_movimientos import CAUSA_KEY

PARTIDA = "M006005598"
ARTICULO = "1104018"
DEPOSITO = "STR"
OBSERVACION = "MG 1855"
ORIGEN = "NEXORA-OS-29828-REG-ENT-STR-1104018"
ACTOR = 2

numero = f"{90000000 + zlib.crc32(ORIGEN.encode('utf-8')) % 10000000:08d}"
item = _stock_transfer_item(
    serial=PARTIDA,
    article_code=ARTICULO,
    comprobante=str(_setting("BEJERMAN_STOCK_TRANSFER_IN_COMPROBANTE", "ENT") or "ENT").strip(),
    deposit=DEPOSITO,
    number=numero,
    observacion=OBSERVACION,
)
item["Comprobante_IdOrigen"] = ORIGEN
item[CAUSA_KEY] = "ERR"
print("COMPROBANTE:", json.dumps(item, ensure_ascii=False))

if os.environ.get("APLICAR") == "1":
    validate_bejerman_config()
    cliente = BejermanSDKClient(company_key="SEPID", actor_user_id=ACTOR)
    try:
        respuesta = _send_stock_comprobantes(cliente, [item], phase="regularizacion_mg1855_str")
    finally:
        cliente.close()
    print("RESPUESTA:", json.dumps(respuesta, ensure_ascii=False, default=str))
else:
    print("SIMULACIÓN: no se mandó nada. Para mandarlo, APLICAR=1.")
