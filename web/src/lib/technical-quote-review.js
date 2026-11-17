export function technicalItemStatus(row) {
  const planned = Number(row.cantidad_prevista) || 0;
  const completed = Number(row.cantidad_realizada) || 0;
  if (planned > 0 && completed >= planned) return row.tipo === "repuesto" ? "Instalado" : "Realizado";
  return completed > 0 ? "En curso" : "Pendiente";
}

export function technicalReviewView(info, current) {
  const snapshotItems = Array.isArray(info?.technical_snapshot?.items) ? info.technical_snapshot.items : null;
  return {
    pending: Boolean(info && (!snapshotItems || info.requiere_actualizacion || info.submitted_revision !== info.scope_revision)),
    currentItems: Array.isArray(current?.items) ? current.items : null,
    snapshotItems,
  };
}
