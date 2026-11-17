export function normalizeInstitutionSearch(value) {
  return String(value ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es").trim();
}

export function matchesInstitution(customer, query) {
  const fields = [customer.razon_social, customer.alias_interno, customer.cod_empresa, customer.cuit,
    String(customer.cuit || "").replace(/\D/g, "")].map(normalizeInstitutionSearch).join(" ");
  return normalizeInstitutionSearch(query).split(/\s+/).filter(Boolean).every((term) => fields.includes(term));
}

// Para encontrar el equipo que se tiene enfrente en una revisión larga: por nombre, N/S, interno o ubicación.
export function matchesRevisionItem(item, query) {
  const fields = [item.equipo_snapshot, item.serie_snapshot, item.interno_snapshot, item.ubicacion_detalle].map(normalizeInstitutionSearch).join(" ");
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

// Espejo de `_add_period` de la API: sumar meses o años respeta el último día del mes.
export function addInstitutionPeriod(value, count, unit) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ""));
  const amount = Number(count);
  if (!match || !Number.isInteger(amount) || amount < 1) return "";
  let year = Number(match[1]);
  let month = Number(match[2]);
  const day = Number(match[3]);
  if (unit === "dias") return new Date(Date.UTC(year, month - 1, day + amount)).toISOString().slice(0, 10);
  if (unit === "meses") {
    const month0 = month - 1 + amount;
    year += Math.floor(month0 / 12);
    month = (month0 % 12) + 1;
  } else if (unit === "anios") year += amount;
  else return "";
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return `${year}-${String(month).padStart(2, "0")}-${String(Math.min(day, lastDay)).padStart(2, "0")}`;
}

export function institutionDueText(days) {
  if (days === null || days === undefined || days === "") return "";
  const count = Number(days);
  if (!Number.isInteger(count)) return "";
  if (count < -1) return `Venció hace ${-count} días`;
  if (count === -1) return "Venció ayer";
  if (count === 0) return "Vence hoy";
  return count === 1 ? "Vence mañana" : `Vence en ${count} días`;
}

// Cerrar una visita más vieja que la última registrada no mueve el vencimiento (igual que la API).
export function nextRevisionPreview(plan, visitDate) {
  if (!plan || !visitDate) return { date: "", moves: false };
  const last = plan.ultima_revision_fecha || "";
  if (last && visitDate < last) return { date: plan.proxima_revision_fecha || "", moves: false };
  return { date: addInstitutionPeriod(visitDate, plan.periodicidad_valor, plan.periodicidad_unidad), moves: true };
}

export function revisionProgress(items) {
  const counts = { pendiente: 0, ok: 0, no_controlado: 0, retirado: 0 };
  for (const item of items) counts[item.estado_item] = (counts[item.estado_item] || 0) + 1;
  return { total: items.length, done: items.length - counts.pendiente, counts };
}

// Sólo viaja lo que cambió: corregir el resumen no tiene que recalcular el vencimiento.
export function revisionHeaderPayload(form, original) {
  const payload = {};
  if ((form.fecha_realizada || "") !== (original.fecha_realizada || "")) payload.fecha_realizada = form.fecha_realizada || null;
  const resumen = String(form.resumen || "").trim();
  if (resumen !== String(original.resumen || "").trim()) payload.resumen = resumen;
  return payload;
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
// Va de a varios a la vez: con «Marcar todo OK» en una institución de 150+ equipos, uno por uno tardaba demasiado.
export async function saveRevisionDraft({ items, originalItems, saveItem, onSaved, concurrency = 4 }) {
  const changed = changedRevisionItems(items, originalItems);
  for (const item of changed) {
    if (item.estado_item === "no_controlado" && !String(item.motivo_no_control || "").trim()) {
      throw new Error(`Indique el motivo de no control para ${item.equipo_snapshot || `el elemento #${item.id}`}.`);
    }
  }
  let next = 0;
  let failure = null;
  const worker = async () => {
    while (!failure && next < changed.length) {
      const item = changed[next++];
      try {
        const response = await saveItem(item.id, revisionItemPayload(item));
        onSaved({ ...item, ...response?.item });
      } catch (err) { failure ||= { err }; }
    }
  };
  await Promise.all(Array.from({ length: Math.min(concurrency, changed.length) }, worker));
  if (failure) throw failure.err;
}
