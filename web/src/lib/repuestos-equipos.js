// Equipos de un repuesto: «Marca», «Marca | Modelo» o «Marca | Modelo | Variante».
// Una línea ya agregada cubre ese mismo equipo y todo lo que cuelga de él: agregar
// «BMC | AUTO BPAP G2» cubre también cada una de sus variantes. Se compara tramo por tramo y
// con el nombre completo (G2 no cubre G2S), sin importar mayúsculas, acentos ni espacios.
// Una variante agregada no cubre su modelo: el modelo sigue ofreciéndose.
import { norm } from "./ui-helpers.js";

const tramos = (valor) =>
  String(valor ?? "")
    .split("|")
    .map((tramo) => norm(tramo).replace(/\s+/g, " ").trim())
    .filter(Boolean);

const cubre = (linea, opcion) =>
  linea.length > 0 && linea.length <= opcion.length && linea.every((tramo, i) => tramo === opcion[i]);

const prepararLineas = (lineas) =>
  (lineas || []).map((texto) => ({ texto, tramos: tramos(texto) })).filter((linea) => linea.tramos.length);

function lineaQueCubre(opcion, lineasPreparadas) {
  const partes = tramos(opcion);
  if (!partes.length) return null;
  return lineasPreparadas.find((linea) => cubre(linea.tramos, partes)) || null;
}

// Las opciones que todavía se pueden agregar, en el mismo orden.
export function equiposSinCubrir(opciones, lineas) {
  const preparadas = prepararLineas(lineas);
  if (!preparadas.length) return [...(opciones || [])];
  return (opciones || []).filter((opcion) => !lineaQueCubre(opcion, preparadas));
}

// Por qué no se puede agregar ese equipo; vacío si todavía se puede.
export function motivoEquipoCubierto(opcion, lineas) {
  const linea = lineaQueCubre(opcion, prepararLineas(lineas));
  if (!linea) return "";
  return tramos(opcion).length === linea.tramos.length
    ? "Ese equipo ya está agregado."
    : `Ese equipo ya está incluido en «${linea.texto}».`;
}

// ¿Lo que se escribió coincide con equipos que ya están agregados? Sirve para avisarlo cuando la
// lista queda vacía, en vez de un «Sin resultados» que parezca un faltante.
export function hayEquiposYaAgregados(opciones, lineas, texto) {
  const preparadas = prepararLineas(lineas);
  if (!preparadas.length) return false;
  const buscado = norm(texto).replace(/\s+/g, " ").trim();
  return (opciones || []).some((opcion) =>
    norm(opcion).includes(buscado) && lineaQueCubre(opcion, preparadas));
}
