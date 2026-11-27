// Unidad de medida de los repuestos. NEXORA guarda las cantidades en la unidad del stock,
// igual que Bejerman: un repuesto en metros se reserva y se consume en metros. En pantalla
// se carga y se muestra en centímetros, que es como el técnico mide una tubuladura.

export const UNIDADES = {
  unidad: { carga: "unidad", factor: 1, simboloStock: "", simboloCarga: "", etiqueta: "Unidades" },
  metro: { carga: "cm", factor: 100, simboloStock: "m", simboloCarga: "cm", etiqueta: "Metros (en las órdenes se carga en cm)" },
  kilo: { carga: "kilo", factor: 1, simboloStock: "kg", simboloCarga: "kg", etiqueta: "Kilos" },
};

// Unidades en que el técnico puede pedir un repuesto que todavía no está en el catálogo.
export const UNIDADES_SOLICITUD = [
  { value: "unidad", label: "Unidades" },
  { value: "cm", label: "Centímetros (largo)" },
];

export function normalizarUnidad(unidad) {
  const value = String(unidad || "").trim().toLowerCase();
  return Object.prototype.hasOwnProperty.call(UNIDADES, value) ? value : "unidad";
}

export const esPorLargo = (unidad) => normalizarUnidad(unidad) === "metro";
export const unidadDeCarga = (unidad) => UNIDADES[normalizarUnidad(unidad)].carga;
export const simboloCarga = (unidad) => UNIDADES[normalizarUnidad(unidad)].simboloCarga;
export const simboloStock = (unidad) => UNIDADES[normalizarUnidad(unidad)].simboloStock;

// Evita los restos binarios: 0,57 m × 100 da 57 y no 56,999…
const redondear = (number, decimales) => Number(number.toFixed(decimales));

// Cantidad guardada (en la unidad del stock) expresada en la unidad de carga: "0.07" m son "7" cm.
export function aCarga(valor, unidad) {
  if (valor === "" || valor == null) return "";
  const number = Number(valor);
  if (!Number.isFinite(number)) return String(valor);
  return String(redondear(number * UNIDADES[normalizarUnidad(unidad)].factor, 4));
}

// Lo que se escribió en la unidad de carga, en la unidad del stock: "7" cm son "0.07" m.
export function aStock(valor, unidad) {
  if (valor === "" || valor == null) return "";
  const number = Number(valor);
  if (!Number.isFinite(number)) return String(valor);
  return String(redondear(number / UNIDADES[normalizarUnidad(unidad)].factor, 6));
}

// Atributos del input de cantidad: un largo se carga en centímetros enteros.
export function pasoDeCarga(unidad) {
  return esPorLargo(unidad) ? { step: "1", min: "1" } : { step: "0.01", min: "0.01" };
}

const numero = (value) => Number(value).toLocaleString("es-AR", { maximumFractionDigits: 2 });

// La cantidad guardada como la lee una persona: "7 cm", "0,5 kg" o "2".
export function textoCantidad(valor, unidad) {
  if (valor === "" || valor == null) return "—";
  const actual = normalizarUnidad(unidad);
  const number = Number(aCarga(valor, actual));
  if (!Number.isFinite(number)) return String(valor);
  const simbolo = UNIDADES[actual].simboloCarga;
  return simbolo ? `${numero(number)} ${simbolo}` : numero(number);
}

// El stock en su propia unidad: "30 m", "2,5 kg" o "4".
export function textoStock(valor, unidad) {
  if (valor === "" || valor == null) return "—";
  const number = Number(valor);
  if (!Number.isFinite(number)) return String(valor);
  const simbolo = simboloStock(unidad);
  return simbolo ? `${numero(number)} ${simbolo}` : numero(number);
}

// Lo que pidió el técnico en una solicitud de alta: "70 cm", "1 unidad" o "2 unidades".
export function cantidadSolicitada(row) {
  if (!row || row.tipo !== "repuesto") return "";
  const number = Number(row.cantidad);
  if (!Number.isFinite(number)) return "";
  if (row.unidad === "cm") return `${numero(number)} cm`;
  return number === 1 ? "1 unidad" : `${numero(number)} unidades`;
}

// La cantidad pedida vale la pena mostrarla si es un largo o más de una unidad.
export const mostrarCantidadSolicitada = (row) => row?.tipo === "repuesto" && (row.unidad === "cm" || Number(row.cantidad) !== 1);

// Una cantidad en la unidad de la solicitud sirve para el repuesto elegido si mide lo mismo:
// centímetros para un repuesto en metros; unidades para el resto.
export function solicitudCompatible(unidadSolicitud, unidadRepuesto) {
  const pedido = String(unidadSolicitud || "unidad").toLowerCase();
  return esPorLargo(unidadRepuesto) ? pedido === "cm" : pedido !== "cm";
}
