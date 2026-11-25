"""Resolución de la ficha física de un equipo, compartida por recepción y su preflight.

No abre conexiones ni modifica datos: quien llama inyecta la consulta y controla la
transacción. Las tildes y la capitalización no separan equipos; los tipos distintos sí.
"""

import re
import unicodedata

from .mg_codes import is_mg_code, normalize_mg_input, sql_is_mg_code, sql_mg_key


def equipment_type_key(value) -> str:
    text = " ".join(str(value or "").split()).casefold()
    return "".join(
        char for char in unicodedata.normalize("NFD", text)
        if unicodedata.category(char) != "Mn"
    )


def equipment_serial_key(value) -> str:
    return re.sub(r"[\s-]+", "", str(value or "")).upper()


def equipment_internal_key(value) -> str:
    return normalize_mg_input(value).upper()


def ingreso_identity_lock_keys(equipment):
    """Claves en un orden único para altas individuales y lotes completos."""
    equipment = equipment or {}
    keys = set()
    selected_id = _positive_id(equipment.get("device_id"))
    serial = equipment_serial_key(equipment.get("numero_serie") or equipment.get("serial"))
    internal = equipment_internal_key(equipment.get("numero_interno") or equipment.get("internalNumber"))
    if selected_id:
        keys.add(f"nexora.device.id:{selected_id}")
    if serial:
        keys.add(f"nexora.device.ns:{serial}")
    if internal:
        keys.add(f"nexora.device.mg:{internal}")
    return sorted(keys)


class DeviceIdentityConflict(Exception):
    def __init__(self, payload, status_code=409):
        self.payload = payload
        self.status_code = status_code
        super().__init__(payload.get("detail") or "La identidad del equipo es ambigua.")


def _positive_id(value):
    try:
        number = int(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def _summary(row):
    return {
        "id": row.get("id"),
        "device_id": row.get("id"),
        "tipo_equipo": row.get("tipo_equipo_efectivo") or "",
        "marca_id": row.get("marca_id"),
        "model_id": row.get("model_id"),
        "marca": row.get("marca") or "",
        "modelo": row.get("modelo") or "",
        "numero_serie": row.get("numero_serie") or "",
        "numero_interno": row.get("numero_interno") or "",
    }


def _conflict(code, detail, rows=(), *, selected=None, fields=None):
    candidates = [_summary(row) for row in rows]
    payload = {
        "conflict_type": code,
        "detail": detail,
        "candidates": candidates,
        "device_candidates": candidates,
    }
    if selected:
        payload["device_id"] = selected["id"]
        payload["current_device"] = _summary(selected)
        payload["numero_serie"] = selected.get("numero_serie") or ""
    if fields:
        payload["fields"] = fields
    raise DeviceIdentityConflict(payload)


def _identity_type_key(row, equipment, type_key):
    """Tipo con el que se compara la ficha ya elegida.

    Quien llama toma el tipo del modelo del catálogo. Si el ingreso conserva el modelo de la
    ficha y el tipo que llega es justamente el de ese modelo, nadie lo eligió: manda el tipo
    guardado en la ficha, que es el que muestra la pantalla. En el catálogo, el «CPAP G1» de
    BMC figura como calentador humidificador, y desde que se compara el tipo sus CPAP no se
    podían volver a ingresar (25/11/2026). Declarar otro equipo con la misma serie mantiene la
    comparación estricta.
    """
    stored_type = equipment_type_key(row.get("tipo_equipo_efectivo"))
    if not stored_type or equipment.get("otro_equipo_mismo_ns"):
        return type_key
    stored_model = _positive_id(row.get("model_id"))
    received_model = _positive_id(equipment.get("modelo_id") or equipment.get("model_id"))
    if not stored_model or stored_model != received_model:
        return type_key
    if type_key != equipment_type_key(row.get("modelo_tipo_equipo")):
        return type_key
    return stored_type


def _validate_selected(row, equipment, *, serial_key, internal_key, type_key, rows):
    fields = {}
    stored_serial = equipment_serial_key(row.get("numero_serie"))
    stored_internal = equipment_internal_key(row.get("numero_interno"))
    stored_type = equipment_type_key(row.get("tipo_equipo_efectivo"))
    checks = [
        ("numero_serie", stored_serial, serial_key, row.get("numero_serie"), equipment.get("numero_serie")),
        ("numero_interno", stored_internal, internal_key, row.get("numero_interno"), equipment.get("numero_interno")),
        ("tipo_equipo", stored_type, type_key, row.get("tipo_equipo_efectivo"), equipment.get("tipo_equipo")),
        ("marca_id", _positive_id(row.get("marca_id")), _positive_id(equipment.get("marca_id")), row.get("marca_id"), equipment.get("marca_id")),
        ("modelo_id", _positive_id(row.get("model_id")), _positive_id(equipment.get("modelo_id") or equipment.get("model_id")), row.get("model_id"), equipment.get("modelo_id") or equipment.get("model_id")),
    ]
    for field, current_key, received_key, current, received in checks:
        if current_key and received_key and current_key != received_key:
            fields[field] = {"current": current, "received": received}
    # Con devices.marca_id vacío, la marca de la ficha es la de su modelo. Si la ficha tiene marca
    # propia, ya se comparó arriba: que su modelo sea de otra marca en el catálogo es un error de
    # datos que recepción no puede corregir, y frenaba fichas autocompletadas sin tocar.
    model_brand = _positive_id(row.get("modelo_marca_id"))
    input_brand = _positive_id(equipment.get("marca_id"))
    if not _positive_id(row.get("marca_id")) and model_brand and input_brand and model_brand != input_brand:
        fields["marca_id"] = {"current": model_brand, "received": input_brand}
    if fields:
        _conflict(
            "DEVICE_DATA_MISMATCH",
            "Los datos cargados para este equipo no coinciden con su ficha.",
            rows, selected=row, fields=fields,
        )
    return row


def resolve_ingreso_device(equipment, *, query, tipo_equipo="", allow_control=False):
    """Devuelve una ficha existente o ``None`` si corresponde crear una nueva.

    Un ID explícito o un MG único permiten elegir entre duplicados históricos. Sin
    esa evidencia, varias fichas equivalentes requieren resolver la ambigüedad.
    """
    equipment = dict(equipment or {})
    effective_input_type = str(tipo_equipo or equipment.get("tipo_equipo") or "").strip()
    equipment["tipo_equipo"] = effective_input_type
    serial = str(equipment.get("numero_serie") or equipment.get("serial") or "").strip()
    internal = str(equipment.get("numero_interno") or equipment.get("internalNumber") or "").strip()
    equipment["numero_serie"] = serial
    equipment["numero_interno"] = internal
    serial_key = equipment_serial_key(serial)
    internal_key = equipment_internal_key(internal)
    type_key = equipment_type_key(effective_input_type)
    requested_id = _positive_id(equipment.get("device_id"))
    if equipment.get("device_id") and not requested_id:
        _conflict("DEVICE_DATA_MISMATCH", "La ficha seleccionada del equipo no es válida.")

    conditions, params = [], []
    if requested_id:
        conditions.append("d.id=%s")
        params.append(requested_id)
    if serial_key:
        conditions.append("REPLACE(REPLACE(UPPER(d.numero_serie),' ',''),'-','') = %s")
        params.append(serial_key)
    if internal_key:
        if is_mg_code(internal_key):
            conditions.append(f"({sql_is_mg_code('d.numero_interno')} AND {sql_mg_key('d.numero_interno')} = {sql_mg_key('%s')})")
        else:
            conditions.append("UPPER(TRIM(COALESCE(d.numero_interno,''))) = %s")
        params.append(internal_key)
    control = str(equipment.get("n_de_control") or equipment.get("numero_control") or "").strip()
    if allow_control and control:
        conditions.append("UPPER(REPLACE(TRIM(COALESCE(d.n_de_control,'')), ' ', '')) = %s")
        params.append(control.replace(" ", "").upper())
    if not conditions:
        return None
    rows = query(
        f"""
        SELECT d.*,
               COALESCE(NULLIF(TRIM(d.tipo_equipo),''), NULLIF(TRIM(m.tipo_equipo),''), '') AS tipo_equipo_efectivo,
               COALESCE(m.nombre,'') AS modelo,
               COALESCE(m.tipo_equipo,'') AS modelo_tipo_equipo,
               m.marca_id AS modelo_marca_id,
               COALESCE(b.nombre,'') AS marca
          FROM devices d
          LEFT JOIN models m ON m.id=d.model_id
          LEFT JOIN marcas b ON b.id=COALESCE(d.marca_id,m.marca_id)
         WHERE {" OR ".join(f"({condition})" for condition in conditions)}
         ORDER BY d.id
        """,
        params,
    ) or []
    rows = [dict(row) for row in rows]
    # Mantener un contrato uniforme también para consultas inyectadas en pruebas.
    for row in rows:
        row.setdefault("tipo_equipo_efectivo", row.get("tipo_equipo") or "")
    serial_rows = [row for row in rows if serial_key and equipment_serial_key(row.get("numero_serie")) == serial_key]
    internal_rows = [row for row in rows if internal_key and equipment_internal_key(row.get("numero_interno")) == internal_key]

    selected = None
    if requested_id:
        selected = next((row for row in rows if _positive_id(row.get("id")) == requested_id), None)
        if not selected:
            _conflict("DEVICE_DATA_MISMATCH", "La ficha seleccionada del equipo ya no existe.", rows)
    elif internal_rows:
        if len(internal_rows) > 1:
            _conflict("DEVICE_IDENTITY_AMBIGUOUS", "Hay varias fichas con ese número interno. Seleccioná el equipo existente antes de ingresar.", internal_rows)
        selected = internal_rows[0]
    elif serial_rows:
        matches = [row for row in serial_rows if not type_key or equipment_type_key(row.get("tipo_equipo_efectivo")) == type_key]
        if not matches:
            # Misma serie y mismo modelo: es el mismo equipo aunque el catálogo le dé otro tipo a
            # ese modelo (ver _identity_type_key). El 25/11/2026, al sacarle el MG a un CPAP BMC
            # «CPAP G1», esta búsqueda no lo encontró y creó otra ficha cargada como humidificador.
            matches = [row for row in serial_rows if _identity_type_key(row, equipment, type_key) != type_key]
        unknown = [row for row in serial_rows if not equipment_type_key(row.get("tipo_equipo_efectivo"))]
        if equipment.get("otro_equipo_mismo_ns") and not matches and (unknown or not type_key):
            _conflict("DEVICE_IDENTITY_AMBIGUOUS", "La serie tiene una ficha sin tipo definido. Seleccioná la ficha existente antes de crear otra.", unknown or serial_rows)
        eligible = matches or unknown
        if len(eligible) > 1:
            _conflict("DEVICE_IDENTITY_AMBIGUOUS", "Hay varias fichas del mismo tipo con esta serie. Seleccioná el equipo existente antes de ingresar.", eligible)
        if eligible:
            selected = eligible[0]
        else:
            # La serie compartida no identifica por sí sola al equipo: si todos
            # los tipos conocidos son distintos, corresponde una ficha nueva.
            return None
    elif allow_control and control:
        control_key = control.replace(" ", "").upper()
        control_rows = [row for row in rows if str(row.get("n_de_control") or "").replace(" ", "").upper() == control_key]
        if len(control_rows) > 1:
            _conflict("DEVICE_IDENTITY_AMBIGUOUS", "Hay varias fichas con ese número de control. Seleccioná el equipo existente.", control_rows)
        selected = control_rows[0] if control_rows else None

    if not selected:
        return None
    type_key = _identity_type_key(selected, equipment, type_key)
    _validate_selected(selected, equipment, serial_key=serial_key, internal_key=internal_key, type_key=type_key, rows=rows)
    # Completar una serie o MG vacío tampoco puede ocupar la identidad de otra ficha.
    other_matches = [
        row for row in serial_rows
        if row["id"] != selected["id"] and equipment_type_key(row.get("tipo_equipo_efectivo")) == type_key
    ]
    if serial_key and other_matches and (
        not equipment_serial_key(selected.get("numero_serie"))
        or not equipment_type_key(selected.get("tipo_equipo_efectivo"))
    ):
        _conflict("NS_MG_MISMATCH", "La serie y el número interno identifican fichas diferentes. Revisá qué equipo estás ingresando.", rows, selected=selected)
    if internal_key and not equipment_internal_key(selected.get("numero_interno")) and any(row["id"] != selected["id"] for row in internal_rows):
        _conflict("NS_MG_MISMATCH", "El número interno ya pertenece a otra ficha del equipo.", rows, selected=selected)
    return selected
