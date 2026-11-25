// Filtro de repuestos en pantalla, con las mismas reglas que la búsqueda del servidor
// (api/service/repuestos_busqueda.py): cada palabra por separado, sin importar mayúsculas,
// acentos ni el separador decimal, y parecidos cuando ninguno tiene todas las palabras.

const PALABRAS_VACIAS = new Set(["para", "con", "del", "las", "los", "por", "sin", "una", "uno", "unas", "unos"]);
const DECIMAL = /(?<=\d)[.,](?=\d)/g;
const NUMERO = /^(\d+)(?:[.,](\d+))?/;
const BORDES = /^[()[\]{}.,;:"'¿?¡!]+|[()[\]{}.,;:"'¿?¡!]+$/g;

export const plano = (texto) => String(texto ?? "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();

export const palabras = (texto, maximo = 10) => plano(texto).split(/\s+/).filter(Boolean).slice(0, maximo);

const variantes = (palabra) => [...new Set([palabra, palabra.replace(DECIMAL, "."), palabra.replace(DECIMAL, ",")])];

const coincide = (palabra, texto) => variantes(palabra).some((variante) => texto.includes(variante));

// Un número se compara como número: «80mah» coincide con «80mA», pero no con «180» ni con «8,80».
function patronNumero(clave) {
  const match = NUMERO.exec(clave);
  if (!match) return null;
  const [, entero, decimales] = match;
  return new RegExp(`(?<![0-9])(?<![0-9][.,])${entero}${decimales ? `[.,]${decimales}` : ""}(?![.,]?[0-9])`);
}

function clavesParecido(lista) {
  const claves = [];
  for (const palabra of lista) {
    const clave = palabra.replace(BORDES, "");
    if (clave.length >= 3 && !PALABRAS_VACIAS.has(clave) && !claves.some((item) => item.clave === clave)) {
      claves.push({ clave, numero: patronNumero(clave) });
    }
  }
  return claves;
}

const textoDe = (row) => plano(`${row.codigo || ""} ${row.nombre || ""}`);

/**
 * Devuelve { rows, parecidos }. Sin texto, todos los repuestos. Con texto, los que tienen todas
 * las palabras; si no hay ninguno, los que comparten más palabras, marcados como parecidos.
 */
export function filtrarRepuestos(repuestos, texto) {
  const lista = palabras(texto);
  if (!lista.length) return { rows: repuestos, parecidos: false };
  const indexados = repuestos.map((row) => ({ row, texto: textoDe(row) }));
  const exactos = indexados.filter((item) => lista.every((palabra) => coincide(palabra, item.texto)));
  if (exactos.length) return { rows: exactos.map((item) => item.row), parecidos: false };
  const claves = clavesParecido(lista);
  if (!claves.length) return { rows: [], parecidos: false };
  const minimo = Math.min(2, claves.length);
  const puntuados = indexados
    .map((item) => ({ row: item.row, puntaje: claves.filter(({ clave, numero }) => (numero ? numero.test(item.texto) : coincide(clave, item.texto))).length }))
    .filter((item) => item.puntaje >= minimo);
  // Sort es estable: a igual puntaje se conserva el orden de la lista.
  puntuados.sort((a, b) => b.puntaje - a.puntaje);
  return { rows: puntuados.map((item) => item.row), parecidos: puntuados.length > 0 };
}
