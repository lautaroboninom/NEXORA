"""Vínculo de las fichas de NEXORA con los artículos del maestro de Bejerman SEPID.

Lo usan «Ya existe en Bejerman», sobre una ficha existente, y el alta de una ficha que nace
vinculada. Las reglas son las mismas en los dos casos: un único artículo sin variantes, con
su subrubro en el maestro, y un código que no pertenezca a otra ficha de NEXORA.
"""
import threading
import time

from rest_framework.exceptions import ValidationError

from . import repuestos_busqueda as busqueda
from .repuestos_bejerman_sync import clase_unidades, code_key, factor_conversion, fetch_catalog, truth
from .repuestos_stock import execute, json_value, query

VARIANTES = ('elemento1', 'elemento2', 'elemento3')
# Buscar lee el maestro completo (unos 3 s): se reusa un rato para poder buscar varias veces.
# Vincular lo vuelve a leer siempre.
CACHE_SEGUNDOS = 120
_cache = {'momento': 0.0, 'datos': None}
_cache_lock = threading.Lock()


def leer_maestro():
    try:
        return fetch_catalog()
    except (ValueError, RuntimeError) as exc:
        raise ValidationError(f'No se pudo leer el maestro de artículos de Bejerman: {exc}') from exc


def maestro_reciente():
    with _cache_lock:
        if _cache['datos'] is not None and time.monotonic() - _cache['momento'] < CACHE_SEGUNDOS:
            return _cache['datos']
    datos = leer_maestro()
    with _cache_lock:
        _cache.update(momento=time.monotonic(), datos=datos)
    return datos


def _tiene_variantes(row):
    return any(str(row.get(field) or '').strip() for field in VARIANTES)


def articulo_para_vincular(codigo, maestro=None):
    """(código normalizado, artículo, subrubros) del artículo con ese código, o un error si no se puede vincular."""
    code = code_key(codigo)
    if not code:
        raise ValidationError('Ingrese el código oficial de Bejerman.')
    articles, subrubros = maestro or leer_maestro()
    matches = [row for row in articles if code_key(row['codigo']) == code]
    if len(matches) != 1 or _tiene_variantes(matches[0]):
        raise ValidationError('No se encontró un único artículo sin variantes con ese código en SEPID.')
    article = matches[0]
    sub = str(article.get('subrubro') or '').strip() or None
    if sub and not any(str(row.get('codigo') or '').strip() == sub for row in subrubros):
        raise ValidationError('El subrubro del artículo no está en el maestro; actualice el catálogo y vuelva a intentar.')
    return code, article, subrubros


def ficha_con_codigo(codigo, excluir_id=None):
    """Otra ficha de NEXORA con ese código propio o vinculado: dos fichas no comparten artículo."""
    code = code_key(codigo)
    return query('SELECT id,codigo,nombre,activo FROM catalogo_repuestos WHERE id<>%s AND '
                 '(UPPER(BTRIM(bejerman_codigo))=%s OR UPPER(BTRIM(codigo))=%s) ORDER BY activo DESC,id LIMIT 1',
                 [excluir_id or 0, code, code], one=True)


def fichas_con_codigos(codigos):
    """Por código normalizado, la ficha de NEXORA que ya tiene ese código (primero las habilitadas)."""
    keys = sorted({code_key(codigo) for codigo in codigos} - {''})
    if not keys:
        return {}
    rows = query("SELECT id,codigo,nombre,activo,COALESCE(tipo_articulo,'nuevo') AS tipo_articulo,bejerman_codigo "
                 "FROM catalogo_repuestos WHERE UPPER(BTRIM(bejerman_codigo))=ANY(%s) OR UPPER(BTRIM(codigo))=ANY(%s) "
                 "ORDER BY activo DESC,id", [keys, keys])
    found = {}
    for row in rows:
        for key in (code_key(row.get('bejerman_codigo')), code_key(row.get('codigo'))):
            if key in keys and key not in found:
                found[key] = {field: row.get(field) for field in ('id', 'codigo', 'nombre', 'activo', 'tipo_articulo')}
    return found


def aplicar_vinculo(repuesto_id, article, subrubros, user_id):
    """Copia a la ficha los datos del artículo y su subrubro, y pide leer su stock."""
    sub = str(article.get('subrubro') or '').strip() or None
    for row in subrubros:
        if str(row['codigo']).strip() == sub:
            execute("""INSERT INTO repuestos_subrubros(codigo,nombre,fuente,sincronizado_at)
                VALUES (%s,%s,'bejerman',NOW()) ON CONFLICT(codigo) DO UPDATE
                SET nombre=EXCLUDED.nombre,fuente='bejerman',sincronizado_at=NOW()""", [sub, row['nombre']])
    execute('UPDATE catalogo_repuestos SET bejerman_codigo=%s,bejerman_descripcion=%s,'
            'bejerman_controla_stock=%s,bejerman_controla_partida=%s,subrubro_codigo=%s,'
            'bejerman_factor_conversion=%s,bejerman_clase=%s,unidad_medida=COALESCE(%s,unidad_medida),'
            'bejerman_tiene_um2=%s,updated_at=NOW() WHERE id=%s',
            [str(article['codigo']).strip(), article['nombre'], truth(article['controla_stock']),
             truth(article['controla_partida']), sub, factor_conversion(article.get('factor_conversion')),
             *clase_unidades(article), repuesto_id])
    execute("UPDATE repuestos_sync_estado SET requested=TRUE WHERE company_key='SEPID'")
    execute("INSERT INTO repuestos_conciliaciones(tipo,detalle,created_by) VALUES ('vinculo',%s::jsonb,%s)",
            [json_value({'repuesto_id': repuesto_id, 'codigo': article['codigo']}), user_id])


def buscar(texto, limite=15):
    """Artículos del maestro con ese código o con todas las palabras; si no hay, los más
    parecidos. Cada uno indica si ya tiene ficha en NEXORA, para usarla en vez de duplicarla."""
    texto = ' '.join(str(texto or '').split())
    if len(texto) < 2:
        raise ValidationError('Escribí al menos dos caracteres del código o de la descripción.')
    articles, subrubros = maestro_reciente()
    nombres = {str(row.get('codigo') or '').strip(): str(row.get('nombre') or '').strip() for row in subrubros}
    code = code_key(texto)
    words = busqueda.palabras(texto)
    keys = busqueda.claves_parecido(words)
    exactos, todos, parecidos = [], [], []
    for row in articles:
        if not str(row.get('codigo') or '').strip() or _tiene_variantes(row):
            continue
        texto_plano = busqueda.plano(f"{row['codigo']} {row.get('nombre') or ''}")
        if code_key(row['codigo']) == code:
            exactos.append(row)
        elif words and all(busqueda.coincide(word, texto_plano) for word in words):
            todos.append(row)
        elif keys:
            score = busqueda.puntaje(keys, texto_plano)
            if score >= busqueda.minimo_parecido(keys):
                parecidos.append((score, row))
    if exactos or todos:
        filas = [(row, False) for row in exactos + todos]
    else:
        # Más palabras en común primero; a igual puntaje se conserva el orden por código.
        parecidos.sort(key=lambda item: item[0], reverse=True)
        filas = [(row, True) for _, row in parecidos]
    total = len(filas)
    filas = filas[:limite]
    fichas = fichas_con_codigos(row['codigo'] for row, _ in filas)
    resultados = []
    for row, parecido in filas:
        sub = str(row.get('subrubro') or '').strip()
        resultados.append({
            'codigo': str(row['codigo']).strip(),
            'nombre': str(row.get('nombre') or '').strip(),
            'subrubro': sub or None,
            'subrubro_nombre': nombres.get(sub) or None,
            'controla_stock': truth(row.get('controla_stock')),
            'controla_partida': truth(row.get('controla_partida')),
            'unidad_medida': clase_unidades(row)[1],
            'parecido': parecido,
            'ficha': fichas.get(code_key(row['codigo'])),
        })
    return {'resultados': resultados, 'total': total}
