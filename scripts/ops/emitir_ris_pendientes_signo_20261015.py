"""Remitos de ingreso que nunca se emitieron: el equipo está en el taller y su STR está en 0.

Diagnóstico 15/10/2026 (caso OS 29815, videolaringoscopio de MEDIBEL, partida 20250626009):
  - Hasta el rebuild de hoy a las 12:18 el RIS viajaba con +1, que para Bejerman es una SALIDA de
    STR (ver nexora-ris-signo-positivo-sale-de-str). Estos RIS fallaron con "No hay stock suficiente"
    o quedaron "sin confirmación" después de la recuperación ENT/SAL, que se netea a cero.
  - En Bejerman no hay ningún RIS/RDA con estas partidas desde su ingreso (SegDetV revisado hoy):
    reemitir no duplica nada. Igual lo vuelve a verificar `_ensure_equipment_remito_not_duplicated`.
  - El código desplegado ya manda el RIS en -1: entra a STR.

OS: 29815 (Valentín) y 29771 (Valentín) en `failed_review`; 29879 (Valentín) y el lote 29880/29881
(Matías Sánchez) en `failed`; el lote RDA 29850/29851 (Ezequiel Merino) falla con "No hay stock
ingresado para el artículo 1199061": el artículo no tiene ninguna fila de stock y la recuperación sólo
cubre ese texto para el RIS. Para el RDA se hace antes lo mismo que haría la recuperación: ENT/SAL de
cada partida en STR, que crea la fila del artículo y la partida en 0.

Cada emisión sale con la credencial de quien la intentó (igual que si lo reintentara desde la hoja).

Correr dentro del contenedor de producción:
    docker exec -i nexora-api python manage.py shell < emitir_ris_pendientes_signo_20261015.py
Por defecto es una prueba (arma los comprobantes y corre el preflight, no envía nada); APPLY=1 emite.
"""
import os

from service.bejerman_ris import (
    _build_payload,
    _ingreso_context,
    _row_for_ingreso,
    emit_or_get_ris,
    preflight_ris_for_ingresos,
)
from service.bejerman_sdk import sdk_signed_article_quantity
from service.bejerman_stock_corrections import (
    _group_stock,
    _stock_rows_for_serial,
    build_stock_correction_sal_payload,
)
from service.bejerman_sync import BejermanSDKClient, validate_bejerman_config

APPLY = os.environ.get("APPLY") == "1"

# (OS que dispara la emisión, OS del lote, usuario que la intentó, reemitir aunque esté en revisión)
# La OS 29771 (M1A23626094, de MG BIO) queda afuera: el preflight la frena porque el cliente de la
# OS tiene código «MGB», que no existe en Bejerman SEPID (ahí MG BIO es «MGBIO»). Es un dato del
# maestro de clientes y se corrige aparte.
EMISIONES = [
    (29815, [29815], 1003, True),
    (29879, [29879], 1003, False),
    (29880, [29880, 29881], 1152, False),
    (29850, [29850, 29851], 1002, False),
]
# RDA de artículos sin fila de stock: ENT/SAL previo por partida, cada una con su artículo.
PRECONDICION_FILA = {29850: [("4752-12", "1199061"), ("2280-73", "1199004")]}


def stock(client, serial):
    groups = _group_stock(_stock_rows_for_serial(client.stock_by_deposit_partida("", serial), serial))
    return sorted((g["articulo"], g["deposito"], float(g["cantidad"])) for g in groups if float(g["cantidad"]) != 0)


validate_bejerman_config()
validate_bejerman_config(comprobante="BEJERMAN_STOCK_CORRECTION_COMPROBANTE")
lector = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
print("MODO:", "APLICAR" if APPLY else "PRUEBA (no envía nada)")

for os_disparo, lote, usuario, forzar in EMISIONES:
    print(f"\n== OS {lote} (usuario {usuario})")
    fila = _row_for_ingreso(os_disparo) or {}
    print("   estado RIS en NEXORA:", fila.get("status"), "| remito:", fila.get("remito_number") or "-")
    if fila.get("status") == "generated":
        print("   SALTEADO: ya está emitido")
        continue
    seriales = []
    for ingreso_id in lote:
        payload = _build_payload(_ingreso_context(ingreso_id))
        perfil = payload.get("documentProfile") or {}
        equipo = payload.get("equipment") or {}
        seriales.append(equipo.get("serial"))
        print(
            f"   OS {ingreso_id}: {perfil.get('type')} depósito {perfil.get('deposit')} cliente {payload.get('customerCode')}"
            f" | partida {equipo.get('serial')} art {equipo.get('articleCode')}"
            f" | renglón {sdk_signed_article_quantity(perfil.get('type'), 1)} | fecha {payload.get('issueDate')}"
        )
    for serial in dict.fromkeys(seriales):
        print(f"   stock antes {serial}:", stock(lector, serial) or "sin stock")
    preflight = preflight_ris_for_ingresos(lote, user_id=usuario)
    print("   preflight can_emit:", preflight.get("can_emit"), "| bloqueos:",
          [b.get("message") or b.get("code") for b in (preflight.get("blockers") or preflight.get("issues") or [])][:5])
    if not APPLY:
        continue
    for seq, (serial, articulo) in enumerate(PRECONDICION_FILA.get(os_disparo, []), 1):
        for tipo, cantidad in (("ENT", 1), ("SAL", -1)):
            mov = build_stock_correction_sal_payload(
                numero_serie=serial, articulo=articulo, deposito="STR", cantidad=1,
                run_id=f"FILA{os_disparo}{tipo}", sequence=seq,
            )
            mov[0]["Comprobante_Tipo"] = tipo
            mov[0]["Comprobante_CantidadUM1"] = cantidad
            mov[0]["Comprobante_CantidadUM2"] = cantidad
            mov[0]["Comprobante_IdOrigen"] = f"NEXORA-FILA-{tipo}-STR-OS{os_disparo}-{serial}"[:50]
            print("   precondición", tipo, serial, articulo, "->", str(lector.ingresar_lista_comprobantes_json(mov))[:50])
    try:
        resultado = emit_or_get_ris(os_disparo, user_id=usuario, force_reviewed_reissue=forzar)
        print("   EMITIDO:", resultado.get("remito_number"), "| estado:", resultado.get("status"))
    except Exception as exc:
        print("   ERROR:", type(exc).__name__, str(exc)[:400])
    for serial in dict.fromkeys(seriales):
        print(f"   stock después {serial}:", stock(lector, serial) or "sin stock")
