"""Alta de repuestos en Bejerman SEPID tomando un artículo existente como modelo.

El alta queda registrada antes de enviarse y se confirma leyendo el maestro de artículos.
Una respuesta dudosa nunca se repite sola: se verifica, porque repetirla podría duplicar
el artículo. Cada intento nuevo vuelve a leer el maestro y se niega si el código ya existe.
"""
import hashlib
import json
import logging
import time

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError

from .bejerman_sdk import (
    BejermanSDKClient,
    BejermanSdkConfigError,
    BejermanSdkError,
    BejermanSdkResponseError,
    BejermanSdkTransportUnavailable,
    _json_param,
    records_from_response,
)
from . import repuestos_unidades
from .repuestos_bejerman_reader import validate_repuestos_environment
from .repuestos_bejerman_sync import code_key, factor_conversion, truth
from .repuestos_stock import execute, json_value, query, stock_lock


logger = logging.getLogger(__name__)

COMPANY_KEY = 'SEPID'
LARGO_CODIGO = 8
LARGO_DESCRIPCION = 50
ESTADOS_ABIERTOS = ('enviando', 'incierto')
INTENTOS_LECTURA = 3
PAUSA_LECTURA_SEGUNDOS = 1
ESPERA_VERIFICACION_SEGUNDOS = 120

# Datos del modelo que se muestran para revisar antes de crear el repuesto.
CAMPOS_REVISION = {
    'clase': 'Clase_Codigo',
    'proveedor': 'Proveedor_Codigo',
    'moneda': 'Art_CodMonedaPrecioBase',
    'tipo_cambio': 'Art_CodTipoCambioPrecioBase',
    'iva_compras': 'Art_CodTasaIVACompras',
    'iva_ventas': 'Art_CodTasaIVAVentas',
    'rubro_credito_fiscal': 'Art_CodRubroCreditoFiscal',
    'controla_stock': 'Art_ControlaStock',
    'controla_partida': 'Art_StockPorPartida',
    'deposito': 'Art_CodDeposito',
    'rubro': 'Art_CodDefinible1',
}

# Identifican al modelo, son precios o los completa el alta: nunca se copian del modelo.
CAMPOS_PROPIOS = frozenset({
    'Art_CodGenerico', 'Art_CodElemento1', 'Art_CodElemento2', 'Art_CodElemento3',
    'Art_CodGenericoAlternativo', 'Art_CodElemento1Alternativo', 'Art_CodElemento2Alternativo',
    'Art_CodElemento3Alternativo', 'Art_CodBarras', 'Art_CodReducido',
    'Art_DescripcionGeneral', 'Art_DescricpionAdicional', 'Art_DescripcionReducida',
    'Art_PrecioBase', 'Art_PrecioListaProveedor', 'Art_Bonif1Proveedor', 'Art_Bonif2Proveedor',
    'Art_Bonif3Proveedor', 'Art_NotasIngVta', 'Art_Foto', 'Art_CodDefinible2',
})


def alta_habilitada():
    return bool(getattr(settings, 'BEJERMAN_REPUESTOS_ALTA_ENABLED', False))


def _texto(value):
    return str(value if value is not None else '').strip()


def _cliente(user_id):
    return BejermanSDKClient(company_key=COMPANY_KEY, actor_user_id=user_id, allow_system_credentials=True)


def _leer_articulos(client):
    try:
        return records_from_response(client.list_articulos())
    except BejermanSdkError as exc:
        raise ValidationError(f'No se pudo leer el maestro de artículos de Bejerman: {exc}') from exc


def coincidencias(records, codigo):
    codigo = code_key(codigo)
    return [row for row in records if isinstance(row, dict) and code_key(row.get('Art_CodGenerico')) == codigo]


def articulo_unico(records, codigo):
    """El artículo con ese código y sin variantes; None si no existe."""
    matches = coincidencias(records, codigo)
    if not matches:
        return None
    if len(matches) != 1 or any(_texto(matches[0].get(f'Art_CodElemento{n}')) for n in (1, 2, 3)):
        raise ValidationError(f'El código {code_key(codigo)} tiene variantes o está repetido en Bejerman; revisalo allí.')
    return matches[0]


def huella_modelo(record):
    """Identifica la versión del modelo que se revisó: si cambia antes de crear, se vuelve a revisar."""
    canonical = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def resumen_modelo(record):
    campos = {}
    for key, source in CAMPOS_REVISION.items():
        value = record.get(source)
        campos[key] = _texto(value) if isinstance(value, str) else value
    return {
        'codigo': _texto(record.get('Art_CodGenerico')),
        'nombre': _texto(record.get('Art_DescripcionGeneral')),
        'campos': campos,
        'huella': huella_modelo(record),
    }


def clase_para_alta(unidad_ficha, modelo):
    """Clase del artículo nuevo según la unidad de la ficha.

    Un repuesto en metros (o en kilos) nace con esa clase aunque el modelo se cuente en
    unidades; uno en unidades conserva la clase del modelo, que no puede medirse de otra
    forma. None significa «la del modelo»."""
    unidad = repuestos_unidades.normalizar(unidad_ficha)
    if unidad in repuestos_unidades.CLASE_POR_UNIDAD:
        return repuestos_unidades.CLASE_POR_UNIDAD[unidad]
    clase_modelo = _texto(modelo.get('Clase_Codigo'))
    if repuestos_unidades.desde_clase(clase_modelo) != repuestos_unidades.UNIDAD:
        raise ValidationError(
            f'El artículo modelo tiene la clase «{clase_modelo}», que no se cuenta en unidades. '
            'Elegí otro modelo o cambiá la unidad de medida de la ficha.'
        )
    return None


def armar_alta(modelo, *, codigo, descripcion, subrubro, clase=None):
    """Ficha completa para AltaArticulo: los datos fiscales y de stock salen del modelo.

    Los valores se mandan tal como los devuelve Bejerman (el código de proveedor viene
    alineado con espacios) y los campos vacíos del modelo se omiten. Con `clase`, el
    artículo nace con esa clase de unidades en vez de la del modelo.
    """
    payload = {key: value for key, value in modelo.items() if key not in CAMPOS_PROPIOS and value is not None}
    if clase:
        payload['Clase_Codigo'] = clase
    # Bejerman exige la moneda del precio del proveedor aunque los artículos cargados a mano
    # no la tengan: se usa la del precio base, igual que el seed de TEST.
    for proveedor, base in (('Art_CodMonedaPrecioProveedor', 'Art_CodMonedaPrecioBase'),
                            ('Art_CodTipoCambioProveedor', 'Art_CodTipoCambioPrecioBase')):
        if proveedor not in payload and payload.get(base) is not None:
            payload[proveedor] = payload[base]
    payload.update({
        'Art_Gen': True,
        'Art_CodGenerico': codigo,
        'Art_CodElemento1': '',
        'Art_CodElemento2': '',
        'Art_CodElemento3': '',
        'Art_DescripcionGeneral': descripcion,
        'Art_DescripcionElemento1': ' ',
        'Art_DescripcionElemento2': ' ',
        'Art_DescripcionElemento3': ' ',
        'Art_DescricpionAdicional': ' ',
        'Art_DescripcionReducida': ' ',
        'Art_Foto': ' ',
        'Art_StockPorSerie': False,
        'Art_PrecioBase': 0,
        'Art_PrecioListaProveedor': 0,
        'Art_Bonif1Proveedor': 0,
        'Art_Bonif2Proveedor': 0,
        'Art_Bonif3Proveedor': 0,
        'Art_CodDefinible2': subrubro,
    })
    return payload


def _ficha(repuesto_id, *, bloquear=False):
    row = query(
        "SELECT cr.id,cr.codigo,cr.nombre,cr.activo,cr.bejerman_codigo,cr.subrubro_codigo,"
        "COALESCE(cr.tipo_articulo,'nuevo') AS tipo_articulo,sr.nombre AS subrubro_nombre,"
        "sr.fuente AS subrubro_fuente,COALESCE(cr.unidad_medida,'unidad') AS unidad_medida "
        "FROM catalogo_repuestos cr LEFT JOIN repuestos_subrubros sr ON sr.codigo=cr.subrubro_codigo "
        "WHERE cr.id=%s" + (" FOR UPDATE OF cr" if bloquear else ""),
        [repuesto_id], one=True,
    )
    if not row:
        raise ValidationError('Repuesto no encontrado.')
    if row['tipo_articulo'] == 'usado':
        raise ValidationError('Los repuestos usados tienen el stock sólo en NEXORA y no se dan de alta en Bejerman.')
    if not row['activo']:
        raise ValidationError('Habilitá la ficha antes de darla de alta en Bejerman.')
    if _texto(row['bejerman_codigo']):
        raise ValidationError('La ficha ya está vinculada con un artículo de Bejerman.')
    codigo = code_key(row['codigo'])
    if not codigo or len(codigo) > LARGO_CODIGO or not codigo.isalnum():
        raise ValidationError(
            f'El código «{codigo}» no sirve para Bejerman: debe tener hasta {LARGO_CODIGO} letras o números.'
        )
    if not row['subrubro_codigo'] or row['subrubro_fuente'] != 'bejerman':
        raise ValidationError('El subrubro de la ficha no existe en Bejerman. Elegí un subrubro sincronizado desde Bejerman.')
    row['codigo'] = codigo
    return row


def ultima_alta(repuesto_id):
    return query(
        "SELECT a.id,a.codigo,a.modelo_codigo,a.descripcion,a.estado,a.error,a.created_at,a.updated_at,"
        "COALESCE(u.nombre,'') AS usuario FROM repuestos_altas_bejerman a "
        "LEFT JOIN users u ON u.id=a.created_by WHERE a.repuesto_id=%s ORDER BY a.id DESC LIMIT 1",
        [repuesto_id], one=True,
    )


def _cerrar(alta_id, estado, error=None):
    execute(
        "UPDATE repuestos_altas_bejerman SET estado=%s,error=%s,updated_at=NOW() WHERE id=%s",
        [estado, (error or '')[:2000] or None, alta_id],
    )


def previsualizar(repuesto_id, modelo_codigo, user_id):
    ficha = _ficha(repuesto_id)
    out = {
        'habilitada': alta_habilitada(),
        'alta': ultima_alta(repuesto_id),
        'nuevo': {
            'codigo': ficha['codigo'],
            'descripcion': ' '.join(_texto(ficha['nombre']).split())[:LARGO_DESCRIPCION],
            'subrubro': ficha['subrubro_codigo'],
            'subrubro_nombre': ficha['subrubro_nombre'],
            'unidad_medida': ficha.get('unidad_medida'),
        },
        'largo_descripcion': LARGO_DESCRIPCION,
    }
    modelo_codigo = code_key(modelo_codigo)
    if not modelo_codigo:
        return out
    records = _leer_articulos(_cliente(user_id))
    out['codigo_existente'] = bool(coincidencias(records, ficha['codigo']))
    modelo = articulo_unico(records, modelo_codigo)
    if not modelo:
        raise ValidationError(f'No existe en Bejerman un artículo con el código {modelo_codigo}.')
    out['modelo'] = resumen_modelo(modelo)
    # La clase con que nacerá el artículo: la de la unidad de la ficha o la del modelo.
    out['nuevo']['clase'] = clase_para_alta(ficha.get('unidad_medida'), modelo) or out['modelo']['campos'].get('clase')
    return out


def mensaje_de_rechazo(response):
    """AltaArticulo contesta Resultado OK aun cuando rechaza el alta: el motivo viene en DatosJSON."""
    raw = (response or {}).get('DatosJSON')
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        parsed = raw
    texto = _texto(parsed) if isinstance(parsed, str) else ''
    return texto if texto and texto.upper() not in ('OK', 'TRUE') else ''


def _buscar_creado(client, codigo, intentos):
    for intento in range(intentos):
        if intento:
            time.sleep(PAUSA_LECTURA_SEGUNDOS)
        try:
            matches = coincidencias(records_from_response(client.list_articulos()), codigo)
        except BejermanSdkError:
            continue
        if matches:
            return matches
    return []


def _vincular(alta_id, repuesto_id, record, user_id):
    codigo = _texto(record.get('Art_CodGenerico'))
    with stock_lock(), transaction.atomic():
        ficha = query('SELECT id,codigo,nombre,bejerman_codigo,subrubro_codigo FROM catalogo_repuestos '
                      'WHERE id=%s FOR UPDATE', [repuesto_id], one=True)
        if not ficha or _texto(ficha.get('bejerman_codigo')):
            _cerrar(alta_id, 'confirmado', 'El artículo se creó, pero la ficha ya estaba vinculada.')
            return 'confirmado', 'El artículo se creó en Bejerman; la ficha ya estaba vinculada.'
        conflicto = query('SELECT id FROM catalogo_repuestos WHERE id<>%s AND '
                          '(UPPER(BTRIM(bejerman_codigo))=%s OR UPPER(BTRIM(codigo))=%s)',
                          [repuesto_id, code_key(codigo), code_key(codigo)], one=True)
        if conflicto:
            aviso = 'El artículo se creó en Bejerman, pero su código figura en otra ficha de NEXORA: revisá cuál corresponde y vinculala.'
            _cerrar(alta_id, 'confirmado', aviso)
            return 'confirmado', aviso
        subrubro = _texto(record.get('Art_CodDefinible2')) or ficha['subrubro_codigo']
        # La segunda unidad de la clase la completa la sincronización que se pide abajo.
        clase = _texto(record.get('Clase_Codigo')) or None
        execute('UPDATE catalogo_repuestos SET bejerman_codigo=%s,bejerman_descripcion=%s,'
                'bejerman_controla_stock=%s,bejerman_controla_partida=%s,subrubro_codigo=%s,'
                'bejerman_factor_conversion=%s,bejerman_clase=%s,unidad_medida=COALESCE(%s,unidad_medida),'
                'bejerman_tiene_um2=NULL,updated_at=NOW() WHERE id=%s',
                [codigo, _texto(record.get('Art_DescripcionGeneral')), truth(record.get('Art_ControlaStock')),
                 truth(record.get('Art_StockPorPartida')), subrubro,
                 factor_conversion(record.get('Art_FactorConversion')), clase,
                 repuestos_unidades.desde_clase(clase) if clase else None, repuesto_id])
        execute("INSERT INTO repuestos_cambios(repuesto_id,codigo,accion,nombre_prev,nombre_new,nota,created_by) "
                "VALUES (%s,%s,'alta_bejerman',%s,%s,%s,%s)",
                [repuesto_id, ficha['codigo'], ficha['nombre'], ficha['nombre'],
                 f'Artículo {codigo} creado en Bejerman y vinculado.', user_id])
        execute("INSERT INTO repuestos_conciliaciones(tipo,detalle,created_by) VALUES ('alta_bejerman',%s::jsonb,%s)",
                [json_value({'repuesto_id': repuesto_id, 'codigo': codigo, 'alta_id': alta_id}), user_id])
        execute("UPDATE repuestos_sync_estado SET requested=TRUE WHERE company_key='SEPID'")
        _cerrar(alta_id, 'confirmado')
    return 'confirmado', f'Se creó el artículo {codigo} en Bejerman y quedó vinculado a la ficha.'


def _confirmar_o_incierto(alta_id, repuesto_id, matches, user_id, *, motivo):
    if len(matches) == 1:
        return _vincular(alta_id, repuesto_id, matches[0], user_id)
    if matches:
        motivo = 'El código quedó repetido en Bejerman; revisalo allí antes de vincular la ficha.'
    _cerrar(alta_id, 'incierto', motivo)
    return 'incierto', (
        'Bejerman no confirmó el alta todavía. No la repitas: en unos minutos usá «Verificar en Bejerman».'
    )


def crear(repuesto_id, data, user_id):
    """Envía el alta y devuelve (estado, mensaje). Un rechazo seguro se informa como error."""
    if not alta_habilitada():
        raise ValidationError('El alta de repuestos en Bejerman no está habilitada en este entorno.')
    try:
        validate_repuestos_environment()
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    data = data if isinstance(data, dict) else {}
    modelo_codigo = code_key(data.get('modelo'))
    huella = _texto(data.get('huella'))
    descripcion = ' '.join(_texto(data.get('descripcion')).split())
    if not modelo_codigo or not huella:
        raise ValidationError('Buscá y revisá el artículo modelo antes de crear el repuesto.')
    if not descripcion:
        raise ValidationError('Ingresá la descripción del artículo.')
    if len(descripcion) > LARGO_DESCRIPCION:
        raise ValidationError(f'La descripción admite hasta {LARGO_DESCRIPCION} caracteres en Bejerman.')

    client = _cliente(user_id)
    records = _leer_articulos(client)
    with stock_lock(), transaction.atomic():
        ficha = _ficha(repuesto_id, bloquear=True)
        if query("SELECT id FROM repuestos_altas_bejerman WHERE repuesto_id=%s AND estado IN ('enviando','incierto')",
                 [repuesto_id], one=True):
            raise ValidationError('Ya hay un alta enviada para esta ficha: verificá su resultado antes de volver a intentar.')
        if coincidencias(records, ficha['codigo']):
            raise ValidationError(
                f'El código {ficha["codigo"]} ya existe en Bejerman. Vinculalo desde «Ya existe en Bejerman».'
            )
        modelo = articulo_unico(records, modelo_codigo)
        if not modelo:
            raise ValidationError(f'No existe en Bejerman un artículo con el código {modelo_codigo}.')
        if huella_modelo(modelo) != huella:
            raise ValidationError('El artículo modelo cambió en Bejerman: buscalo de nuevo y revisá sus datos.')
        payload = armar_alta(modelo, codigo=ficha['codigo'], descripcion=descripcion,
                             subrubro=ficha['subrubro_codigo'],
                             clase=clase_para_alta(ficha.get('unidad_medida'), modelo))
        alta = query(
            "INSERT INTO repuestos_altas_bejerman(repuesto_id,codigo,modelo_codigo,descripcion,payload,estado,created_by) "
            "VALUES (%s,%s,%s,%s,%s::jsonb,'enviando',%s) RETURNING id",
            [repuesto_id, ficha['codigo'], modelo_codigo, descripcion, json_value(payload), user_id], one=True,
        )
    # El intento queda guardado antes de llamar a Bejerman (la vista no corre en una
    # transacción): si el proceso se corta, la ficha muestra un alta por verificar.
    alta_id = alta['id']
    codigo = ficha['codigo']
    try:
        response = client.execute('TABLAS', 'AltaArticulo', params_json=[_json_param(payload)])
        rechazo = mensaje_de_rechazo(response)
        if rechazo:
            raise BejermanSdkResponseError(rechazo)
    except (BejermanSdkTransportUnavailable, BejermanSdkConfigError) as exc:
        # El pedido no llegó a ejecutarse: se puede volver a intentar.
        _cerrar(alta_id, 'rechazado', str(exc))
        raise ValidationError(f'El alta no se envió a Bejerman: {exc}') from exc
    except BejermanSdkResponseError as exc:
        matches = _buscar_creado(client, codigo, 1)
        if matches:
            return _confirmar_o_incierto(alta_id, repuesto_id, matches, user_id, motivo=str(exc))
        _cerrar(alta_id, 'rechazado', str(exc))
        raise ValidationError(f'Bejerman rechazó el alta: {exc}') from exc
    except Exception as exc:  # timeout o corte con el pedido en vuelo: no se sabe si entró
        logger.warning('repuestos_alta_bejerman_incierta', extra={'alta_id': alta_id, 'error': str(exc)[:300]})
        _cerrar(alta_id, 'incierto', str(exc))
        return 'incierto', (
            'No se pudo confirmar si Bejerman creó el artículo. No repitas el alta: en unos minutos usá «Verificar en Bejerman».'
        )
    matches = _buscar_creado(client, codigo, INTENTOS_LECTURA)
    return _confirmar_o_incierto(
        alta_id, repuesto_id, matches, user_id,
        motivo='Bejerman aceptó el alta, pero el artículo todavía no aparece en el maestro.',
    )


def verificar(repuesto_id, user_id):
    """Resuelve un alta dudosa leyendo el maestro: la vincula si el artículo existe."""
    alta = query("SELECT id,codigo,estado,updated_at,EXTRACT(EPOCH FROM (NOW()-updated_at)) AS segundos "
                 "FROM repuestos_altas_bejerman WHERE repuesto_id=%s AND estado IN ('enviando','incierto') "
                 "ORDER BY id DESC LIMIT 1", [repuesto_id], one=True)
    if not alta:
        raise ValidationError('La ficha no tiene altas pendientes de verificar.')
    client = _cliente(user_id)
    matches = coincidencias(_leer_articulos(client), alta['codigo'])
    if matches:
        return _confirmar_o_incierto(alta['id'], repuesto_id, matches, user_id, motivo='')
    if float(alta['segundos'] or 0) < ESPERA_VERIFICACION_SEGUNDOS:
        raise ValidationError('Bejerman todavía no muestra el artículo. Esperá un par de minutos y volvé a verificar.')
    _cerrar(alta['id'], 'rechazado', 'Bejerman no registró el artículo.')
    return 'rechazado', 'Bejerman no registró el artículo: podés volver a crearlo.'
