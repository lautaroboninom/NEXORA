export function normalizeInstitutionSearch(value) {
  return String(value ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es").trim();
}

export function matchesInstitution(customer, query) {
  const fields = [customer.razon_social, customer.alias_interno, customer.cod_empresa, customer.cuit,
    String(customer.cuit || "").replace(/\D/g, "")].map(normalizeInstitutionSearch).join(" ");
  return normalizeInstitutionSearch(query).split(/\s+/).filter(Boolean).every((term) => fields.includes(term));
}

export function institutionHasPlan(customer) {
  return Boolean(customer?.preventivo_plan_id || customer?.plan?.id);
}

export function institutionRows(customers, { query = "", state = "", draftsOnly = false } = {}) {
  const priority = { vencido: 0, proximo: 1, al_dia: 2 };
  return customers.filter((customer) => institutionHasPlan(customer)
    && matchesInstitution(customer, query)
    && (!state || customer.preventivo_estado === state)
    && (!draftsOnly || customer.borrador_revision_id))
    .sort((a, b) => (priority[a.preventivo_estado] ?? 3) - (priority[b.preventivo_estado] ?? 3)
      || String(a.plan?.proxima_revision_fecha || a.proxima_revision_fecha || "9999").localeCompare(String(b.plan?.proxima_revision_fecha || b.proxima_revision_fecha || "9999"))
      || String(a.razon_social).localeCompare(String(b.razon_social), "es", { sensitivity: "base" })
      || Number(a.customer_id) - Number(b.customer_id));
}

export function institutionDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ""));
  return match ? `${match[3]}/${match[2]}/${match[1]}` : "—";
}

export function institutionPeriod(plan) {
  const count = Number(plan?.periodicidad_valor || 0);
  const units = { dias: ["día", "días"], meses: ["mes", "meses"], anios: ["año", "años"] };
  return count ? `Cada ${count} ${(units[plan.periodicidad_unidad] || ["", ""])[count === 1 ? 0 : 1]}` : "Sin periodicidad";
}

export function institutionPlanPayload(form) {
  const value = Number(form.periodicidad_valor);
  const notice = Number(form.aviso_anticipacion_dias);
  if (!Number.isInteger(value) || value < 1) throw new Error("La periodicidad debe ser un número entero mayor que cero.");
  if (!["dias", "meses", "anios"].includes(form.periodicidad_unidad)) throw new Error("Seleccione una unidad de periodicidad válida.");
  if (form.aviso_anticipacion_dias === "" || !Number.isInteger(notice) || notice < 0) throw new Error("El aviso debe ser un número entero igual o mayor que cero.");
  const payload = {
    periodicidad_valor: value, periodicidad_unidad: form.periodicidad_unidad,
    aviso_anticipacion_dias: notice, ultima_revision_fecha: form.ultima_revision_fecha || null,
    proxima_revision_fecha: form.proxima_revision_fecha || null, activa: Boolean(form.activa),
    observaciones: String(form.observaciones || "").trim(),
  };
  // En PATCH, omitir la próxima fecha permite que la API la recalcule desde la última.
  if (payload.ultima_revision_fecha && !payload.proxima_revision_fecha) delete payload.proxima_revision_fecha;
  return payload;
}

export function revisionItemPayload(item) {
  return {
    estado_item: item.estado_item || "pendiente", motivo_no_control: item.motivo_no_control || "",
    ubicacion_detalle: item.ubicacion_detalle || "", accesorios_cambiados: Boolean(item.accesorios_cambiados),
    accesorios_detalle: item.accesorios_detalle || "", notas: item.notas || "",
    arrastrar_proxima: item.arrastrar_proxima ?? (item.estado_item !== "retirado"),
    equipo_snapshot: item.equipo_snapshot || "", serie_snapshot: item.serie_snapshot || "",
    interno_snapshot: item.interno_snapshot || "", orden: item.orden || 1,
  };
}

export function changedRevisionItems(items, originalItems) {
  const originals = new Map(originalItems.map((item) => [item.id, JSON.stringify(revisionItemPayload(item))]));
  return items.filter((item) => JSON.stringify(revisionItemPayload(item)) !== originals.get(item.id));
}

// Cada respuesta confirmada actualiza la base local; un error conserva el resto del borrador.
export async function saveRevisionDraft({ items, originalItems, saveItem, onSaved }) {
  const changed = changedRevisionItems(items, originalItems);
  for (const item of changed) {
    if (item.estado_item === "no_controlado" && !String(item.motivo_no_control || "").trim()) {
      throw new Error(`Indique el motivo de no control para ${item.equipo_snapshot || `el elemento #${item.id}`}.`);
    }
  }
  for (const item of changed) {
    const response = await saveItem(item.id, revisionItemPayload(item));
    onSaved({ ...item, ...response?.item });
  }
}
