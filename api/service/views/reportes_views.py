import json
import logging

from django.http import HttpResponse
from rest_framework import permissions
from django.db import transaction
from rest_framework.response import Response
from rest_framework.views import APIView

from .helpers import _set_audit_user, exec_void, q, require_roles
from ..release_gate import (
    ESTADOS_SALIDA_YA_EMITIDA,
    MOTIVO_BLOQUEO_DEVOLUCION_DEMO,
    devolucion_demo_bloquea_salida,
    motivo_del_bloqueo,
    presupuesto_bloquea_salida,
    retorno_propio_bloquea_salida,
)
from ..rejected_budget import get_rejected_quote_summary, get_stored_rejected_budget_fields, has_rejected_budget_charge_schema
from ..bejerman_sync import (
    enqueue_client_ready_transfer_for_ingreso,
    enqueue_demo_ready_transfer_for_ingreso,
    enqueue_stock_transfer_for_ingreso,
    ingreso_is_demo_return,
    ingreso_targets_rental_stock,
)
from ..delivery_orders import ensure_service_release_order_for_ingreso
from ..derivations import active_derivation_block_payload, get_active_derivation
from ..pdf import combine_exit_order_pdfs, render_remito_salida_pdf, render_remito_derivacion_pdf
from ..notifications import notify_ingreso_liberado
from ..repair_ready_notifications import resolve_remito_pending_notifications
from ..service_order_billing import notify_service_order_ready_to_bill

logger = logging.getLogger(__name__)

# Nombres de los headers con los que el lote informa qué salió y qué no.
_HEADER_EMITIDOS = "X-Nexora-Remitos-Emitidos"
_HEADER_FALLIDOS = "X-Nexora-Remitos-Fallidos"

# El control se importa de `service/release_gate.py`, el mismo módulo que leen las colas, para que
# lo que la lista muestra y lo que esta view acepta no puedan separarse.


def _response_detail(response) -> str:
    try:
        data = getattr(response, "data", None)
        if isinstance(data, dict):
            return str(data.get("detail") or "")
    except Exception:
        pass
    return ""


def _parse_ingreso_ids(raw_ids: str, *, max_ids: int = 100) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    for raw in (raw_ids or "").split(","):
        value = (raw or "").strip()
        if not value:
            continue
        try:
            ingreso_id = int(value)
        except (TypeError, ValueError):
            raise ValueError("Parámetro 'ids' inválido")
        if ingreso_id <= 0:
            raise ValueError("Parámetro 'ids' inválido")
        if ingreso_id in seen:
            continue
        seen.add(ingreso_id)
        ids.append(ingreso_id)
    if not ids:
        raise ValueError("Parámetro 'ids' requerido")
    if len(ids) > max_ids:
        raise ValueError(f"Demasiados ingresos (máximo {max_ids})")
    return ids


def _merge_pdf_documents(documents: list[bytes]) -> bytes:
    pdfs = [bytes(doc or b"") for doc in documents if doc]
    if not pdfs:
        return b""
    if len(pdfs) == 1:
        return pdfs[0]

    import fitz

    merged = fitz.open()
    try:
        for pdf in pdfs:
            src = fitz.open(stream=pdf, filetype="pdf")
            try:
                merged.insert_pdf(src)
            finally:
                src.close()
        return merged.tobytes(garbage=4, deflate=True)
    finally:
        merged.close()


class RemitoSalidaPdfView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def get(self, request, ingreso_id: int):
        require_roles(request, ["jefe", "admin", "recepcion","jefe_veedor"])
        _set_audit_user(request)

        # El bloqueo del ingreso serializa las liberaciones y el cierre del presupuesto.
        cur_row = q(
            """
            SELECT i.resolucion,
                   i.estado,
                   COALESCE(i.presupuesto_estado::text, '') AS presupuesto_estado,
                   COALESCE(i.motivo::text, '') AS motivo,
                   i.remito_ingreso,
                   LOWER(COALESCE(to_jsonb(i)->>'cambio_destino_viejo', '')) AS cambio_destino_viejo,
                   COALESCE((to_jsonb(i)->>'cambio_sin_entrega')::boolean, FALSE) AS cambio_sin_entrega,
                   (SELECT o.order_number
                      FROM delivery_order_received_devices r
                      JOIN delivery_orders o ON o.id = r.order_id
                     WHERE r.ingreso_id = i.id
                       AND r.discarded_at IS NULL
                       AND r.applied_at IS NULL
                     ORDER BY r.created_at DESC
                     LIMIT 1) AS cambio_orden_pendiente,
                   i.id AS ingreso_id
              FROM ingresos i
             WHERE i.id=%s
               FOR UPDATE OF i
            """,
            [ingreso_id],
            one=True,
        )
        if not cur_row:
            return Response(status=404)
        estado_actual = (cur_row["estado"] or "").lower()
        # Un equipo tomado en parte de pago ya es nuestro: su comprobante se imprime cuando
        # haga falta, sin liberar ni entregar nada.
        toma_aplicada = cur_row.get("cambio_destino_viejo") in ("mg", "venta", "desguace")
        reprint_requested = str(request.query_params.get("reprint") or "").strip().lower() in {"1", "true", "yes"}
        if reprint_requested:
            # `vendido_pendiente_entrega` va acá igual que en el resto del método (ver los
            # cortes de más abajo): la orden ya se emitió, así que reimprimirla es válido.
            if estado_actual not in ESTADOS_SALIDA_YA_EMITIDA and not toma_aplicada:
                return Response(
                    {"detail": "La orden de salida solo puede reimprimirse después de haber sido emitida."},
                    status=409,
                )
            pdf_bytes, fname = render_remito_salida_pdf(ingreso_id, printed_by=getattr(request.user, "nombre", ""))
            resp = HttpResponse(pdf_bytes, content_type="application/pdf")
            resp["Content-Disposition"] = f'inline; filename="{fname}"'
            return resp

        derivacion_activa = get_active_derivation(ingreso_id)
        if derivacion_activa:
            return Response(active_derivation_block_payload(derivacion_activa), status=409)

        # Un equipo que el cliente deja en parte de pago no sale por su orden de salida: la OS
        # se cierra con el RT de su orden de cambio, o cuando se define el destino de la parte
        # de pago. Va antes del presupuesto porque es lo que hay que resolver primero.
        from ..toma_equipos import mensaje_bloqueo_toma

        bloqueo_toma = mensaje_bloqueo_toma(
            orden_pendiente=cur_row.get("cambio_orden_pendiente"),
            sin_entrega=cur_row.get("cambio_sin_entrega"),
            destino=cur_row.get("cambio_destino_viejo"),
        )
        if bloqueo_toma:
            return Response({"detail": bloqueo_toma, "code": "DEVICE_SWAP_PENDING"}, status=409)

        # La devolución de una demo es nuestra: no se libera, vuelve a VAL. Va antes que el
        # presupuesto porque es la respuesta definitiva: con el presupuesto pendiente, el
        # mensaje de presupuesto empujaba a emitir uno para un equipo que no sale.
        if devolucion_demo_bloquea_salida(estado_actual, cur_row.get("motivo")):
            return Response(
                {"detail": MOTIVO_BLOQUEO_DEVOLUCION_DEMO, "code": "devolucion_demo"},
                status=409,
            )

        if retorno_propio_bloquea_salida(estado_actual, cur_row.get("motivo"), cur_row.get("remito_ingreso")):
            return Response(
                {"detail": "El equipo ingresó con RDN y es propio. No corresponde liberarlo para retiro.", "code": "equipo_propio"},
                status=409,
            )

        # Este es el único punto por el que pasan todas las liberaciones -el lote delega
        # en esta misma vista-, así que el corte del presupuesto sin aprobar va acá y no
        # en cada cola.
        if presupuesto_bloquea_salida(
            estado_actual,
            cur_row.get("presupuesto_estado"),
        ):
            return Response(
                {
                    "detail": motivo_del_bloqueo(cur_row.get("presupuesto_estado")),
                    "code": "presupuesto_sin_aprobar",
                },
                status=409,
            )

        es_venta_pendiente = estado_actual == "vendido_pendiente_entrega"
        # Cambio de equipo: bajo esta OS no sale nada para el cliente. El equipo que trajo
        # queda en SEPID (parte de pago) y el que se lleva sale por su propia orden de
        # entrega, con remito RT y factura. Por eso no se mueve el stock al cliente ni se
        # emite el RSS: antes se hacían las dos cosas con la serie del equipo equivocado.
        # No alcanza con mirar `resolucion`: la parte de pago sin permuta sobrevive a que
        # el técnico marque 'reparado' (al equipo tomado se lo repara igual), y si el corte
        # se perdiera esta OS emitiría un RSS por un equipo que ya es nuestro.
        from .ingresos_views import ingreso_tiene_cambio_de_equipo

        es_cambio_de_equipo = ingreso_tiene_cambio_de_equipo(ingreso_id)
        resolution_by_state = {
            "reparado": "reparado",
            "controlado_sin_defecto": "no_se_encontro_falla",
            "no_se_repara": "no_reparado",
        }
        auto_resolution = resolution_by_state.get(estado_actual)
        if not cur_row["resolucion"] and auto_resolution:
            exec_void(
                """
                UPDATE ingresos
                   SET resolucion = %s
                 WHERE id=%s AND (resolucion IS NULL OR btrim(resolucion)='')
                """,
                [auto_resolution, ingreso_id],
            )
            cur_row["resolucion"] = auto_resolution
        if not cur_row["resolucion"] and cur_row["estado"] != 'liberado' and not es_venta_pendiente:
            return Response({"detail": "No se puede liberar sin resolución"}, status=409)

        if cur_row["resolucion"] == "presupuesto_rechazado" and has_rejected_budget_charge_schema():
            stored_fields = get_stored_rejected_budget_fields(ingreso_id)
            if stored_fields.get("presupuesto_rechazado_cobro_neto") is None:
                return Response(
                    {"detail": "No se puede imprimir la orden de salida sin definir el cobro neto del presupuesto rechazado."},
                    status=409,
                )
            latest_rejected_quote = get_rejected_quote_summary(ingreso_id)
            latest_rejected_quote_id = latest_rejected_quote.get("quote_id") if latest_rejected_quote else None
            if latest_rejected_quote_id != stored_fields.get("presupuesto_rechazado_quote_id"):
                exec_void(
                    """
                    UPDATE ingresos
                       SET presupuesto_rechazado_quote_id=%s
                     WHERE id=%s
                    """,
                    [latest_rejected_quote_id, ingreso_id],
                )

        # Marcar 'liberado' y registrar evento para fecha_listo
        exec_void(
            """
          UPDATE ingresos
             SET estado = 'liberado'
           WHERE id=%s AND estado NOT IN ('entregado','baja','vendido_pendiente_entrega','vendido_entregado')
        """,
            [ingreso_id],
        )
        try:
            uid = getattr(getattr(request, "user", None), "id", None) or getattr(request, "user_id", None)
            # Aislar en savepoint; si falla no deja la conexión abortada
            with transaction.atomic():
                exec_void(
                    """
                    INSERT INTO ingreso_events (ticket_id, a_estado, usuario_id, comentario)
                    SELECT %s, 'liberado', %s, 'Orden de salida impresa'
                    WHERE NOT EXISTS (
                        SELECT 1 FROM ingreso_events
                         WHERE ingreso_id=%s AND a_estado='liberado'
                    )
                      AND NOT EXISTS (
                        SELECT 1 FROM ingresos
                         WHERE id=%s AND estado IN ('vendido_pendiente_entrega','vendido_entregado')
                    )
                    """,
                    [ingreso_id, uid, ingreso_id, ingreso_id],
                )
        except Exception:
            # No bloquear la impresión del remito si falla la auditoría de eventos
            pass

        if not es_cambio_de_equipo and estado_actual not in (
            "entregado",
            "baja",
            "vendido_pendiente_entrega",
            "vendido_entregado",
        ):
            try:
                with transaction.atomic():
                    uid = getattr(getattr(request, "user", None), "id", None) or getattr(request, "user_id", None)
                    if ingreso_targets_rental_stock(ingreso_id):
                        enqueue_stock_transfer_for_ingreso(ingreso_id, actor_user_id=uid)
                    elif ingreso_is_demo_return(ingreso_id):
                        enqueue_demo_ready_transfer_for_ingreso(ingreso_id, actor_user_id=uid)
                    else:
                        enqueue_client_ready_transfer_for_ingreso(ingreso_id, actor_user_id=uid)
            except Exception:
                pass

        try:
            if not es_venta_pendiente:
                notify_ingreso_liberado(ingreso_id)
        except Exception:
            logger.exception(
                "No se pudo crear la notificación de equipo liberado",
                extra={"ingreso_id": ingreso_id},
            )

        # La salida ya está impresa: los avisos de "falta imprimir el remito" de
        # esta OS dejan de ser pendientes y no tienen que seguir ocupando la
        # campana.
        try:
            resolve_remito_pending_notifications(ingreso_id)
        except Exception:
            logger.exception(
                "No se pudieron cerrar los avisos pendientes de orden de salida",
                extra={"ingreso_id": ingreso_id},
            )

        try:
            if not es_venta_pendiente and not es_cambio_de_equipo:
                with transaction.atomic():
                    ensure_service_release_order_for_ingreso(ingreso_id, getattr(getattr(request, "user", None), "id", None))
        except Exception:
            pass

        try:
            if not es_venta_pendiente:
                notify_service_order_ready_to_bill(
                    ingreso_id,
                    request=request,
                    actor_name=getattr(getattr(request, "user", None), "nombre", ""),
                )
        except Exception:
            logger.exception(
                "No se pudo avisar que la OS quedó lista para facturar",
                extra={"ingreso_id": ingreso_id},
            )

        pdf_bytes, fname = render_remito_salida_pdf(ingreso_id, printed_by=getattr(request.user, "nombre", ""))
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp


class RemitosSalidaBulkPdfView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        require_roles(request, ["jefe", "admin", "recepcion", "jefe_veedor"])
        try:
            ingreso_ids = _parse_ingreso_ids(request.GET.get("ids") or "")
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)

        # Prevalidar el lote completo antes de liberar la primera OS. Si la
        # derivada apareciera más adelante en el lote, la ejecución secuencial
        # anterior ya habría mutado las OS previas y el 409 llegaría tarde.
        derivaciones_activas = []
        for ingreso_id in ingreso_ids:
            derivacion = get_active_derivation(ingreso_id)
            if derivacion:
                derivaciones_activas.append((ingreso_id, derivacion))
        if derivaciones_activas:
            ingreso_id, derivacion = derivaciones_activas[0]
            payload = active_derivation_block_payload(derivacion)
            payload.update(
                {
                    "ingreso_id": ingreso_id,
                    "ingresos_derivados": [item[0] for item in derivaciones_activas],
                }
            )
            return Response(payload, status=409)

        # Con skip_errors la OS que falla se saltea en vez de cortar el lote. Sin
        # el flag el comportamiento es el de siempre (fail-fast), porque liberar
        # ya no tiene vuelta atrás: cortar dejaba liberadas las anteriores y sin
        # PDF, y quien pedía el lote no se enteraba de cuáles habían salido.
        skip_errors = str(request.GET.get("skip_errors") or "").strip().lower() in {"1", "true", "yes"}

        documents = []
        emitidos: list[int] = []
        fallidos: list[dict] = []
        single_view = RemitoSalidaPdfView()
        for ingreso_id in ingreso_ids:
            response = single_view.get(request, ingreso_id)
            status_code = getattr(response, "status_code", 500)
            if status_code != 200:
                detail = _response_detail(response)
                if not skip_errors:
                    suffix = f": {detail}" if detail else ""
                    return Response(
                        {"detail": f"No se pudo generar el remito de salida de OS {ingreso_id}{suffix}"},
                        status=status_code,
                    )
                fallidos.append(
                    {
                        "id": ingreso_id,
                        "status": status_code,
                        "detail": detail or f"No se pudo generar el remito de salida de OS {ingreso_id}",
                    }
                )
                continue
            documents.append(response.content)
            emitidos.append(ingreso_id)

        if not documents:
            return Response(
                {
                    "detail": "No se pudo generar ninguna orden de salida.",
                    "fallidos": fallidos,
                },
                status=409,
            )

        merged_pdf = combine_exit_order_pdfs(documents)
        resp = HttpResponse(merged_pdf, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="Remitos_salida_{len(emitidos)}_OS.pdf"'
        if skip_errors:
            # ensure_ascii deja el JSON en ASCII puro: los headers HTTP no
            # toleran los acentos que traen los mensajes de error en castellano.
            resp[_HEADER_EMITIDOS] = ",".join(str(value) for value in emitidos)
            resp[_HEADER_FALLIDOS] = json.dumps(fallidos, ensure_ascii=True)
            resp["Access-Control-Expose-Headers"] = f"{_HEADER_EMITIDOS}, {_HEADER_FALLIDOS}"
        return resp


class RemitoDerivacionPdfView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, ingreso_id: int, deriv_id: int):
        require_roles(request, ["jefe", "admin", "recepcion", "jefe_veedor", "tecnico"])
        _set_audit_user(request)

        row = q(
            "SELECT id FROM equipos_derivados WHERE id=%s AND ingreso_id=%s",
            [deriv_id, ingreso_id],
            one=True,
        )
        if not row:
            return Response({"detail": "Derivación no encontrada"}, status=404)

        pdf_bytes, fname = render_remito_derivacion_pdf(ingreso_id, deriv_id, printed_by=getattr(request.user, "nombre", ""))
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp


__all__ = ['RemitoSalidaPdfView', 'RemitosSalidaBulkPdfView', 'RemitoDerivacionPdfView']
