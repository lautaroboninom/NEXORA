"""Registra el RDA de papel R 00001-00026770 (SIMPLE SALUD) para las OS 29957 y 29958.

El registro estándar falla porque su ENT previo usa el origen NEXORA-ING-<OS>, que ya consumió
la emisión del 16/11 (el RDA a SIED que después se borró). Se da de alta el stock con un origen
nuevo, como `force_stock_entry_for_ingreso`, y después se registra el RDA.
"""

import zlib

from django.conf import settings
from django.utils import timezone

from service.bejerman_ris import (
    BejermanRisError,
    BejermanSDKClient,
    _apply_bejerman_partida_articles,
    _build_batch_payload,
    _clean,
    _payload_equipment_items,
    _register_stock_entry_item,
    _register_target_deposit,
    _row_for_ingreso,
    _stock_partida_positive,
    _verify_register_stock_entries,
    is_ok_response,
    register_ris_batch,
    resolve_equipment_partida,
)

IDS = [29957, 29958]
USER_ID = 2

payload = _build_batch_payload(IDS)
assert payload.get("customerCode") == "SIMPLE", payload.get("customerCode")
client = BejermanSDKClient(company_key=payload["companyKey"], actor_user_id=USER_ID)
payload = _apply_bejerman_partida_articles(payload, client)
deposit = _register_target_deposit(payload)
issue_date = payload.get("issueDate") or timezone.localdate().isoformat()

entries, partidas = [], []
for ingreso_id, equipment in zip(IDS, _payload_equipment_items(payload)):
    partida = _clean(resolve_equipment_partida(equipment))
    if not partida:
        raise SystemExit(f"Sin partida para la OS {ingreso_id}")
    if _stock_partida_positive(client, partida, deposit):
        print("YA_POSITIVA", ingreso_id, partida, deposit)
        continue
    origin = f"NEXORA-FORCEENT-{ingreso_id}-{partida}-{timezone.now().strftime('%Y%m%d%H%M%S')}"
    number = f"{90000000 + (zlib.crc32(origin.encode('utf-8')) % 10000000):08d}"
    entries.append(
        _register_stock_entry_item(equipment, partida=partida, deposit=deposit, issue_date=issue_date, number=number)
    )
    partidas.append(partida)
    print("ENT", ingreso_id, partida, deposit, number, equipment.get("articleCode"))

if entries:
    numera_flex = _clean(getattr(settings, "BEJERMAN_STOCK_NUMERA_FLEX", "N")) or "N"
    response = client.ingresar_lista_comprobantes_stock_json(entries, numera_flex=numera_flex)
    if not is_ok_response(response):
        raise SystemExit(f"Bejerman rechazó el alta de stock: {response}")
    _verify_register_stock_entries(client, partidas, deposit)
    print("STOCK_OK", partidas)

try:
    row = register_ris_batch(IDS, "RDA R 00001-00026770", user_id=USER_ID)
    print("RESULTADO", row.get("status"), row.get("remito_number"), row.get("customer_code"), row.get("customer_name"))
except BejermanRisError as exc:
    print("ERROR_BEJERMAN", exc)

for ingreso_id in IDS:
    r = _row_for_ingreso(ingreso_id) or {}
    print(
        "FILA", ingreso_id, r.get("id"), r.get("status"), r.get("document_mode"), r.get("remito_number"),
        r.get("customer_code"), r.get("customer_name"), r.get("pdf_status"), (r.get("last_error") or "")[:200],
    )
