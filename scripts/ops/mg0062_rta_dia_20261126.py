"""MG 0062 (BPAP Philips, partida M003718740): alta de alquiler a DIA que nunca se hizo (26/11/2026).

El equipo es nuestro y se le entregó a DIA el 27/10/2026 con el RSS 00004-00005546, que es un
remito de reparación (operación REP), no de alquiler. Volvió el 18/11/2026 con el RDA
00004-00005712 (ALQ). La consulta de cobranzas de equipos alquilados suma los comprobantes ALQ con
stock: sin alta, ese RDA quedó como una fila en -1 para DIA.

Este RTA regulariza el alta:
- operación ALQ y la misma descripción del renglón del RDA («BPAP Philips Respironics Resmart
  Serie M»), para que la consulta de cobranzas los agrupe en la misma fila y quede en 0;
- sale de STL, donde quedó una unidad de más: el traslado a la estantería del 29/10 hizo un ENT
  en STL mientras el equipo estaba en DIA. Después del RTA, STL queda en 0 y STR en 1 (el equipo
  está en STR desde que volvió).

Se arma con las mismas piezas que la emisión de remitos de alquiler de las órdenes de entrega
(`build_delivery_remito_comprobante` con el perfil RTA/ALQ/STL, punto 00004, numera S, emite E).

Sin APLICAR=1 sólo muestra el comprobante. Con APLICAR=1 exige el WSDL de producción y que la
partida siga sin alta ALQ (lo verifica el operador por SQL antes de correrlo).
Reversión: anular el RTA en Bejerman.

Se emitió el 26/11/2026 como RTA R 00004-00005761. El 27/11/2026, a pedido del usuario, se llevó
a la fecha del RDA (18/11/2026), con leyendas que aclaran que se emitió solo como compensación:
`sql/ops/rta5761_mg0062_fecha_20261127_aplicar.sql`. Si hay que repetir algo parecido, consultar
antes la fecha en vez de usar la del día.
"""
import json
import os
from uuid import uuid4

from django.conf import settings
from django.utils import timezone

from service.bejerman_sdk import (
    BejermanSDKClient,
    build_delivery_remito_comprobante,
    delivery_remito_config,
    parse_remito_response,
    resolve_customer_document_fields,
)

PARTIDA = "M003718740"
ARTICULO = "1104018"
DESCRIPCION = "BPAP Philips Respironics Resmart Serie M"  # renglón del RDA 00004-00005712
MG = "MG 0062"
CLIENTE = "DIA"
CLIENTE_NOMBRE = "DIAGNOSTIC MEDIC S.A."
LEYENDA = "\n".join(
    [
        "Se entrega en Alquiler",
        "Regulariza la entrega del 27/10/2026",
        "hecha con el RSS 00004-00005546.",
    ]
)

profile = {"type": "RTA", "operation": "ALQ", "deposit": "STL", "pointOfSale": "00004"}
request = {
    "groupId": f"regularizacion-mg0062-{uuid4()}",
    "companyKey": "SEPID",
    "issueDate": timezone.localdate().isoformat(),
    "customerCode": CLIENTE,
    "customerName": CLIENTE_NOMBRE,
    "priceCurrency": "ARS",
    "exchangeRate": 1,
    "sellerCode": "ADM",
    "paymentTermCode": "30",
    "notes": f"Regularización alta de alquiler {MG} - RSS 00004-00005546",
    "orders": [
        {
            "id": "regularizacion-mg0062",
            "orderNumber": "",
            "deliveryType": "rental",
            "remitoGeneralLegend": LEYENDA,
            "equipmentSerial": PARTIDA,
            "items": [
                {
                    "articleCode": ARTICULO,
                    "articleName": DESCRIPCION,
                    "description": DESCRIPCION,
                    "quantity": 1,
                    "unitPrice": 0,
                    "priceCurrency": "ARS",
                    "discountPercent": 0,
                    "partida": PARTIDA,
                    "equipmentSerial": PARTIDA,
                    "equipmentInternalNumber": MG,
                    "stockDepositCode": "STL",
                }
            ],
        }
    ],
}

aplicar = os.environ.get("APLICAR") == "1"
wsdl = str(getattr(settings, "BEJERMAN_WSDL_URL", "") or "")
if aplicar and "TEST" in wsdl.upper():
    raise SystemExit("El WSDL apunta a TEST: este script es para producción.")

cliente = BejermanSDKClient(company_key="SEPID", allow_system_credentials=True)
try:
    customer_fields = resolve_customer_document_fields(cliente, CLIENTE)
    built = build_delivery_remito_comprobante(
        request,
        delivery_remito_config(profile),
        customer_fields,
        {ARTICULO: {"type": "1", "code": "", "rate": 0}},
    )
    comprobante = built["comprobante"]
    print("ENCABEZADO:", json.dumps(
        {k: v for k, v in comprobante.items() if k != "Comprobante_Items"}, ensure_ascii=False, default=str
    ))
    for item in comprobante.get("Comprobante_Items") or []:
        print("  RENGLÓN:", json.dumps({k: item.get(k) for k in (
            "Item_Tipo", "Item_CodigoArticulo", "Item_DescripArticulo", "Item_CantidadUM1",
            "Item_CantidadUM2", "Item_Deposito", "Item_Partida", "Item_PrecioUnitario",
        )}, ensure_ascii=False))
    if not aplicar:
        print("SIMULACIÓN: no se mandó nada. Para mandarlo, APLICAR=1.")
    else:
        respuesta = cliente.ingresar_comprobante_ventas_json(
            comprobante,
            circuito="VENTAS",
            operacion="IngresarComprobanteJSON",
            numera_flex="S",
            emite_reg="E",
        )
        print("RESPUESTA:", json.dumps(parse_remito_response(respuesta), ensure_ascii=False, default=str))
finally:
    cliente.close()
