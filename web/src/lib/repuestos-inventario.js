export const DEPOSITO_TALLER = "TALLER";

export const codigoOficialRepuesto = (item) => item?.bejerman_codigo || item?.codigo || "";

// Usado: stock sólo en NEXORA, depósito Taller. Nuevo: stock legal en Bejerman (VAL y SAR).
export const esRepuestoUsado = (item) => item?.tipo_articulo === "usado";

export const etiquetaDeposito = (codigo) => (codigo === DEPOSITO_TALLER ? "Taller" : codigo || "");

// Se muestra en gris junto al nombre en los buscadores, porque dos fichas pueden llamarse igual.
// Sin el dato (por ejemplo, un trabajo) no se muestra nada.
export function etiquetaTipoArticulo(item) {
  const tipo = String(item?.tipo_articulo || "").trim().toLowerCase();
  return tipo === "nuevo" || tipo === "usado" ? `(${tipo})` : "";
}

export function stockRepuesto(item, deposito = "") {
  if (!deposito) return item || {};
  return (item?.stock_depositos || []).find((row) => row.deposito === deposito) || {};
}

export function cumpleTipoRepuesto(item, tipo = "") {
  if (!tipo) return true;
  return (esRepuestoUsado(item) ? "usado" : "nuevo") === tipo;
}

// Taller es sólo de usados; VAL y SAR, sólo de nuevos.
export function cumpleDepositoRepuesto(item, deposito = "") {
  if (!deposito) return true;
  return esRepuestoUsado(item) === (deposito === DEPOSITO_TALLER);
}

export function cumpleDisponibilidadRepuesto(item, disponibilidad = "", deposito = "") {
  if (!disponibilidad) return true;
  const usado = esRepuestoUsado(item);
  if (disponibilidad === "pendiente") return !usado && !item.bejerman_vinculado;
  if (disponibilidad === "sync") return !usado && item.bejerman_vinculado && item.controla_stock !== false && !["ok", "sincronizado"].includes(item.estado_sync);
  const stock = stockRepuesto(item, deposito);
  if (!usado && (!item.bejerman_vinculado || item.controla_stock === false)) return false;
  if (stock.disponible == null) return false;
  const available = Number(stock.disponible);
  if (!Number.isFinite(available)) return false;
  if (disponibilidad === "disponible") return available > 0;
  if (disponibilidad === "agotado") return available <= 0;
  if (disponibilidad === "bajo") return available <= Number(item.stock_min || 0);
  return true;
}

// Bejerman guarda una fecha por lote: el vencimiento o, si no se cargó, el ingreso.
export function fechaLote(value) {
  if (!value) return "";
  const [year, month, day] = String(value).slice(0, 10).split("-");
  return year && month && day ? `${day}/${month}/${year}` : String(value);
}
