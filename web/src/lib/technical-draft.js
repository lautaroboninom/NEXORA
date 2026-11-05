// Copia local de la carga técnica que todavía no se guardó. Sobrevive a un error de red,
// a una mano de obra mal escrita o a cerrar NEXORA, y se recupera al volver a la orden.
// Se borra solo cuando el servidor confirma el guardado.
const PREFIX = "nexora:carga-tecnica:";

export function draftKey(ingresoId) {
  return `${PREFIX}${ingresoId}`;
}

export function saveDraft(storage, ingresoId, revision, form) {
  try {
    storage?.setItem(draftKey(ingresoId), JSON.stringify({ revision, form, savedAt: Date.now() }));
  } catch {
    // Sin almacenamiento local (modo privado o cuota llena) queda solo el guardado automático.
  }
}

export function loadDraft(storage, ingresoId) {
  try {
    const value = JSON.parse(storage?.getItem(draftKey(ingresoId)) || "null");
    return value && value.form ? value : null;
  } catch {
    return null;
  }
}

export function clearDraft(storage, ingresoId) {
  try {
    storage?.removeItem(draftKey(ingresoId));
  } catch {
    // Nada que borrar si no hay almacenamiento local.
  }
}

// Una copia hecha sobre la misma revisión del servidor se retoma tal cual. Si otra persona
// guardó mientras tanto, la decisión de recuperarla es de quien la escribió.
export function draftAction(draft, serverRevision) {
  if (!draft) return "none";
  return Number(draft.revision) === Number(serverRevision) ? "restore" : "conflict";
}

// Recuperar una copia sobre una revisión distinta toma lo escrito y la revisión actual.
export function mergeDraft(serverForm, draftForm) {
  const { diagnostico, horas_mano_obra, sin_falla, observaciones, items } = draftForm;
  return { ...serverForm, diagnostico, horas_mano_obra, sin_falla, observaciones,
    items: (items || []).map((item) => (serverForm.items || []).some((current) => current.id === item.id) ? item : { ...item, id: undefined }) };
}
