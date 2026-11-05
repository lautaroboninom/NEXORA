"""Interpretación de los textos de diagnóstico y trabajos de las OS en curso para
armar su carga técnica al pasar al método nuevo.

Es código puro, sin base de datos: recibe la OS exportada y el catálogo de repuestos
por código, y devuelve una propuesta que el comando migrate_technical_loads muestra
para revisar y después aplica. Los repuestos se identifican por código de catálogo,
que es igual en todos los entornos.
"""

import hashlib
import json
import re
import unicodedata

CLOSED_DONE_STATES = {'reparado', 'controlado_sin_defecto', 'no_se_repara'}
EMITTED_QUOTE_STATES = {'presupuestado', 'emitido', 'aprobado'}
# Estados cuyos ítems describen el trabajo de la OS: no un rechazado, anulado ni sustituido.
QUOTE_ITEM_STATES = EMITTED_QUOTE_STATES | {'pendiente', 'no_aplica'}

# Trabajos del catálogo. Los que no existen todavía se crean al aplicar la migración.
REVISION = 'Revisión técnica'
LIMPIEZA = 'Limpieza y desinfección interna y externa'
CALIBRACION = 'Calibración'
AJUSTES = 'Ajustes y regulación'
ELECTRONICA = 'Reparación electrónica y soldadura'
SOFTWARE = 'Actualización de software'
MECANICA = 'Reparación de carcasa y partes mecánicas'
BOMBA = 'Desarme, limpieza y lubricación de bomba'
COMPRESOR = 'Reparación de compresores en general'
WORKS = [REVISION, LIMPIEZA, CALIBRACION, AJUSTES, ELECTRONICA, SOFTWARE, MECANICA, BOMBA, COMPRESOR]

WORK_RULES = [
    (COMPRESOR, r'kit compres|labio|libio|camisa|ruleman|rodamiento|flaper|armason del compresor'),
    (BOMBA, r'lubricacion'),
    (SOFTWARE, r'actualiza\w* (de |del )?(sof|soft)|software'),
    (CALIBRACION, r'calibr'),
    (ELECTRONICA, r'reparacion de placa|fusible smd|leds? indicador|actualizacion de circuito|reparacion de llave|soldad'),
    (MECANICA, r'arreglo de|reparacion de (encastre|pilares|vacuometro)|tapa superior|adaptacion|adaptadores|reposicion de (tornillo|tapon)|'
               r'tornillo faltante|reconexion|reincorporacion|recolocacion|reacople|pegado|soporte de ruedas|soporte para bateria|'
               r'suplemento|colocacion de (canasto|soporte|adaptacion)'),
    (AJUSTES, r'ajuste|correc+i?o|corregir|regulador|regulacion'),
    (LIMPIEZA, r'limpi|limipe|liempie|desinfec'),
    (REVISION, r'control|chequeo|chequo|controlad|funciona\w* ok|\bok\b|prueba|probo|probar|revis|testeo|sin defecto'),
]

# Repuestos por familia de equipo: (patrón del pedido, [(código, cantidad)], dudoso).
# Un código que falta en el catálogo se propone como solicitud de alta.
COMPRESOR_COMPLETO = r'cambi\w* (de |el |del )?compresor'
SOPORTE_RUEDAS = (r'soporte de ruedas|adaptacion de ruedas|adaptadores para ruedas|encastre de rueda|arreglo de rueda|'
                  r'suplemento de base|base rodante')
FILTROS_JAY5 = [('1208017', 1), ('1208013', 1)]
FILTROS_JAY5Q = [('1208017', 1), ('1208002', 1)]
# Van primero: «manguera de electroválvula» es la manguera y «soporte de cable», un faltante.
CONCENTRADOR_COMUN = [
    (r'^(?!.*soporte).*(cable (de )?220|cable de alimentacion)', [('1508001', 1)], True),
    (r'manguera', [('1411031', 1)], True),
]
FAMILIES = {
    'longfian_jay5': [
        *CONCENTRADOR_COMUN,
        (r'kit compres', [('1518001', 2), ('1517003', 2), ('1510004', 2)], False),
        (COMPRESOR_COMPLETO, [('1514010', 1)], False),
        (r'^(?!.*porta)(?!.*contenedor)(?!.*recipiente).*filt(r)?o', FILTROS_JAY5, False),
        (r'zeolit|ceolit|ziolit|zolit|zeolta|zeolia', [('1504004', 1)], False),
        (r'labio|libio', [('1518001', 2)], False),
        (r'camisa', [('1510004', 2)], False),
        (r'rule ?man|rodamiento', [('1517003', 2)], False),
        (r'cooler', [('1505004', 1)], False),
        (r'electro ?valvula', [('1519001', 1)], False),
        (r'placa', [('1502011', 1)], False),
        (r'silenciador', [('1510005', 1)], False),
        (r'capacitor', [('1521001', 1)], True),
        (SOPORTE_RUEDAS, [('1517005', 1)], True),
    ],
    'longfian_jay5q': [
        *CONCENTRADOR_COMUN,
        (r'kit compres', [('1518002', 2), ('1517004', 2)], False),
        (COMPRESOR_COMPLETO, [('PS-025', 1)], False),
        (r'^(?!.*porta)(?!.*contenedor)(?!.*recipiente).*filt(r)?o', FILTROS_JAY5Q, False),
        (r'zeolit|ceolit|ziolit|zolit|zeolta|zeolia', [('1504005', 1)], False),
        (r'labio|libio', [('1518002', 2)], False),
        (r'camisa', [('1510004', 2)], True),
        (r'rule ?man|rodamiento', [('1517004', 2)], False),
        (r'cooler', [('1505004', 1)], False),
        (r'electro ?valvula', [('1519006', 1)], False),
        (r'placa', [('1502011', 1)], False),
        (r'silenciador', [('1510006', 1)], False),
        (r'base plastica', [('MP-016', 1)], False),
        (SOPORTE_RUEDAS, [('1517005', 1)], True),
    ],
    'longfian_jay10': [
        *CONCENTRADOR_COMUN,
        (r'kit compres', [('1518001', 2), ('1517003', 2), ('1510004', 2)], False),
        (COMPRESOR_COMPLETO, [('1514004', 1)], False),
        (r'^(?!.*porta)(?!.*contenedor)(?!.*recipiente).*filt(r)?o', FILTROS_JAY5, False),
        (r'zeolit|ceolit|ziolit|zolit', [('1504006', 1)], False),
    ],
    'longfian_jay10d': [
        (r'zeolit|ceolit|ziolit|zolit', [('1504007', 1)], False),
        (r'filtro', [('1208046', 1)], False),
        (r'bateria', [('1509003', 1)], False),
    ],
    'airsep': [
        *CONCENTRADOR_COMUN,
        (r'^(?!.*bacteriano).*filtro', [('1208016', 1), ('1208012', 1)], False),
        (r'zeolit|ceolit|ziolit|zolit', [('1504008', 1)], False),
        (r'electro ?valvula|solenoide', [('1519007', 1)], False),
        (r'placa', [('1502012', 1)], False),
        (COMPRESOR_COMPLETO, [('1514006', 1)], False),
        (r'capacitor', [('1521002', 1)], True),
    ],
    'konsung_ksoc5': [
        (r'zeolit|ceolit|ziolit|zolit', [('1503003', 1)], False),
        (r'filtro', [('1517002', 1), ('1208002', 1)], False),
        (COMPRESOR_COMPLETO, [('1510007', 1)], False),
    ],
    'bmc_g1': [
        (r'filtro', [('1208010', 1)], False),
        (r'camara', [('1205003', 1)], False),
        (r'turbina', [('TU001', 1)], False),
        (r'placa', [('PL002', 1)], False),
        (r'bolso', [('1219001', 1)], False),
    ],
    'bmc_auto_g1': [
        (r'filtro', [('1208010', 1)], False),
        (r'placa', [('1502013', 1)], False),
    ],
    'bmc_bpap_g1': [
        (r'filtro', [('1208010', 1)], False),
        (r'turbina', [('1501006', 1)], False),
    ],
    'bmc_g2': [
        (r'tapa de filtro|porta ?filtro', [('PF-001', 1)], False),
        (r'^(?!.*tapa de filtro)(?!.*porta ?filtro).*filtro', [('1208007', 1)], False),
        (r'camara', [('1205001', 1)], False),
        (r'placa', [('1502025', 1)], False),
        (r'turbina', [('1501001', 1)], False),
        (r'bolso', [('1219002', 1)], False),
    ],
    'bmc_auto_g2': [
        (r'filtro', [('1208007', 1)], False),
        (r'placa', [('1502001', 1)], False),
        (r'turbina', [('1501001', 1)], False),
    ],
    'bmc_g2s': [
        (r'filtro', [('1208007', 1)], False),
        (r'camara', [('1205004', 1)], False),
        (r'turbina', [('1501002', 1)], False),
        (r'carcaza|carcasa', [('NX-2E4621037379', 1)], False),
        (r'bolso', [('1219003', 1)], False),
        (r'placa', [('1502002', 1)], False),
    ],
    'bmc_g3': [
        (r'filtro', [('1208011', 1)], False),
        (r'camara', [('1205015', 1)], False),
        (r'turbina', [('1501003', 1)], False),
        (r'placa', [('1502003', 1)], False),
        (r'bolso', [('1219005', 1)], False),
    ],
    'bmc_auto_g3': [
        (r'filtro', [('1208011', 1)], False),
        (r'placa', [('1502004', 1)], False),
    ],
    'bmc_bpap_g3': [
        (r'filtro', [('1208011', 1)], False),
        (r'turbina', [('1501004', 1)], False),
        (r'placa', [('1502005', 1)], False),
    ],
    'yamind_dm26': [
        (r'filtro', [('1208039', 1)], False),
        (r'camara', [('1205011', 1)], False),
    ],
    'philips_m': [(r'filtro', [('SP817', 1)], False)],
    'nellcor_n560': [(r'bateria', [('ME-087', 1)], False)],
    'meditech': [(r'bateria', [('ME-061', 1)], False)],
    'edan': [(r'cr1220|pila', [('ME090', 1)], False)],
    'kangaroo': [
        (r'bateria', [('ME073', 1)], False),
        (r'cable (de )?alimentacion', [('1508001', 1)], True),
    ],
    'movivac_a550': [
        (r'fusible', [('1409045', 1)], True),
        (r'bateria', [('1409035', 2)], False),
        (r'vacuometro', [('1408001', 1)], False),
        (r'circuito neumatico', [('SC-105', 1)], False),
        (r'bomba|compresor', [('1514007', 1)], False),
    ],
    'movivac_a600': [(r'fusible', [('1409045', 1)], True)],
    'konsung_9e': [
        (r'bateria', [('ME-061', 1)], False),
        (r'placa', [('NX-847A52240360', 1)], False),
    ],
    'prisma': [(r'bateria', [('1509007', 1)], False)],
    'medix_incubadora': [
        (r'pasacanulas', [('R25266', 2)], True),
        (r'bisagra', [('R12116', 2)], True),
        (r'traba portillo', [('R12146', 1)], True),
        (r'perilla con buje|perilla del modulo', [('R31852/1', 1)], True),
        (r'burlete', [('R23465', 1)], True),
    ],
}

# Artículos que no están en el catálogo: se proponen como solicitud de alta.
CONCENTRATOR_FAMILIES = {'longfian_jay5', 'longfian_jay5q', 'longfian_jay10', 'airsep', 'konsung_ksoc5'}
FAMILY_MISSING_RULES = {
    **{name: [(r'pila|bateria', 'Batería de alarma para concentrador (9 V)')] for name in CONCENTRATOR_FAMILIES},
    **{name: [(r'pila', 'Pila interna de 3 V para CPAP/BPAP BMC')]
       for name in ('bmc_g1', 'bmc_auto_g1', 'bmc_bpap_g1', 'bmc_g2', 'bmc_auto_g2', 'bmc_g2s', 'bmc_g3', 'bmc_auto_g3', 'bmc_bpap_g3')},
}
# Si un faltante se da de alta en el catálogo con un nombre que cumpla estos patrones, la
# migración lo carga directamente en lugar de pedir el alta.
CATALOG_SEARCH = {
    'Batería de alarma para concentrador (9 V)': [r'alarma', r'9 ?v'],
    'Banda elástica para concentrador': [r'banda elastica'],
    'Base plástica de concentrador': [r'base plastica'],
    'Rueda para base de concentrador': [r'\brueda'],
    'Porta filtro de concentrador': [r'porta ?filtro', r'concentr|longfian|jay'],
    'Filtro bacteriano': [r'filtro bacteriano'],
    'Perilla de flowmeter': [r'perilla', r'flowmeter|caudalimetro'],
}
MISSING_RULES = [
    (r'(pila|bateria) (de )?alarma|bateria 9 ?v', 'Batería de alarma para concentrador (9 V)'),
    (r'banda elastica|tira elastica', 'Banda elástica para concentrador'),
    (r'porta filtro|contenedor de filtro|recipiente de filtro', 'Porta filtro de concentrador'),
    (r'filtro bacteriano', 'Filtro bacteriano'),
    (r'silenciador de valvulas', 'Silenciador de válvulas AirSep NewLife'),
    (r'flaper', 'Flapper de compresor de concentrador'),
    (r'conector plastico', 'Conector plástico interno de concentrador'),
    (r'sensor de flujo', 'Sensor de flujo para BPAP BMC G1'),
    (r'sensor de presion', 'Sensor de presión para kit respiratorio PolyWatch'),
    (r'encoder', 'Encoder con perilla para monitor'),
    (r'modulo (de )?(ecg|nibp)|bomba nibp', 'Módulo o bomba de monitor multiparamétrico'),
    (r'prolongador', 'Prolongador de SpO2 para monitor'),
    (r'soporte de cable', 'Soporte de cable de alimentación'),
    (r'carcasa|carcaza|tapa posterior|frente de gabinete|gabinete', 'Carcasa o gabinete del equipo'),
    (r'base plastica', 'Base plástica de concentrador'),
    (r'rueda', 'Rueda para base de concentrador'),
    (r'bateria', 'Batería del equipo'),
    (r'manguera', 'Mangueras internas'),
    (r'filtro', 'Filtro del equipo'),
    (r'cableado', 'Cableado interno del equipo'),
    (r'conjunto de desagote|perilla de desagote', 'Conjunto de desagote de incubadora'),
    (r'perilla', 'Perilla de flowmeter'),
    (r'teclado', 'Teclado del módulo de control'),
    (r'pulsador', 'Pulsador de encendido'),
]

# Textos que indican que la OS no sigue un circuito de reparación.
SKIP_STATES = {'derivado', 'no_se_repara'}
SKIP_PATTERNS = (r'se da de baja|dar de baja|se usa como repuesto|se uso para repuesto|se va para desguace|se envia a sarmiento|'
                 r'se deriva|derivar a|derivacion a|se lo devolvimos|se toma como devolucion|equipo en reemplazo|'
                 r'se recibe en reemplazo|se entrega uno nuevo|se les dio un|se queda para repuesto|tomar como devolucion|se usa para repuesto')

# Un repuesto se carga solo cuando el texto habla de cambiarlo o colocarlo: «ajuste de camisas» es un trabajo.
REPLACE = (r'cambi|cambo|reemplaz|recarg|colocacion|coloco|reposicion|incorporacion|agregado|kit compres|instalacion|'
           r'adaptacion|adaptadores|suplemento|encastre de rueda|arreglo de rueda')
PLANNED_MARKERS = r'necesita|a realizar|requiere|se necesita|piezas a reemplazar|en espera|sin repuesto|posible|se debe|se pide'
PLANNED_VERBS = r'^(cambiar|probar|controlar|revisar|colocar|reponer|recolocar|arreglar|corregir|actualizar|reemplazar|recargar)\b'
# Solo estos verbos en infinitivo hablan de un repuesto: «recolocar rueda» es un trabajo.
PART_VERBS = r'^(cambiar|reemplazar|recargar)\b'
# Un ítem de lista con verbo propio («reparación de…», «pegado de…») no hereda el «cambio de» anterior.
OWN_VERB = r'reparacion|pegado|ajuste|arreglo|correc+i?o|limpieza|calibr|desarme|lubric|recoloc'


def normalize(text):
    text = unicodedata.normalize('NFD', str(text or '').lower())
    return ''.join(ch for ch in text if unicodedata.category(ch) != 'Mn')


def family(order):
    brand, model, kind = normalize(order.get('marca')), normalize(order.get('modelo')), normalize(order.get('tipo_equipo'))
    if 'longfian' in brand:
        if '10d' in model:
            return 'longfian_jay10d'
        if '10' in model:
            return 'longfian_jay10'
        if '5q' in model or '5aw' in model:
            return 'longfian_jay5q'
        return 'longfian_jay5'
    if 'airsep' in brand:
        return 'airsep'
    if 'konsung' in brand:
        return 'konsung_9e' if '9e' in model else 'konsung_ksoc5'
    if brand in {'bmc', 'bmxc'}:
        if 'g2s' in model:
            return 'bmc_g2s'
        generation = 'g3' if 'g3' in model else 'g2' if 'g2' in model else 'g1' if 'g1' in model else ''
        if not generation:
            return None
        if 'auto' in model:
            return f'bmc_auto_{generation}' if generation != 'g2' else 'bmc_auto_g2'
        if 'bpap' in model or 'bpap' in kind:
            return {'g1': 'bmc_bpap_g1', 'g3': 'bmc_bpap_g3'}.get(generation, 'bmc_g2')
        return f'bmc_{generation}'
    if 'yamind' in brand:
        return 'yamind_dm26'
    if 'philips' in brand:
        return 'philips_m'
    if 'nellcor' in brand and '560' in model:
        return 'nellcor_n560'
    if 'meditech' in brand:
        return 'meditech'
    if 'edan' in brand:
        return 'edan'
    if 'kangaroo' in brand:
        return 'kangaroo'
    if 'movi' in brand:
        return 'movivac_a550' if '550' in model else 'movivac_a600'
    if 'lowenstein' in brand and 'prisma' in model:
        return 'prisma'
    if 'medix' in brand and model.startswith('pc-'):
        return 'medix_incubadora'
    return None


HEADER = re.compile(r'piezas reemplazadas:?|piezas a reemplazar:?|se realizo:?|a realizar:?|necesita:?|se necesita:?|requiere:?')
MARKERS = r'(piezas reemplazadas:?|piezas a reemplazar:?|se realizo:?|a realizar:?|se necesita:?|necesita:?|requiere:?)'
# Acciones que hacen útil un fragmento del diagnóstico cuando el campo de trabajos ya tiene texto.
DIAGNOSIS_ACTIONS = r'\bcambi|limpie|calibr|actualiza|ajuste|reparacion de|arreglo|correccion|control de funcionamiento|control ok|chequeo'
NEGATION = r'\bno se (cambi|reemplaz)|sin cambiar|no tenemos'
TYPOS = [(r'\bca,bio\b', 'cambio'), (r'\bcamb+io\b', 'cambio'), (r'\bcambo\b', 'cambio'), (r'\brule manes\b', 'rulemanes'),
         (r'\bfiltos\b', 'filtros'), (r'\bcolocion\b', 'colocacion'), (r'\bccambiar\b', 'cambiar'), (r'\bcambiiar\b', 'cambiar')]


def has_text(text):
    return bool(re.search(r'[a-z0-9]', HEADER.sub(' ', normalize(text))))


def segments(text, *, default_done):
    """Fragmentos con su condición: (texto, hecho, dudoso, es un repuesto cambiado)."""
    text = normalize(text)
    for pattern, replacement in TYPOS:
        text = re.sub(pattern, replacement, text)
    result = []
    done, replaced = default_done, False
    # Los encabezados cambian la condición de lo que sigue: «Se realizó:», «A realizar:» o
    # «Piezas reemplazadas:», que lista repuestos aunque no diga «cambio de».
    for part in re.split(MARKERS, text):
        part = part.strip()
        if not part:
            continue
        if re.fullmatch(MARKERS, part):
            done = bool(re.match(r'se realizo|piezas reemplazadas', part))
            # Lo que sigue a «Piezas reemplazadas:» o a «necesita:» es una lista de repuestos o cambios.
            replaced = not part.startswith('se realizo')
            continue
        for clause in re.split(r'\s+-\s+|\s*;\s*|\n|^-|\s-(?=\w)', part):
            inherited = False
            for piece in re.split(r',\s+', clause):
                piece = re.sub(r'^y\s+', '', piece.strip(' .-:'))
                if len(piece) < 3 and piece != 'ok':
                    continue
                quantity = re.search(r'\((\d+)\)', piece)
                planned = (not done or re.search(PLANNED_MARKERS, piece) or re.search(PLANNED_VERBS, piece))
                own = re.search(OWN_VERB, piece) and not re.search(REPLACE, piece)
                listed = (replaced and not own) or (inherited and not own) or bool(re.search(r'sin repuestos? de', piece))
                result.append((piece, not planned, bool(re.search(r'posible', piece)), listed,
                               int(quantity.group(1)) if quantity else None))
                inherited = inherited or bool(re.search(REPLACE, piece))
    return result


def _match_part(piece, rules):
    for pattern, items, doubt in rules:
        if re.search(pattern, piece):
            return items, doubt
    return None


def fingerprint(order):
    """Huella de lo que interpreta la migración: si cambia, la propuesta revisada ya no vale."""
    quote = order.get('presupuesto') or {}
    items = [[item.get('id'), item.get('tipo'), item.get('descripcion'), str(item.get('qty')), item.get('repuesto_id')]
             for item in quote.get('items') or []]
    data = [order.get('estado'), order.get('resolucion'), order.get('trabajos') or '', order.get('diagnostico') or '',
            bool(order.get('derivacion_activa')), quote.get('id'), quote.get('estado'), items]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()


def _catalog_match(name, by_code):
    """Un faltante que ya se dio de alta en el catálogo se reconoce por su nombre."""
    patterns = CATALOG_SEARCH.get(name)
    if not patterns:
        return None
    found = [code for code, row in by_code.items() if all(re.search(p, normalize(row.get('nombre'))) for p in patterns)]
    return found[0] if len(found) == 1 else None


def interpret(order, by_code, by_id):
    """Propuesta de carga técnica para una OS exportada."""
    trabajos, diagnostico = order.get('trabajos') or '', order.get('diagnostico') or ''
    full = normalize(f'{trabajos} {diagnostico}')
    quote = order.get('presupuesto') or {}
    quote_state = quote.get('estado') or ''
    proposal = dict(ingreso_id=order['id'], familia=family(order), accion='crear', motivo='', sin_falla=False,
                    trabajos=[], repuestos=[], solicitudes=[], dudas=[], fuera_del_presupuesto=[], notas=[],
                    huella=fingerprint(order),
                    vinculo='emitido' if quote_state in EMITTED_QUOTE_STATES else 'pendiente' if quote_state == 'pendiente' else None)
    if order.get('estado') == 'controlado_sin_defecto' or order.get('resolucion') == 'no_se_encontro_falla':
        proposal['sin_falla'] = True
        if re.search(r'por equivocacion|por error', full):
            proposal['sin_falla'] = False
            proposal['dudas'].append('El texto dice que «controlado sin defecto» se marcó por error: se carga con falla.')
    if order.get('estado') in SKIP_STATES:
        proposal.update(accion='omitir', motivo='La OS está derivada o marcada «no se repara».')
        return proposal
    # La derivación vive en su propia tabla: una OS derivada puede tener cualquier estado.
    if order.get('derivacion_activa'):
        proposal.update(accion='omitir', motivo='La OS tiene una derivación activa a un servicio externo.')
        return proposal
    if re.search(SKIP_PATTERNS, full):
        proposal.update(accion='omitir', motivo='El texto indica baja, derivación, devolución o uso como repuesto.')
        return proposal
    # Los técnicos escriben lo hecho como «cambio de…» o «control ok» y lo pendiente con
    # «necesita:», «A realizar:» o «cambiar…». Un diagnóstico «en espera de repuesto» es pendiente.
    pending_diagnosis = 'en espera' in normalize(diagnostico)
    pieces = []
    if has_text(trabajos):
        pieces += [(*piece, False) for piece in segments(trabajos, default_done=True)]
        # El diagnóstico describe sobre todo fallas; de él se toman solo las acciones.
        pieces += [(*piece, True) for piece in segments(diagnostico, default_done=not pending_diagnosis)
                   if re.search(DIAGNOSIS_ACTIONS, piece[0])]
    else:
        pieces += [(*piece, True) for piece in segments(diagnostico, default_done=not pending_diagnosis)]
    closed = order.get('estado') in CLOSED_DONE_STATES
    works, parts, requests = {}, {}, {}
    rules = FAMILIES.get(family(order) or '', [])
    missing_rules = FAMILY_MISSING_RULES.get(family(order) or '', []) + MISSING_RULES
    for piece, done, doubtful, replaced, listed_quantity, from_diagnosis in pieces:
        found = [name for name, pattern in WORK_RULES if re.search(pattern, piece)]
        # En el diagnóstico, «rulemanes dañados» es una falla: solo cuentan las acciones.
        if from_diagnosis and not re.search(DIAGNOSIS_ACTIONS + '|' + REPLACE, piece):
            found = [name for name in found if name in {REVISION, LIMPIEZA, CALIBRACION}]
        if re.search(COMPRESOR_COMPLETO, piece):
            found = [name for name in found if name != COMPRESOR]
        elif COMPRESOR in found:
            found = [name for name in found if name not in {AJUSTES, MECANICA}]
        for name in found:
            works[name] = works.get(name, False) or done
        if re.search(NEGATION, piece):
            continue
        if not replaced and not re.search(REPLACE, piece) and not re.search(PART_VERBS, piece):
            continue
        # Probar o controlar la zeolita es revisión, no un cambio de repuesto.
        if re.search(r'^(probar|controlar|revisar)|se probo|control de|prueba de|aun no se probo', piece):
            continue
        match = _match_part(piece, rules)
        if match:
            items, rule_doubt = match
            for code, quantity in items:
                current = parts.get(code, dict(codigo=code, cantidad=0, realizado=False, dudoso=False, origen=piece, items_presupuesto=[]))
                current['cantidad'] = max(current['cantidad'], listed_quantity or quantity)
                current['realizado'] = current['realizado'] or done
                current['dudoso'] = current['dudoso'] or rule_doubt or doubtful
                parts[code] = current
            continue
        for pattern, name in missing_rules:
            if re.search(pattern, piece):
                code = _catalog_match(name, by_code)
                if code:
                    current = parts.get(code, dict(codigo=code, cantidad=0, realizado=False, dudoso=True, origen=piece, items_presupuesto=[]))
                    current['cantidad'] = max(current['cantidad'], listed_quantity or 1)
                    current['realizado'] = current['realizado'] or done
                    parts[code] = current
                else:
                    requests.setdefault(name, dict(nombre=name, cantidad=listed_quantity or 1, realizado=done, origen=piece))
                break
    # Los repuestos ya presupuestados mandan: son lo que se le envió al cliente. Un presupuesto
    # rechazado, anulado o sustituido no describe lo que se va a hacer y no se toma.
    quoted = [item for item in quote.get('items') or [] if item.get('tipo') == 'repuesto'] if quote_state in QUOTE_ITEM_STATES else []
    if quoted:
        from_quote = {}
        for item in quoted:
            code = (by_id.get(item.get('repuesto_id')) or {}).get('codigo') or item.get('repuesto_codigo')
            quantity = float(item.get('qty') or 1)
            if quantity <= 0:
                proposal['dudas'].append(f"Ítem del presupuesto con cantidad {quantity:g}: «{item.get('descripcion')}»; no se carga.")
                continue
            origin = 'presupuesto'
            if not (item.get('repuesto_id') and code in by_code):
                # Un ítem genérico («Ceolitas», «cooler») se identifica con las reglas del equipo.
                match = _match_part(normalize(item.get('descripcion')), rules)
                if not match or len(match[0]) != 1:
                    proposal['dudas'].append(f"Ítem del presupuesto sin artículo de catálogo: «{item.get('descripcion')}».")
                    continue
                code = match[0][0][0]
                origin = f"ítem del presupuesto «{item.get('descripcion')}»"
            # Los renglones repetidos del mismo artículo suman su cantidad en un solo artículo técnico.
            current = from_quote.setdefault(code, dict(codigo=code, cantidad=0, realizado=closed, dudoso=False,
                                                       origen=origin, items_presupuesto=[]))
            current['cantidad'] += quantity
            current['dudoso'] = current['dudoso'] or origin != 'presupuesto'
            if item.get('id') is not None:
                current['items_presupuesto'].append(item['id'])
        for code, part in from_quote.items():
            if code in parts:
                part['realizado'] = part['realizado'] or parts[code]['realizado']
        if proposal['vinculo'] == 'emitido':
            proposal['fuera_del_presupuesto'] = [code for code in parts if code not in from_quote]
            parts = from_quote
        else:
            parts.update(from_quote)
    for code, part in parts.items():
        if code not in by_code:
            proposal['dudas'].append(f'El código {code} no está activo en el catálogo.')
            continue
        proposal['repuestos'].append(part)
        if part['dudoso']:
            proposal['dudas'].append(f"Repuesto a confirmar: {code} {by_code[code]['nombre']} (por «{part['origen']}»).")
    proposal['trabajos'] = [dict(nombre=name, realizado=done) for name, done in works.items()]
    # En un presupuesto ya emitido no se agrega nada: lo que el texto suma queda anotado en la carga.
    notes = list(proposal['dudas'])
    if proposal['vinculo'] == 'emitido':
        extra = [f"{code} {by_code[code]['nombre']}" for code in proposal['fuera_del_presupuesto'] if code in by_code]
        extra += [request['nombre'] for request in requests.values()]
        if extra:
            notes.append('El texto anterior también menciona, fuera del presupuesto emitido: ' + '; '.join(extra) + '.')
        proposal['solicitudes'] = []
    else:
        proposal['solicitudes'] = list(requests.values())
    if notes:
        proposal['notas'] = ['Carga armada a partir del texto anterior de la orden. Revisá:'] + [f'- {note}' for note in notes]
    if not proposal['trabajos'] and not proposal['repuestos'] and not proposal['solicitudes']:
        proposal.update(accion='omitir', motivo='Sin trabajos ni repuestos para cargar.')
    return proposal

REPORT_STYLE = """
:root{--bg:#f6f7f9;--card:#fff;--text:#1d2430;--muted:#5d6878;--line:#dde2ea;--done:#1f7a46;--doneb:#e6f4ec;
--plan:#8a5a00;--planb:#fdf3df;--doubt:#9b2c2c;--doubtb:#fdecec;--accent:#24508f}
@media (prefers-color-scheme:dark){:root{--bg:#14181f;--card:#1c222c;--text:#e6eaf0;--muted:#9aa5b5;--line:#2d3542;
--done:#6fcf97;--doneb:#183427;--plan:#f2c26b;--planb:#3a2e14;--doubt:#f19999;--doubtb:#3d1d1d;--accent:#8db4f0}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}h1{font-size:1.6rem;margin:0 0 4px}h2{margin:32px 0 12px;font-size:1.2rem}
.muted{color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:16px 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}.stat b{display:block;font-size:1.5rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0}
.card h3{margin:0 0 6px;font-size:1rem}.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media (max-width:760px){.cols{grid-template-columns:1fr}}.text{white-space:pre-wrap;font-size:.9rem;color:var(--muted);margin:2px 0 8px}
ul{margin:4px 0 8px;padding-left:18px}li{margin:2px 0}.tag{display:inline-block;font-size:.75rem;border-radius:4px;padding:0 6px;margin-right:6px}
.done{background:var(--doneb);color:var(--done)}.plan{background:var(--planb);color:var(--plan)}.doubt{background:var(--doubtb);color:var(--doubt);
border-radius:6px;padding:6px 8px;margin:6px 0;font-size:.9rem}table{width:100%;border-collapse:collapse;background:var(--card);font-size:.9rem}
td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}.label{font-weight:600;font-size:.85rem;margin-top:6px}
input[type=search]{width:100%;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--text);font:inherit}
"""

STATE_LABELS = {'ingresado': 'Ingresado', 'diagnosticado': 'Diagnosticado', 'presupuestado': 'Presupuestado', 'reparar': 'A reparar',
                'reparado': 'Reparado', 'controlado_sin_defecto': 'Controlado sin defecto', 'no_se_repara': 'No se repara',
                'derivado': 'Derivado'}
QUOTE_LABELS = {'pendiente': 'presupuesto pendiente', 'presupuestado': 'presupuesto emitido', 'emitido': 'presupuesto emitido',
                'aprobado': 'presupuesto aprobado', 'rechazado': 'presupuesto rechazado', 'no_aplica': 'sin presupuesto (no aplica)'}


def build_report(proposals, orders, by_code, generated):
    """Informe HTML para revisar la propuesta OS por OS antes de aplicarla."""
    from collections import Counter, defaultdict
    from html import escape

    def equipment(order):
        return ' · '.join(filter(None, [order.get('tipo_equipo'), order.get('marca'), order.get('modelo'), order.get('variante')]))

    def status(order):
        quote = order.get('presupuesto') or {}
        label = STATE_LABELS.get(order.get('estado'), order.get('estado') or '')
        return label + (f" · {QUOTE_LABELS.get(quote.get('estado'), quote.get('estado'))}" if quote else '')

    def mark(done):
        return '<span class="tag done">Hecho</span>' if done else '<span class="tag plan">Pendiente</span>'

    created = [p for p in proposals if p['accion'] == 'crear']
    omitted = [p for p in proposals if p['accion'] == 'omitir' and (orders[p['ingreso_id']].get('trabajos', '').strip()
                                                                      or orders[p['ingreso_id']].get('diagnostico', '').strip())]
    simple = [p for p in created if not p['repuestos'] and not p['solicitudes'] and not p['dudas']
              and {w['nombre'] for w in p['trabajos']} <= {REVISION, LIMPIEZA}]
    detailed = [p for p in created if p not in simple]
    missing = defaultdict(list)
    for p in created:
        for request in p['solicitudes']:
            missing[request['nombre']].append(p['ingreso_id'])
    doubts = sum(1 for p in created if p['dudas'])
    works = Counter(w['nombre'] for p in created for w in p['trabajos'])
    out = [f'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
           f'<title>Migración a la carga técnica</title><style>{REPORT_STYLE}</style></head><body><main>',
           '<h1>Migración de las OS en curso a la carga técnica</h1>',
           f'<p class="muted">Propuesta generada el {generated:%d/%m/%Y %H:%M} a partir del diagnóstico y los trabajos escritos en cada orden. '
           'Todavía no se aplicó nada.</p>',
           '<div class="grid">',
           f'<div class="stat"><b>{len(proposals)}</b>OS abiertas sin carga técnica</div>',
           f'<div class="stat"><b>{len(created)}</b>con carga propuesta</div>',
           f'<div class="stat"><b>{len(proposals) - len(created)}</b>omitidas</div>',
           f'<div class="stat"><b>{sum(len(v) for v in missing.values())}</b>solicitudes de alta ({len(missing)} artículos)</div>',
           f'<div class="stat"><b>{doubts}</b>OS con algo para confirmar</div></div>',
           '<p>Cómo leerlo: cada artículo figura como <span class="tag done">Hecho</span> cuando el texto lo da por realizado '
           '(«cambio de filtros», «control ok») y como <span class="tag plan">Pendiente</span> cuando está después de «necesita:», '
           '«A realizar:» o escrito como «cambiar…». En las OS con presupuesto emitido o aprobado mandan los ítems del presupuesto; '
           'lo que el texto agrega se anota aparte. Esas OS quedan como ya enviadas, porque el presupuesto emitido es su versión, y su PDF '
           'y el portal siguen mostrando el texto que recibió el cliente. Las demás no se envían solas: el técnico completa las horas y la envía. '
           'Lo marcado para confirmar queda como aviso en la carga técnica de cada OS hasta que el técnico lo revisa o la envía. '
           'Los textos originales de la orden no se modifican.</p>',
           '<input type="search" id="filtro" placeholder="Buscar por número de OS, equipo o texto" aria-label="Buscar en el informe">',
           '<h2>Artículos que faltan en el catálogo</h2>',
           '<p class="muted">Se crean como solicitudes de alta en cada OS. Si antes del pase se dan de alta en el catálogo de repuestos '
           'con un nombre reconocible, la migración los carga directamente: la batería, con «alarma» y «9 V» en el nombre; la banda, '
           'con «banda elástica»; la base, con «base plástica»; la rueda, con «rueda».</p><table><tr><th>Artículo</th><th>OS</th></tr>']
    for name, ids in sorted(missing.items(), key=lambda kv: -len(kv[1])):
        out.append(f'<tr><td>{escape(name)}</td><td>{len(ids)}: {", ".join(f"{i:05d}" for i in ids)}</td></tr>')
    out.append('</table><h2>Trabajos del catálogo que se usan</h2><table><tr><th>Trabajo</th><th>OS</th></tr>')
    for name, count in works.most_common():
        out.append(f'<tr><td>{escape(name)}</td><td>{count}</td></tr>')
    out.append(f'</table><h2>OS con repuestos, solicitudes o dudas ({len(detailed)})</h2>')
    for p in detailed:
        order = orders[p['ingreso_id']]
        out.append(f'<div class="card" data-os><h3>OS {p["ingreso_id"]:05d} · {escape(equipment(order))}</h3>'
                   f'<div class="muted">{escape(status(order))}{" · sin falla" if p["sin_falla"] else ""}</div><div class="cols"><div>'
                   f'<div class="label">Trabajos escritos</div><div class="text">{escape(order.get("trabajos") or "—")}</div>'
                   f'<div class="label">Diagnóstico</div><div class="text">{escape(order.get("diagnostico") or "—")}</div></div><div>')
        if p['trabajos']:
            out.append('<div class="label">Trabajos</div><ul>' + ''.join(
                f'<li>{mark(w["realizado"])}{escape(w["nombre"])}</li>' for w in p['trabajos']) + '</ul>')
        if p['repuestos']:
            out.append('<div class="label">Repuestos</div><ul>' + ''.join(
                f'<li>{mark(r["realizado"])}{escape(r["codigo"])} · {escape(by_code[r["codigo"]]["nombre"])} × {r["cantidad"]:g}</li>'
                for r in p['repuestos']) + '</ul>')
        if p['solicitudes']:
            out.append('<div class="label">Solicitudes de alta</div><ul>' + ''.join(
                f'<li>{mark(r["realizado"])}{escape(r["nombre"])}</li>' for r in p['solicitudes']) + '</ul>')
        if p['fuera_del_presupuesto']:
            names = ', '.join(f'{code} {by_code[code]["nombre"]}' for code in p['fuera_del_presupuesto'] if code in by_code)
            out.append(f'<div class="doubt">El texto menciona además, fuera del presupuesto emitido: {escape(names)}.</div>')
        for doubt in p['dudas']:
            out.append(f'<div class="doubt">{escape(doubt)}</div>')
        out.append('</div></div></div>')
    out.append(f'<h2>OS con revisión técnica o limpieza solamente ({len(simple)})</h2><table><tr><th>OS</th><th>Equipo</th><th>Texto</th><th>Carga</th></tr>')
    for p in simple:
        order = orders[p['ingreso_id']]
        text = ' / '.join(filter(None, [order.get('trabajos', '').strip(), order.get('diagnostico', '').strip()]))
        out.append(f'<tr data-os><td>{p["ingreso_id"]:05d}</td><td>{escape(equipment(order))}</td><td>{escape(text[:200])}</td><td>'
                   + ', '.join(('Hecho: ' if w['realizado'] else 'Pendiente: ') + escape(w['nombre']) for w in p['trabajos'])
                   + (' · sin falla' if p['sin_falla'] else '') + '</td></tr>')
    out.append(f'</table><h2>OS omitidas con texto ({len(omitted)})</h2><table><tr><th>OS</th><th>Motivo</th><th>Texto</th></tr>')
    for p in omitted:
        order = orders[p['ingreso_id']]
        text = ' / '.join(filter(None, [order.get('trabajos', '').strip(), order.get('diagnostico', '').strip()]))
        out.append(f'<tr data-os><td>{p["ingreso_id"]:05d}</td><td>{escape(p["motivo"])}</td><td>{escape(text[:240])}</td></tr>')
    out.append('</table><p class="muted">Las OS abiertas sin ningún texto no se migran: empiezan directamente con la carga técnica.</p>'
               '<script>document.getElementById("filtro").addEventListener("input",e=>{const t=e.target.value.toLowerCase();'
               'document.querySelectorAll("[data-os]").forEach(n=>{n.style.display=n.textContent.toLowerCase().includes(t)?"":"none"})})</script>'
               '</main></body></html>')
    return ''.join(out)
