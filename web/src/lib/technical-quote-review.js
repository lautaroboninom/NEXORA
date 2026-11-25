export function technicalItemStatus(row) {
  const planned = Number(row.cantidad_prevista) || 0;
  const completed = Number(row.cantidad_realizada) || 0;
  if (planned > 0 && completed >= planned) return row.tipo === "repuesto" ? "Instalado" : "Realizado";
  return completed > 0 ? "En curso" : "Pendiente";
}

const toCents = (value) => Math.round(Number(value) * 100);

// Un importe vacío vuelve al del catálogo, como al guardar.
function centsOf(text, fallback) {
  const typed = String(text ?? "").trim();
  const value = typed === "" ? fallback : typed;
  return value != null && value !== "" && Number.isFinite(Number(value)) && Number(value) >= 0 ? toCents(value) : null;
}

// Antes, una orden sin falla se cobraba fija con la tarifa general de diagnóstico y limpieza,
// sin elegir trabajos. Esos cálculos se muestran como el cobro por trabajos equivalente.
export function normalizedLabor(labor) {
  if (!labor?.sin_falla || "diagnostico" in labor) return labor;
  const fee = labor.tarifa_diagnostico ?? null;
  return {
    ...labor,
    modo_cobro: "trabajos",
    diagnostico: { cobrar: !labor.bonificado, precio_catalogo: fee, precio_revisado: null, precio: fee },
    trabajos: (labor.trabajos || []).map((row) => ({ ...row, cobrar: false })),
  };
}

// Por trabajos se suma solo lo tildado: el diagnóstico y limpieza de una orden sin falla y cada
// trabajo realizado. Sin nada tildado, el presupuesto cobra únicamente los repuestos.
export function chargePreview(rows, prices, charged, fee, feeCharged, feePrice) {
  const lines = rows.map((row) => {
    const unit = centsOf(prices[row.technical_item_id], row.precio_catalogo);
    return { ...row, cobrar: charged[row.technical_item_id] ?? row.cobrar !== false, cents: unit == null ? null : Math.round(Number(row.cantidad) * unit) };
  });
  const feeCents = fee ? centsOf(feePrice, fee.precio_catalogo) : null;
  const billed = [...(fee && feeCharged ? [feeCents] : []), ...lines.filter((row) => row.cobrar).map((row) => row.cents)];
  const missing = billed.filter((cents) => cents == null).length;
  return { lines, feeCents, count: billed.length, missing, amount: missing ? null : billed.reduce((sum, cents) => sum + cents, 0) / 100 };
}

export function technicalReviewView(info, current) {
  const snapshotItems = Array.isArray(info?.technical_snapshot?.items) ? info.technical_snapshot.items : null;
  return {
    pending: Boolean(info && (!snapshotItems || info.requiere_actualizacion || info.submitted_revision !== info.scope_revision)),
    currentItems: Array.isArray(current?.items) ? current.items : null,
    snapshotItems,
  };
}
