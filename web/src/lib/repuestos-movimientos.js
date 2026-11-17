// Etiquetas del historial de repuestos: el backend devuelve códigos estables.

export const TIPOS_MOVIMIENTO = [
  { value: "compra", label: "Compra" },
  { value: "consumo", label: "Consumo" },
  { value: "devolucion", label: "Devolución" },
  { value: "ajuste_conteo", label: "Ajuste por conteo" },
  { value: "conteo", label: "Conteo sin movimiento" },
  { value: "ajuste", label: "Ajuste anterior" },
];

const ESTADOS = {
  confirmado: { label: "Confirmado en Bejerman", tone: "green" },
  pendiente: { label: "Pendiente de Bejerman", tone: "amber" },
  a_verificar: { label: "A verificar en Bejerman", tone: "amber" },
  bloqueado: { label: "Bloqueado", tone: "red" },
  descartado: { label: "Descartado", tone: "slate" },
  local: { label: "Taller (NEXORA)", tone: "blue" },
  historico_local: { label: "Histórico local", tone: "slate" },
  sin_movimiento: { label: "Sin diferencia", tone: "slate" },
  sin_control_stock: { label: "Sin control de stock en Bejerman", tone: "slate" },
  observacion: { label: "Observación anterior al ajuste", tone: "slate" },
  reemplazado: { label: "Reemplazado por otro conteo", tone: "slate" },
};

export function etiquetaTipoMovimiento(tipo) {
  return TIPOS_MOVIMIENTO.find((row) => row.value === tipo)?.label || tipo || "—";
}

export function estadoMovimiento(estado) {
  return ESTADOS[estado] || { label: estado || "—", tone: "slate" };
}

// Las salidas llevan el signo menos tipográfico; las entradas, el más.
export function cantidadConSigno(value) {
  if (value == null || value === "") return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  const text = Math.abs(number).toLocaleString("es-AR", { maximumFractionDigits: 4 });
  if (number > 0) return `+${text}`;
  if (number < 0) return `−${text}`;
  return "0";
}
