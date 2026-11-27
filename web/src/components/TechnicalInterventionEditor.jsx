import { useEffect, useRef, useState } from "react";
import { getTechnicalIntervention, saveTechnicalIntervention, submitTechnicalIntervention, getTechnicalParts, getTechnicalInterventionWorks, requestTechnicalCatalogItem } from "../lib/api";
import { hoursTextFromMinutes, minutesFromHoursText } from "../lib/labor-hours";
import { clearDraft, draftAction, loadDraft, mergeDraft, saveDraft } from "../lib/technical-draft";
import { etiquetaTipoArticulo } from "../lib/repuestos-inventario";
import { aCarga, aStock, cantidadSolicitada, esPorLargo, mostrarCantidadSolicitada, pasoDeCarga, UNIDADES_SOLICITUD } from "../lib/repuestos-unidades";

// Nuevo o usado, en gris junto al nombre: dos repuestos pueden llamarse igual.
function TipoArticulo({ item }) {
  const etiqueta = etiquetaTipoArticulo(item);
  return etiqueta ? <span className="text-gray-500"> {etiqueta}</span> : null;
}

export const TECHNICAL_STATUS_LABELS = {
  en_preparacion: "En preparación", listo_revision: "Listo para revisar",
  alta_pendiente: "Alta de catálogo pendiente", ampliacion_pendiente: "Ampliación pendiente", historico: "Carga anterior",
};

function prepareForm(value) {
  return { ...value, horas_mano_obra: hoursTextFromMinutes(value.minutos_estimados), items: value.items.map((item) => {
    const quantity = Math.max(Number(item.cantidad_prevista), Number(item.cantidad_realizada));
    return { ...item, key: `id-${item.id}`, cantidad_prevista: quantity, realizado: quantity > 0 && Number(item.cantidad_realizada) >= quantity };
  }) };
}

// Pausa de escritura tras la cual se guarda solo, como el diagnóstico anterior.
const AUTOSAVE_DELAY_MS = 800;

function draftStorage() {
  try { return window.localStorage; } catch { return null; }
}
let newItemSequence = 0;

// Un repuesto que se mide por largo entra sin cantidad: hasta que se indican los cm no se guarda.
function partWithoutLength(form) {
  return form.items.find((item) => item.tipo === "repuesto" && esPorLargo(item.unidad_medida) && !(Number(item.cantidad_prevista) > 0)) || null;
}

function payloadProblem(form) {
  if (minutesFromHoursText(form.horas_mano_obra) === null) return "Ingresá la mano de obra en horas, por ejemplo 1,5.";
  const part = partWithoutLength(form);
  return part ? `Indicá el largo en cm de «${part.descripcion}».` : "";
}

function buildPayload(form) {
  const minutes = minutesFromHoursText(form.horas_mano_obra);
  if (minutes === null || partWithoutLength(form)) return null;
  return { revision: form.revision, diagnostico: form.diagnostico, minutos_estimados: minutes,
    sin_falla: form.sin_falla, observaciones: form.observaciones,
    items: form.items.map(({ id, tipo, trabajo_id, repuesto_id, cantidad_prevista, cantidad_realizada, realizado, lote_numero_serie, observaciones }) =>
      ({ id, tipo, trabajo_id, repuesto_id, cantidad_prevista,
        cantidad_realizada: realizado ? cantidad_prevista : Math.min(Number(cantidad_realizada), Number(cantidad_prevista)),
        lote_numero_serie: tipo === "repuesto" ? lote_numero_serie || "" : "", observaciones })) };
}

export function LaborHoursInput({ value, onChange, onBlur, disabled, label = "Mano de obra (horas)" }) {
  return <label className="block text-sm font-medium">{label}
    <input aria-label={label} type="text" inputMode="decimal" className="block border rounded p-2 w-40 mt-1 font-normal" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} onBlur={onBlur} onKeyDown={(e) => { if (e.key === "Enter" && onBlur) { e.preventDefault(); e.currentTarget.blur(); } }} placeholder="Ej.: 1,5" />
  </label>;
}

const normalizeText = (value) => String(value || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

function equipmentSummary(lines) {
  return lines.length > 3 ? `${lines.slice(0, 3).join("; ")} y ${lines.length - 3} más` : lines.join("; ");
}

// Selector con lista desplegable, como el de repuestos del presupuesto, agrupado por asociación al equipo.
function CatalogCombobox({ id, label, placeholder, value, onChange, groups, onPick, renderOption, emptyText, hint, disabled }) {
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const listRef = useRef(null);
  const options = groups.flatMap((group) => group.rows);
  let offset = 0;
  const visibleGroups = groups.filter((group) => group.rows.length).map((group) => { const start = offset; offset += group.rows.length; return { ...group, start }; });
  useEffect(() => { setHighlight(0); }, [value, open]);
  useEffect(() => { if (open) listRef.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" }); }, [open, highlight]);
  function pick(row) { onPick(row); setOpen(false); }
  function handleKeyDown(e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) { setOpen(true); return; }
      if (options.length) setHighlight((current) => (current + (e.key === "ArrowDown" ? 1 : -1) + options.length) % options.length);
    } else if (e.key === "Enter" && open && options.length) {
      e.preventDefault();
      pick(options[Math.min(highlight, options.length - 1)]);
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      setOpen(false);
    }
  }
  return <div className="relative min-w-0">
    <label htmlFor={id} className="block text-sm font-medium mb-1">{label}</label>
    <input id={id} role="combobox" aria-expanded={open && !disabled} aria-controls={`${id}-options`} aria-autocomplete="list" autoComplete="off"
      aria-activedescendant={open && options.length ? `${id}-option-${Math.min(highlight, options.length - 1)}` : undefined}
      className="border rounded p-2 w-full" value={value} disabled={disabled} placeholder={placeholder}
      onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={handleKeyDown}
      onChange={(e) => { onChange(e.target.value); setOpen(true); }} />
    {open && !disabled && <div ref={listRef} id={`${id}-options`} role="listbox" aria-label={label} className="absolute z-30 mt-1 w-full max-h-72 overflow-auto rounded border bg-white shadow" style={{ overscrollBehavior: "contain" }} onMouseDown={(e) => e.preventDefault()}>
      {visibleGroups.map((group) => <div key={group.title} role="group" aria-label={group.title}>
        <div className="sticky top-0 border-b bg-slate-100 px-2 py-1 text-xs font-semibold text-slate-600">{group.title}</div>
        {group.rows.map((row, index) => <button key={row.id} id={`${id}-option-${group.start + index}`} type="button" role="option" tabIndex={-1}
          aria-selected={group.start + index === highlight} className={`block w-full text-left px-2 py-1 hover:bg-gray-100 ${group.start + index === highlight ? "bg-gray-100" : ""}`}
          onMouseEnter={() => setHighlight(group.start + index)} onClick={() => pick(row)}>{renderOption(row)}</button>)}
      </div>)}
      {!options.length && <p className="px-2 py-1 text-xs text-gray-500">{emptyText}</p>}
      {hint && options.length > 0 && <p className="border-t px-2 py-1 text-xs text-gray-500">{hint}</p>}
    </div>}
  </div>;
}

export default function TechnicalInterventionEditor({ ingresoId, disabled = false, onSaved, onDirtyChange, refreshKey }) {
  const [form, setForm] = useState(null);
  const [works, setWorks] = useState([]);
  const [parts, setParts] = useState([]);
  const [search, setSearch] = useState("");
  const [workSearch, setWorkSearch] = useState("");
  const [catalogVersion, setCatalogVersion] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [request, setRequest] = useState({ tipo: "repuesto", nombre: "", cantidad: 1, unidad: "unidad", observaciones: "" });
  const [showRequest, setShowRequest] = useState(false);
  const [saving, setSaving] = useState(false);
  const [pendingDraft, setPendingDraft] = useState(null);
  const statusRef = useRef({ dirty, busy, ingresoId });
  const loadedIngresoRef = useRef(ingresoId);
  const loadSequence = useRef(0);
  // Autoguardado: la versión cuenta las ediciones locales para saber si lo guardado está al día.
  const formRef = useRef(null);
  const editVersion = useRef(0);
  const savedVersion = useRef(0);
  const saveInFlight = useRef(null);
  const mountedRef = useRef(true);
  statusRef.current = { dirty, busy, ingresoId };
  formRef.current = form;
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  async function saveNow() {
    while (saveInFlight.current) await saveInFlight.current.catch(() => null);
    const snapshot = formRef.current;
    const version = editVersion.current;
    if (!snapshot || !statusRef.current.dirty || version === savedVersion.current) return snapshot;
    const payload = buildPayload(snapshot);
    if (!payload) throw new Error(payloadProblem(snapshot) || "Revisá la carga antes de guardarla.");
    setSaving(true);
    // keepalive: si se cierra la pestaña mientras guarda, el pedido igual termina.
    const request = saveTechnicalIntervention(ingresoId, payload, { keepalive: true });
    saveInFlight.current = request;
    try {
      const value = await request;
      savedVersion.current = version;
      if (statusRef.current.ingresoId !== ingresoId) return value;
      if (editVersion.current === version) {
        clearDraft(draftStorage(), ingresoId);
        setForm(prepareForm(value)); statusRef.current.dirty = false; setDirty(false);
      } else {
        // Se siguió escribiendo durante el guardado: se conservan esas ediciones y se toman
        // la revisión nueva y los identificadores de los artículos recién agregados.
        const saved = prepareForm(value);
        const idByKey = Object.fromEntries(snapshot.items.map((item, index) => [item.key, saved.items[index]?.id]));
        setForm((old) => ({ ...old, revision: saved.revision, scope_revision: saved.scope_revision, estado_revision: saved.estado_revision,
          items: old.items.map((item) => item.id || !idByKey[item.key] ? item : { ...item, id: idByKey[item.key], key: `id-${idByKey[item.key]}` }) }));
      }
      // Lo guardado queda asociado al equipo: las listas se actualizan con esa asociación.
      if (snapshot.items.some((item) => !item.id)) { setWorks(await getTechnicalInterventionWorks(ingresoId)); setCatalogVersion((current) => current + 1); }
      await onSaved?.();
      return value;
    } finally {
      if (saveInFlight.current === request) saveInFlight.current = null;
      setSaving(false);
    }
  }

  // Guarda lo pendiente sin esperar la respuesta: al cambiar de pestaña u orden y al cerrar NEXORA.
  // Lo pendiente queda además en la copia local, que solo se borra cuando el servidor confirma:
  // si el guardado falla o la mano de obra no es válida, se recupera al volver a la orden.
  function flushPending() {
    const snapshot = formRef.current;
    if (!snapshot || !statusRef.current.dirty || editVersion.current === savedVersion.current) return true;
    const id = statusRef.current.ingresoId;
    saveDraft(draftStorage(), id, snapshot.revision, snapshot);
    const payload = buildPayload(snapshot);
    if (!payload) return false;
    const version = editVersion.current;
    const send = async () => {
      if (saveInFlight.current) {
        const previous = await saveInFlight.current.catch(() => null);
        if (previous) payload.revision = previous.revision;
      }
      const value = await saveTechnicalIntervention(id, payload, { keepalive: true });
      if (editVersion.current === version || !mountedRef.current) clearDraft(draftStorage(), id);
      // Si la página siguió abierta, el formulario toma la revisión guardada.
      if (!mountedRef.current || statusRef.current.ingresoId !== id) return value;
      savedVersion.current = version;
      if (editVersion.current === version) { setForm(prepareForm(value)); statusRef.current.dirty = false; setDirty(false); }
      else setForm((old) => ({ ...old, revision: value.revision }));
      return value;
    };
    const request = send();
    saveInFlight.current = request;
    request.catch(() => null).finally(() => { if (saveInFlight.current === request) saveInFlight.current = null; });
    return true;
  }

  async function refreshData({ allowBusy = false } = {}) {
    if (statusRef.current.dirty || (statusRef.current.busy && !allowBusy)) return;
    const sequence = ++loadSequence.current;
    const [value, catalog] = await Promise.all([getTechnicalIntervention(ingresoId), getTechnicalInterventionWorks(ingresoId)]);
    if (sequence !== loadSequence.current || statusRef.current.ingresoId !== ingresoId ||
        statusRef.current.dirty || (statusRef.current.busy && !allowBusy)) return;
    savedVersion.current = editVersion.current;
    const prepared = prepareForm(value);
    // Lo que no se llegó a guardar en una visita anterior se retoma; si otra persona guardó
    // mientras tanto, se ofrece recuperarlo sin pisar lo de ella.
    const draft = loadDraft(draftStorage(), ingresoId);
    const action = draftAction(draft, prepared.revision);
    if (action === "restore" && prepared.puede_editar) {
      editVersion.current += 1; statusRef.current.dirty = true;
      setForm(mergeDraft(prepared, draft.form)); setDirty(true); setNotice("Se recuperaron cambios que no se habían llegado a guardar.");
    } else {
      setForm(prepared); setDirty(false);
    }
    setPendingDraft(action === "conflict" && prepared.puede_editar ? draft : null);
    setWorks(catalog); setCatalogVersion((version) => version + 1);
  }

  useEffect(() => {
    let alive = true;
    if (loadedIngresoRef.current !== ingresoId) {
      loadedIngresoRef.current = ingresoId;
      statusRef.current.dirty = false;
      setForm(null); setDirty(false); setError(""); setNotice("");
    }
    refreshData().catch((e) => { if (alive) setError(e.message); });
    return () => { alive = false; loadSequence.current += 1; };
  }, [ingresoId, refreshKey]);
  useEffect(() => {
    let alive = true;
    const onFocus = () => refreshData().catch((e) => { if (alive) setError(e.message); });
    window.addEventListener("focus", onFocus);
    return () => { alive = false; window.removeEventListener("focus", onFocus); };
  }, [ingresoId]);
  useEffect(() => { onDirtyChange?.(dirty); }, [dirty, onDirtyChange]);
  // Cada cambio sin guardar queda en la copia local de esta orden.
  useEffect(() => {
    if (dirty && form && String(form.ingreso_id) === String(ingresoId)) saveDraft(draftStorage(), ingresoId, form.revision, form);
  }, [form, dirty, ingresoId]);
  useEffect(() => {
    // Sin el largo de un repuesto no se autoguarda: el estado lo pide y la copia local lo conserva.
    if (!dirty || busy || disabled || !form?.puede_editar || partWithoutLength(form)) return undefined;
    const timer = setTimeout(() => {
      saveNow().catch((e) => setError(`${e.message}${e.status === 409 ? " Recargá la ficha para ver los cambios de la otra persona." : ""}`));
    }, AUTOSAVE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [form, dirty, busy, disabled]);
  // Al cambiar de pestaña o de orden, el editor se desmonta o cambia de OS: se guarda lo pendiente.
  useEffect(() => () => { flushPending(); }, [ingresoId]);
  useEffect(() => {
    if (!dirty) return undefined;
    const onHide = () => { if (document.visibilityState === "hidden") saveNow().catch((e) => setError(e.message)); };
    // Si la mano de obra no es válida no se puede guardar: ahí sí se avisa antes de salir.
    const listener = (e) => { if (!flushPending()) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", listener);
    document.addEventListener("visibilitychange", onHide);
    return () => { window.removeEventListener("beforeunload", listener); document.removeEventListener("visibilitychange", onHide); };
  }, [dirty]);
  useEffect(() => {
    let alive = true;
    const timer = setTimeout(() => getTechnicalParts(ingresoId, search)
      .then((rows) => { if (alive) setParts(rows); })
      .catch((e) => { if (alive) setError(e.message); }), 250);
    return () => { alive = false; clearTimeout(timer); };
  }, [ingresoId, search, catalogVersion]);
  // Los avisos de éxito se van solos; los errores quedan hasta cerrarlos o hasta la próxima acción.
  useEffect(() => {
    if (!notice) return undefined;
    const timer = setTimeout(() => setNotice(""), 8000);
    return () => clearTimeout(timer);
  }, [notice]);

  function change(patch) { loadSequence.current += 1; editVersion.current += 1; statusRef.current.dirty = true; setForm((old) => ({ ...old, ...patch })); setDirty(true); setNotice(""); }
  function changeItem(index, patch) { change({ items: form.items.map((item, i) => i === index ? { ...item, ...patch } : item) }); }
  // La cantidad se escribe en la unidad de carga (cm para un largo) y se guarda en la del stock.
  function changeQuantity(index, value) {
    const item = form.items[index];
    const stored = esPorLargo(item.unidad_medida) ? aStock(value, item.unidad_medida) : value;
    changeItem(index, { cantidad_prevista: stored,
      realizado: item.realizado || (Number(stored) > 0 && Number(item.cantidad_realizada) >= Number(stored)) });
  }
  function add(kind, row) {
    if (!row) return;
    const existing = form.items.findIndex((item) => item.tipo === kind && Number(item[kind === "trabajo" ? "trabajo_id" : "repuesto_id"]) === Number(row.id));
    if (existing >= 0) {
      // Un largo no se suma de a uno: se corrige en su renglón.
      if (kind === "repuesto" && esPorLargo(form.items[existing].unidad_medida)) setNotice(`«${row.nombre}» ya está en la lista: corregí el largo en su renglón.`);
      else if (kind === "repuesto") changeItem(existing, { cantidad_prevista: Number(form.items[existing].cantidad_prevista) + 1 });
      return;
    }
    const byLength = kind === "repuesto" && esPorLargo(row.unidad_medida);
    change({ items: [...form.items, { key: `new-${++newItemSequence}`, tipo: kind, trabajo_id: kind === "trabajo" ? row.id : null, repuesto_id: kind === "repuesto" ? row.id : null,
      descripcion: row.nombre, codigo: row.codigo, tipo_articulo: kind === "repuesto" ? row.tipo_articulo : null,
      requiere_lote_numero_serie: kind === "repuesto" && Boolean(row.requiere_lote_numero_serie), lote_numero_serie: "",
      unidad_medida: kind === "repuesto" ? row.unidad_medida || "unidad" : "unidad",
      // Un repuesto que se mide por largo entra sin cantidad: el técnico indica los cm.
      cantidad_prevista: byLength ? "" : 1, cantidad_realizada: 0, realizado: false, observaciones: "" }] });
  }
  // Antes de enviar o de pedir un alta se guarda lo pendiente; la primera vez crea la intervención.
  async function persist() {
    if (!formRef.current.revision && !statusRef.current.dirty) { statusRef.current.dirty = true; editVersion.current += 1; }
    return (await saveNow()) || formRef.current;
  }
  async function run(action) {
    loadSequence.current += 1; statusRef.current.busy = true; setBusy(true); setError(""); setNotice("");
    try { await action(); } catch (e) { setError(`${e.message}${e.status === 409 ? " Guardá una copia de tus cambios y recargá la ficha para comparar." : ""}`); }
    finally { statusRef.current.busy = false; setBusy(false); }
  }

  if (!form) return <div className="border rounded p-4 mt-4" role="status">{error || "Cargando intervención técnica..."}</div>;
  // La ven todos los que abren la ficha; la modifican el técnico asignado y el jefe.
  const readOnly = !form.puede_editar;
  const locked = disabled || busy || readOnly;
  const hoursInvalid = minutesFromHoursText(form.horas_mano_obra) === null;
  const missingLength = partWithoutLength(form);
  const saveStatus = saving ? "Guardando..." : dirty ? (hoursInvalid ? "Sin guardar: revisá la mano de obra"
    : missingLength ? "Sin guardar: indicá el largo en cm" : "Cambios sin guardar") : null;
  const alreadySent = !dirty && form.submitted_revision != null && form.submitted_revision === form.scope_revision;
  const indexedItems = form.items.map((item, index) => ({ item, index }));
  const workItems = indexedItems.filter(({ item }) => item.tipo === "trabajo");
  const partItems = indexedItems.filter(({ item }) => item.tipo === "repuesto");
  const pendingRequests = form.solicitudes.filter((row) => row.estado === "pendiente");
  const addedWorks = new Set(workItems.map(({ item }) => Number(item.trabajo_id)));
  const addedParts = new Set(partItems.map(({ item }) => Number(item.repuesto_id)));
  const workNeedle = normalizeText(workSearch.trim());
  const availableWorks = works.filter((row) => !addedWorks.has(Number(row.id)) && normalizeText(row.nombre).includes(workNeedle));
  // Sin búsqueda se ofrecen solo los trabajos del equipo; el resto del catálogo aparece al escribir.
  const workGroups = [
    { title: "Trabajos de este equipo", rows: availableWorks.filter((row) => row.asociado) },
    { title: "Otros trabajos del catálogo", rows: workNeedle ? availableWorks.filter((row) => !row.asociado) : [] },
  ];
  const equipmentWorks = works.filter((row) => row.asociado).length;
  const workEmptyText = workNeedle ? "Sin resultados. Si el trabajo no está en el catálogo, solicitá su alta."
    : equipmentWorks ? "Ya agregaste los trabajos de este equipo. Escribí para buscar en todo el catálogo."
      : "Este equipo todavía no tiene trabajos asociados. Escribí para buscar en todo el catálogo.";
  const partGroups = [
    { title: "Asociados a este equipo", rows: parts.filter((row) => row.asociado) },
    { title: search.trim() ? "Otros repuestos del catálogo" : "Resto del catálogo", rows: parts.filter((row) => !row.asociado) },
  ];
  return <section className="min-w-0 max-w-full border rounded-lg p-4 mt-4 space-y-4" aria-label="Intervención técnica">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="font-semibold text-lg">Diagnóstico, trabajos y repuestos</h2>
      <span className="text-sm rounded bg-slate-100 px-3 py-1" role="status">{saveStatus || TECHNICAL_STATUS_LABELS[form.estado_revision]}</span>
    </div>
    {readOnly && <p className="rounded bg-slate-50 p-3 text-sm text-slate-700">{form.orden_cerrada ? "La orden está cerrada: la intervención se muestra solo para consulta." : "Solo lectura: la intervención la modifican el técnico asignado y el jefe."}</p>}
    {!readOnly && <p className="text-xs text-slate-500">Los cambios se guardan solos mientras escribís.</p>}
    {pendingDraft && <div role="alert" className="rounded bg-amber-50 p-3 text-sm text-amber-900">
      Hay cambios de esta orden que no se llegaron a guardar, y después se guardó otra versión.
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" className="rounded border bg-white px-3 py-1" disabled={locked} onClick={() => { change(mergeDraft(formRef.current, pendingDraft.form)); setPendingDraft(null); }}>Recuperar mis cambios</button>
        <button type="button" className="rounded border bg-white px-3 py-1" onClick={() => { clearDraft(draftStorage(), ingresoId); setPendingDraft(null); }}>Descartarlos</button>
      </div>
    </div>}
    {form.notas_migracion && <div role="status" className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
      <p className="whitespace-pre-wrap">{form.notas_migracion}</p>
      {!readOnly && <button type="button" disabled={locked} className="mt-2 rounded border bg-white px-3 py-1" onClick={() => run(async () => {
        const saved = await persist();
        const value = await saveTechnicalIntervention(ingresoId, { revision: saved.revision, notas_revisadas: true });
        setForm(prepareForm(value)); setNotice("Revisión registrada.");
      })}>Ya lo revisé</button>}
    </div>}
    {/* Flotantes al pie: el técnico suele estar abajo, junto a «Enviar a presupuestar», y arriba no los veía. */}
    {(error || notice) && <div className="fixed inset-x-3 bottom-4 z-40 mx-auto max-w-xl space-y-2">
      {error && <div role="alert" className="flex items-start justify-between gap-3 rounded-lg border border-red-300 bg-red-50 p-3 text-red-800 shadow-lg">
        <span className="whitespace-pre-wrap"><strong>No se pudo completar: </strong>{error}</span>
        <button type="button" className="shrink-0 px-1 text-lg leading-none opacity-70 hover:opacity-100" aria-label="Cerrar aviso" onClick={() => setError("")}>×</button>
      </div>}
      {notice && <div role="status" className="flex items-start justify-between gap-3 rounded-lg border border-green-300 bg-green-50 p-3 text-green-800 shadow-lg">
        <span className="whitespace-pre-wrap">{notice}</span>
        <button type="button" className="shrink-0 px-1 text-lg leading-none opacity-70 hover:opacity-100" aria-label="Cerrar aviso" onClick={() => setNotice("")}>×</button>
      </div>}
    </div>}
    {pendingRequests.length > 0 && <p role="status" className="rounded bg-amber-50 p-3 text-amber-900">Hay {pendingRequests.length === 1 ? "una solicitud de alta pendiente" : `${pendingRequests.length} solicitudes de alta pendientes`}. El jefe debe resolverlas antes de enviar a presupuestar.</p>}
    <label className="block font-medium">Diagnóstico
      <textarea className="block w-full border rounded p-2 min-h-[140px] mt-1 font-normal" value={form.diagnostico} disabled={locked} onChange={(e) => change({ diagnostico: e.target.value })} placeholder="Describí la falla encontrada y el diagnóstico técnico." />
    </label>
    {form.trabajos_historicos && <details className="rounded bg-slate-50 p-3"><summary className="cursor-pointer text-sm font-medium">Trabajos registrados anteriormente</summary><p className="whitespace-pre-wrap text-sm mt-2">{form.trabajos_historicos}</p></details>}
    <div>
      <div className="grid gap-4 md:grid-cols-2">
        <CatalogCombobox id={`work-${ingresoId}`} label="Trabajo del catálogo" placeholder="Buscar trabajo" value={workSearch} onChange={setWorkSearch}
          disabled={locked} groups={workGroups} emptyText={workEmptyText} hint={workNeedle ? "" : "¿No está? Escribí para buscar en todo el catálogo."}
          onPick={(row) => { add("trabajo", row); setWorkSearch(""); }}
          renderOption={(row) => <span className="block text-sm">{row.nombre}</span>} />
        <CatalogCombobox id={`part-search-${ingresoId}`} label="Repuesto del catálogo" placeholder="Buscar por código o nombre" value={search} onChange={setSearch}
          disabled={locked} groups={partGroups} emptyText="Sin resultados. Si el repuesto no está en el catálogo, solicitá su alta."
          onPick={(row) => { add("repuesto", row); setSearch(""); }}
          renderOption={(row) => <>
            <span className="block text-xs text-gray-500">{row.codigo}</span>
            <span className="block text-sm">{row.nombre}<TipoArticulo item={row} /></span>
            {row.equipos_asociados?.length > 0 && <span className="block text-xs text-gray-400 break-words" title={row.equipos_asociados.join("\n")}>Equipos: {equipmentSummary(row.equipos_asociados)}</span>}
            {esPorLargo(row.unidad_medida) && <span className="block text-xs text-slate-500">Se mide por largo: se carga en cm.</span>}
            {addedParts.has(Number(row.id)) && <span className="block text-xs text-blue-700">{esPorLargo(row.unidad_medida) ? "Ya está en la lista: corregí el largo." : "Ya está en la lista: suma una unidad."}</span>}
          </>} />
      </div>
      <p className="mt-1 text-xs text-slate-500">Los trabajos y repuestos que guardes quedan asociados a este equipo y aparecen primero en sus próximas órdenes.</p>
    </div>
    <div className="grid min-w-0 gap-4 md:grid-cols-2">
      <section className="min-w-0 rounded border bg-white" aria-labelledby={`technical-works-${ingresoId}`}>
        <h3 id={`technical-works-${ingresoId}`} className="border-b bg-slate-50 px-3 py-2 font-semibold">Trabajos</h3>
        <ul className="divide-y text-sm">{workItems.map(({ item, index }) => <li className="flex items-start justify-between gap-3 p-3" key={item.id || `new-${index}`}>
          <div className="min-w-0 break-words">
            <p>{item.descripcion}</p>
            <label className="mt-2 flex items-center gap-2 text-slate-600"><input aria-label={`Realizado: ${item.descripcion}`} type="checkbox" disabled={locked} checked={item.realizado} onChange={(e) => changeItem(index, { realizado: e.target.checked, cantidad_realizada: 0 })} />Realizado</label>
            {!item.realizado && Number(item.cantidad_realizada) > 0 && <span className="mt-1 block text-xs text-slate-500">En curso</span>}
          </div>
          <button type="button" className="shrink-0 text-red-700 underline" aria-label={`Quitar trabajo: ${item.descripcion}`} disabled={locked} onClick={() => change({ items: form.items.filter((_, i) => i !== index) })}>Quitar</button>
        </li>)}</ul>
        {!workItems.length && <p className="p-3 text-sm text-slate-500">Agregá los trabajos del catálogo.</p>}
      </section>
      <section className="min-w-0 rounded border bg-white" aria-labelledby={`technical-parts-${ingresoId}`}>
        <h3 id={`technical-parts-${ingresoId}`} className="border-b bg-slate-50 px-3 py-2 font-semibold">Repuestos cambiados</h3>
        {partItems.length > 0 ? <table className="w-full table-fixed text-sm">
          <thead><tr className="text-left text-slate-600"><th className="px-3 py-2 font-medium">Repuesto</th><th className="w-28 px-3 py-2 text-right font-medium">Cantidad</th><th className="w-20 px-3 py-2"><span className="sr-only">Acciones</span></th></tr></thead>
          <tbody>{partItems.map(({ item, index }) => <tr className="border-t align-top" key={item.id || `new-${index}`}>
            <td className="break-words p-3"><span className="block text-xs text-slate-500">{item.codigo}</span>{item.descripcion}<TipoArticulo item={item} />
              <label className="mt-2 flex items-center gap-2 text-slate-600"><input aria-label={`Instalado: ${item.descripcion}`} type="checkbox" disabled={locked} checked={item.realizado} onChange={(e) => changeItem(index, { realizado: e.target.checked, cantidad_realizada: 0 })} />Instalado</label>
              {!item.realizado && Number(item.cantidad_realizada) > 0 && <span className="mt-1 block text-xs text-slate-500">En curso</span>}
              <label className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500"><span>Lote o N.º de serie{item.requiere_lote_numero_serie ? " *" : ""}</span>
                <input type="text" aria-label={`Lote o número de serie: ${item.descripcion}`} aria-required={item.requiere_lote_numero_serie && item.realizado}
                  className="h-7 w-56 max-w-full min-w-0 rounded border border-slate-200 px-2 font-normal text-slate-900" disabled={locked} maxLength={500}
                  value={(item.lote_numero_serie || "").replace(/[\r\n]+/g, ", ")} onChange={(e) => changeItem(index, { lote_numero_serie: e.target.value })}
                  placeholder={item.requiere_lote_numero_serie ? "Obligatorio al instalar" : "Opcional"} />
              </label>
              {!esPorLargo(item.unidad_medida) && Number(item.cantidad_prevista) > 1 && <span className="mt-1 block text-xs text-slate-500">Separá los identificadores con comas.</span>}
            </td>
            <td className="p-3">{esPorLargo(item.unidad_medida) ? <>
              <span className="flex items-center gap-1">
                <input aria-label={`Largo en cm: ${item.descripcion}`} aria-invalid={!(Number(item.cantidad_prevista) > 0)} className="w-full min-w-0 rounded border p-2 text-right" disabled={locked} type="number" {...pasoDeCarga(item.unidad_medida)}
                  value={aCarga(item.cantidad_prevista, item.unidad_medida)} onChange={(e) => changeQuantity(index, e.target.value)} placeholder="cm" />
                <span className="text-xs text-slate-600">cm</span>
              </span>
              {!(Number(item.cantidad_prevista) > 0) && <span className="mt-1 block text-xs text-amber-800">Indicá el largo.</span>}
            </> : <input aria-label={`Cantidad: ${item.descripcion}`} className="w-full rounded border p-2 text-right" disabled={locked} type="number" min="0.01" step="0.01" value={item.cantidad_prevista} onChange={(e) => changeQuantity(index, e.target.value)} />}</td>
            <td className="p-3"><button type="button" className="text-red-700 underline" aria-label={`Quitar repuesto: ${item.descripcion}`} disabled={locked} onClick={() => change({ items: form.items.filter((_, i) => i !== index) })}>Quitar</button></td>
          </tr>)}</tbody>
        </table> : <p className="p-3 text-sm text-slate-500">Agregá los repuestos que requiere la reparación.</p>}
      </section>
    </div>
    <LaborHoursInput value={form.horas_mano_obra} disabled={locked} onChange={(value) => change({ horas_mano_obra: value })} />
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={locked} checked={form.sin_falla} onChange={(e) => change({ sin_falla: e.target.checked })} />No se encontró falla</label>
    <label className="block text-sm font-medium">Observaciones generales<textarea className="block mt-1 w-full border rounded p-2 font-normal" disabled={locked} value={form.observaciones} onChange={(e) => change({ observaciones: e.target.value })} /></label>
    <div className="flex flex-wrap gap-2 items-center">
      {!readOnly && <>
        <button type="button" disabled={locked || !dirty} className="border rounded px-4 py-2 disabled:opacity-50" onClick={() => run(async () => { await persist(); setNotice("Cambios guardados."); })}>Guardar ahora</button>
        <button type="button" disabled={locked || alreadySent || pendingRequests.length > 0 || Boolean(missingLength)} title={missingLength ? `Indicá el largo en cm de «${missingLength.descripcion}».` : undefined} className="rounded bg-blue-700 text-white px-4 py-2 disabled:bg-slate-200 disabled:text-slate-500 disabled:cursor-not-allowed" onClick={() => run(async () => { const saved = await persist(); const sent = await submitTechnicalIntervention(ingresoId, saved.revision); setForm(prepareForm(sent)); await onSaved?.(); setNotice("Carga enviada para revisión del presupuesto."); })}>{busy ? "Guardando..." : alreadySent ? "Enviado a presupuestar" : "Enviar a presupuestar"}</button>
        <button type="button" disabled={locked} className="text-blue-700 underline p-2" onClick={() => setShowRequest((value) => !value)}>Solicitar alta de trabajo o repuesto</button>
      </>}
      <button type="button" disabled={busy || dirty} className="border rounded px-4 py-2 disabled:opacity-50" title={dirty ? "Esperá a que se guarden los cambios antes de actualizar la carga." : undefined} onClick={() => run(async () => { await refreshData({ allowBusy: true }); await onSaved?.(); setNotice("Carga actualizada."); })}>Actualizar carga</button>
    </div>
    {!readOnly && pendingRequests.length > 0 && <p className="-mt-2 text-sm text-amber-900">Para enviar a presupuestar, el jefe tiene que resolver {pendingRequests.length === 1 ? "la solicitud de alta pendiente" : "las solicitudes de alta pendientes"}.</p>}
    {showRequest && !readOnly && <form className="rounded bg-slate-50 border p-3 grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => { await persist(); await requestTechnicalCatalogItem({ ...request, ingreso_id: ingresoId }); setForm(prepareForm(await getTechnicalIntervention(ingresoId))); await onSaved?.(); setRequest({ tipo: "repuesto", nombre: "", cantidad: 1, unidad: "unidad", observaciones: "" }); setShowRequest(false); setNotice("Solicitud de alta enviada al jefe."); }); }}>
      <label className="text-sm">Tipo<select className="block border rounded p-2 w-full" disabled={locked} value={request.tipo} onChange={(e) => setRequest({ ...request, tipo: e.target.value, cantidad: 1, unidad: "unidad" })}><option value="repuesto">Repuesto</option><option value="trabajo">Trabajo</option></select></label>
      {request.tipo === "repuesto" && <div className="grid grid-cols-2 gap-2">
        <label className="text-sm">Se pide por<select className="block border rounded p-2 w-full" disabled={locked} value={request.unidad} onChange={(e) => setRequest({ ...request, unidad: e.target.value, cantidad: e.target.value === "cm" ? "" : 1 })}>{UNIDADES_SOLICITUD.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
        <label className="text-sm">{request.unidad === "cm" ? "Largo (cm)" : "Cantidad"}<input required className="block border rounded p-2 w-full" disabled={locked} type="number" min={request.unidad === "cm" ? "1" : "0.01"} step={request.unidad === "cm" ? "1" : "0.01"} value={request.cantidad} onChange={(e) => setRequest({ ...request, cantidad: e.target.value })} /></label>
      </div>}
      <label className="text-sm">Nombre solicitado<input required className="block border rounded p-2 w-full" disabled={locked} value={request.nombre} onChange={(e) => setRequest({ ...request, nombre: e.target.value })} /></label>
      <label className="text-sm">Descripción técnica<input className="block border rounded p-2 w-full" disabled={locked} value={request.observaciones} onChange={(e) => setRequest({ ...request, observaciones: e.target.value })} /></label>
      <button type="submit" className="rounded bg-slate-700 text-white px-4 py-2" disabled={locked}>Enviar solicitud</button>
    </form>}
    {form.solicitudes.length > 0 && <div className="text-sm space-y-2"><h3 className="font-medium">Solicitudes de catálogo</h3>{form.solicitudes.map((row) => <p key={row.id}>{row.nombre}{mostrarCantidadSolicitada(row) ? ` · ${cantidadSolicitada(row)}` : ""} · {row.estado}{row.respuesta ? ` · ${row.respuesta}` : ""}</p>)}</div>}
  </section>;
}
