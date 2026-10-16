import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useBlocker, useSearchParams } from "react-router-dom";
import { ArrowLeft, Building2, CalendarDays, Check, ChevronRight, ClipboardList, Plus, Search, X } from "lucide-react";
import {
  postCustomerPreventivoPlan, patchCustomerPreventivoPlan, getCustomerPreventivoRevisiones,
  postCustomerPreventivoRevision, getPreventivoRevision, patchPreventivoRevisionItem,
  postPreventivoRevisionItem, postPreventivoRevisionCerrar,
} from "../lib/api";
import {
  changedRevisionItems, institutionDate, institutionHasPlan, institutionPeriod, institutionPlanPayload,
  institutionRows, matchesInstitution, saveRevisionDraft,
} from "../lib/instituciones.js";
import { DesktopTableWrap, MobileDataCard, MobileDataField, MobileDataList } from "./Responsive";

const INPUT = "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-50 disabled:text-slate-500";
const SECONDARY = "inline-flex items-center justify-center gap-2 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-50 disabled:opacity-50";
const PRIMARY = "inline-flex items-center justify-center gap-2 rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50";
const STATES = { vencido: "Vencido", proximo: "Próximo", al_dia: "Al día" };
const ITEM_STATES = { pendiente: "Pendiente", ok: "OK", retirado: "Retirado", no_controlado: "No controlado" };
const today = () => {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
};
const planForm = (plan) => ({
  periodicidad_valor: plan?.periodicidad_valor ?? "", periodicidad_unidad: plan?.periodicidad_unidad || "meses",
  aviso_anticipacion_dias: plan?.aviso_anticipacion_dias ?? 30,
  ultima_revision_fecha: plan?.ultima_revision_fecha || "", proxima_revision_fecha: plan?.proxima_revision_fecha || "",
  activa: plan?.activa ?? true, observaciones: plan?.observaciones || "",
});
const closeForm = (revision) => ({ fecha_realizada: revision?.fecha_realizada || today(), resumen: revision?.resumen || "" });

function ErrorNotice({ message, onRetry }) {
  if (!message) return null;
  return <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
    <span>{message}</span>{onRetry && <button type="button" className="font-semibold underline" onClick={onRetry}>Reintentar</button>}
  </div>;
}

function StateBadge({ institution }) {
  const state = institution.preventivo_estado || institution.plan?.preventivo_estado;
  const next = institution.plan?.proxima_revision_fecha || institution.proxima_revision_fecha;
  const colors = !next ? "bg-slate-100 text-slate-700" : state === "vencido" ? "bg-red-50 text-red-700" : state === "proximo" ? "bg-amber-50 text-amber-800" : "bg-emerald-50 text-emerald-700";
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${colors}`}>{!next ? "Sin fecha programada" : STATES[state] || "Sin plan"}</span>;
}

function CustomerMeta({ customer }) {
  return <span className="text-xs text-slate-500">{[
    customer.alias_interno, customer.cod_empresa && `Código ${customer.cod_empresa}`, customer.cuit && `CUIT ${customer.cuit}`,
  ].filter(Boolean).join(" · ") || "Sin código de cliente"}</span>;
}

function CustomerCard({ customer }) {
  return <div className="rounded-lg border border-blue-100 bg-blue-50/50 p-4">
    <div className="flex items-start gap-3"><Building2 size={21} className="mt-1 shrink-0 text-blue-600" /><div className="min-w-0">
      <div className="break-words font-semibold text-slate-900">{customer.razon_social}</div><CustomerMeta customer={customer} />
    </div></div>
    <div className="mt-3 grid gap-2 text-sm text-slate-600 sm:grid-cols-2">
      <div>Teléfono: {[customer.telefono, customer.telefono_2].filter(Boolean).join(" / ") || "Sin teléfono registrado"}</div>
      <div className="break-words">Correo: {customer.email || "Sin correo registrado"}</div>
    </div>
  </div>;
}

function Modal({ title, onClose, busy, children }) {
  const ref = useRef(null);
  const headingId = useId();
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    const previous = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    (ref.current?.querySelector("input:not(:disabled), select:not(:disabled), textarea:not(:disabled)") || ref.current?.querySelector("button"))?.focus();
    return () => { document.body.style.overflow = overflow; previous?.focus?.(); };
  }, []);
  return <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-3 sm:items-center sm:p-6" onKeyDown={(event) => {
    if (event.key === "Escape" && !busy) { event.stopPropagation(); closeRef.current(); }
    if (event.key === "Tab") {
      const focusable = [...ref.current.querySelectorAll("button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href]")];
      const first = focusable[0]; const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
  }}>
    <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={headingId} className="my-auto max-h-[calc(100dvh-3rem)] w-full max-w-2xl overflow-y-auto rounded-xl bg-white shadow-xl">
      <div className="flex items-center justify-between border-b p-4 sm:px-6"><h2 id={headingId} className="text-lg font-semibold">{title}</h2>
        <button type="button" className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-50" aria-label="Cerrar formulario" onClick={onClose} disabled={busy}><X size={20} /></button>
      </div>{children}
    </div>
  </div>;
}

function PlanFields({ form, setForm, disabled, editing }) {
  const update = (key) => (event) => setForm((previous) => ({ ...previous, [key]: event.target.value }));
  return <fieldset disabled={disabled} className="space-y-4">
    <legend className="mb-3 font-semibold text-slate-800">Plan preventivo</legend>
    <div className="grid gap-4 sm:grid-cols-3">
      <label className="space-y-1 text-sm">Periodicidad *<input className={INPUT} type="number" required min="1" step="1" value={form.periodicidad_valor} onChange={update("periodicidad_valor")} placeholder="Ej.: 6" /></label>
      <label className="space-y-1 text-sm">Unidad<select aria-label="Unidad" className={INPUT} value={form.periodicidad_unidad} onChange={update("periodicidad_unidad")}><option value="dias">Días</option><option value="meses">Meses</option><option value="anios">Años</option></select></label>
      <label className="space-y-1 text-sm">Avisar antes (días)<input className={INPUT} type="number" required min="0" step="1" value={form.aviso_anticipacion_dias} onChange={update("aviso_anticipacion_dias")} /></label>
    </div>
    <div className="grid gap-4 sm:grid-cols-2">
      <label className="space-y-1 text-sm">Última revisión<input className={INPUT} type="date" value={form.ultima_revision_fecha} onChange={update("ultima_revision_fecha")} /></label>
      <label className="space-y-1 text-sm">Próxima revisión<input className={INPUT} type="date" value={form.proxima_revision_fecha} onChange={update("proxima_revision_fecha")} /></label>
    </div>
    <p className="text-xs text-slate-500">Si indica la última revisión y deja la próxima vacía, se calculará según la periodicidad.</p>
    <label className="block space-y-1 text-sm">Observaciones<textarea className={INPUT} rows={3} value={form.observaciones} onChange={update("observaciones")} /></label>
    {editing && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.activa} onChange={(event) => setForm((previous) => ({ ...previous, activa: event.target.checked }))} />Plan activo</label>}
  </fieldset>;
}

function InstitutionForm({ customers, initialCustomer, defaultCustomer, canOpenCustomers, loading, onReload, onClose, onSaved, onOpen }) {
  const editing = Boolean(initialCustomer);
  const [query, setQuery] = useState(defaultCustomer?.razon_social || "");
  const [selectedId, setSelectedId] = useState(defaultCustomer ? String(defaultCustomer.customer_id) : "");
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [form, setForm] = useState(() => planForm(initialCustomer?.plan));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [conflictCustomer, setConflictCustomer] = useState(null);
  const listId = useId();
  const selected = initialCustomer || customers.find((customer) => String(customer.customer_id) === selectedId);
  const existing = conflictCustomer || (!editing && selected && institutionHasPlan(selected) ? selected : null);
  const suggestions = useMemo(() => customers.filter((customer) => matchesInstitution(customer, query)).slice(0, 30), [customers, query]);
  useEffect(() => {
    if (suggestionsOpen) document.getElementById(`${listId}-${activeIndex}`)?.scrollIntoView({ block: "nearest" });
  }, [suggestionsOpen, activeIndex, listId]);
  const choose = (customer) => {
    setSelectedId(String(customer.customer_id)); setQuery(customer.razon_social); setSuggestionsOpen(false); setError(""); setConflictCustomer(null);
  };
  const submit = async (event) => {
    event.preventDefault();
    if (busy || !selected || existing || loading) return;
    try {
      const payload = institutionPlanPayload(form);
      setBusy(true); setError("");
      if (editing) await patchCustomerPreventivoPlan(selected.customer_id, payload);
      else await postCustomerPreventivoPlan(selected.customer_id, payload);
      await onReload();
      onSaved(selected.customer_id, payload.activa);
    } catch (err) {
      if (err.status === 409 && !editing) {
        await onReload(); setConflictCustomer(selected);
        setError("Este cliente ya tiene un plan institucional activo. Puede abrir la institución existente.");
      } else setError(err.message || "No se pudo guardar el plan institucional.");
    } finally { setBusy(false); }
  };
  return <Modal title={editing ? "Editar plan institucional" : "Agregar institución"} busy={busy} onClose={onClose}>
    <form onSubmit={submit} className="space-y-5 p-4 sm:p-6" aria-busy={busy}>
      <ErrorNotice message={error} />
      {!editing && <div className="space-y-2">
        <p className="text-sm text-slate-500">Seleccione un cliente registrado y configure su mantenimiento institucional.</p>
        <div className="relative" onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setSuggestionsOpen(false); }}>
          <label className="block space-y-1 text-sm font-medium">Cliente *
            <div className="relative"><Search size={17} className="pointer-events-none absolute left-3 top-3 text-slate-400" /><input
              className={`${INPUT} pl-9`} role="combobox" aria-autocomplete="list" aria-expanded={suggestionsOpen} aria-controls={listId}
              aria-activedescendant={suggestionsOpen && suggestions[activeIndex] ? `${listId}-${activeIndex}` : undefined}
              autoComplete="off" placeholder="Buscar por nombre, alias, código o CUIT" value={query} disabled={busy || loading}
              onFocus={() => setSuggestionsOpen(true)} onChange={(event) => { setQuery(event.target.value); setSelectedId(""); setConflictCustomer(null); setError(""); setActiveIndex(0); setSuggestionsOpen(true); }}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setSuggestionsOpen(true); setActiveIndex((index) => suggestions.length ? (index + (event.key === "ArrowDown" ? 1 : -1) + suggestions.length) % suggestions.length : 0); }
                if (event.key === "Enter" && suggestionsOpen) { event.preventDefault(); if (suggestions[activeIndex]) choose(suggestions[activeIndex]); }
                if (event.key === "Escape" && suggestionsOpen) { event.stopPropagation(); setSuggestionsOpen(false); }
              }} />
            </div>
          </label>
          {suggestionsOpen && <ul id={listId} role="listbox" aria-label="Clientes disponibles" className="absolute z-10 mt-1 max-h-64 w-full overflow-y-auto rounded-md border bg-white py-1 shadow-lg">
            {suggestions.map((customer, index) => <li key={customer.customer_id} id={`${listId}-${index}`} role="option" aria-selected={index === activeIndex}>
              <button type="button" tabIndex={-1} onMouseDown={(event) => event.preventDefault()} onClick={() => choose(customer)} onMouseEnter={() => setActiveIndex(index)} className={`w-full px-3 py-2 text-left ${index === activeIndex ? "bg-blue-50" : "hover:bg-slate-50"}`}>
                <span className="block text-sm font-medium">{customer.razon_social}</span><CustomerMeta customer={customer} />
                {institutionHasPlan(customer) && <span className="ml-2 text-xs text-blue-700">Ya tiene plan</span>}
              </button>
            </li>)}
            {!suggestions.length && <li className="px-3 py-4 text-sm text-slate-500">No se encontraron clientes.</li>}
            {suggestions.length === 30 && <li className="border-t px-3 py-2 text-xs text-slate-500">Se muestran hasta 30 coincidencias. Afine la búsqueda para ver otros clientes.</li>}
          </ul>}
        </div>
        <p className="text-xs text-slate-500">Si el cliente no existe, primero debe darlo de alta en {canOpenCustomers ? <a href="/catalogo/clientes" className="font-medium text-blue-700 underline">Clientes</a> : "Clientes"}.</p>
      </div>}
      {selected && <CustomerCard customer={selected} />}
      {existing ? <div className="rounded-lg border border-blue-200 bg-blue-50 p-4 text-sm text-blue-900">Este cliente ya tiene un plan institucional activo.</div>
        : <PlanFields form={form} setForm={setForm} disabled={busy || !selected || loading} editing={editing} />}
      <div className="flex flex-col-reverse justify-end gap-2 border-t pt-4 sm:flex-row">
        <button type="button" className={SECONDARY} onClick={onClose} disabled={busy}>Cancelar</button>
        {existing ? <button type="button" className={PRIMARY} onClick={() => onOpen(existing.customer_id)}>Ver institución<ChevronRight size={16} /></button>
          : <button type="submit" className={PRIMARY} disabled={busy || !selected || loading}>{busy ? "Guardando…" : editing ? "Guardar plan" : "Agregar institución y crear plan"}</button>}
      </div>
    </form>
  </Modal>;
}

function RevisionItem({ item, editable, dirty, onChange }) {
  const update = (key, value) => onChange({ ...item, [key]: value });
  return <article className={`rounded-lg border p-4 ${dirty ? "border-amber-300 bg-amber-50/20" : "border-slate-200 bg-white"}`}>
    <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
      <div><h4 className="font-semibold text-slate-900">{item.equipo_snapshot || "Elemento sin descripción"}</h4>
        <div className="mt-1 text-xs text-slate-500">{[item.serie_snapshot && `N/S: ${item.serie_snapshot}`, item.interno_snapshot && `Interno: ${item.interno_snapshot}`].filter(Boolean).join(" · ") || "Elemento libre"}</div></div>
      {dirty && <span className="text-xs font-medium text-amber-800">Sin guardar</span>}
    </div>
    <div className="grid gap-4 md:grid-cols-3">
      <label className="space-y-1 text-sm">Estado<select aria-label="Estado del elemento" className={INPUT} value={item.estado_item} disabled={!editable} onChange={(event) => onChange({ ...item, estado_item: event.target.value, arrastrar_proxima: event.target.value === "retirado" ? false : item.arrastrar_proxima })}>{Object.entries(ITEM_STATES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label className="space-y-1 text-sm">Ubicación<input className={INPUT} value={item.ubicacion_detalle || ""} disabled={!editable} onChange={(event) => update("ubicacion_detalle", event.target.value)} /></label>
      {item.estado_item === "no_controlado" && <label className="space-y-1 text-sm">Motivo de no control *<input className={INPUT} required aria-invalid={!String(item.motivo_no_control || "").trim()} value={item.motivo_no_control || ""} disabled={!editable} onChange={(event) => update("motivo_no_control", event.target.value)} /></label>}
      <label className="space-y-1 text-sm md:col-span-3">Observaciones<textarea className={INPUT} rows={2} value={item.notas || ""} disabled={!editable} onChange={(event) => update("notas", event.target.value)} /></label>
    </div>
    <div className="mt-3 flex flex-wrap gap-x-6 gap-y-3 text-sm">
      <label className="flex items-center gap-2"><input type="checkbox" checked={Boolean(item.accesorios_cambiados)} disabled={!editable} onChange={(event) => update("accesorios_cambiados", event.target.checked)} />Se cambiaron accesorios</label>
      <label className="flex items-center gap-2"><input type="checkbox" checked={Boolean(item.arrastrar_proxima)} disabled={!editable} onChange={(event) => update("arrastrar_proxima", event.target.checked)} />Incluir en la próxima revisión</label>
    </div>
    {(item.accesorios_cambiados || item.accesorios_detalle) && <label className="mt-3 block space-y-1 text-sm">Detalle de accesorios<input className={INPUT} value={item.accesorios_detalle || ""} disabled={!editable} onChange={(event) => update("accesorios_detalle", event.target.value)} /></label>}
  </article>;
}

function RevisionEditor({ revisionId, customerId, canManage, onClose, onRefresh, onStateChange }) {
  const [data, setData] = useState(null);
  const [originalItems, setOriginalItems] = useState([]);
  const [form, setForm] = useState(() => closeForm());
  const [originalForm, setOriginalForm] = useState(() => closeForm());
  const [newName, setNewName] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const requestRef = useRef(0);
  const mutationRef = useRef(false);
  const headingRef = useRef(null);
  const editable = canManage && data?.revision?.estado === "borrador";
  const changed = useMemo(() => changedRevisionItems(data?.items || [], originalItems), [data?.items, originalItems]);
  const dirty = editable && (changed.length > 0 || JSON.stringify(form) !== JSON.stringify(originalForm) || Boolean(newName.trim()));
  const load = useCallback(async () => {
    const requestId = ++requestRef.current;
    setLoading(true); setError("");
    try {
      const result = await getPreventivoRevision(revisionId);
      if (requestRef.current !== requestId) return;
      if (String(result.revision?.customer_id) !== String(customerId)) throw new Error("La revisión no corresponde a esta institución.");
      setData(result); setOriginalItems(result.items || []);
      const nextForm = closeForm(result.revision); setForm(nextForm); setOriginalForm(nextForm);
    } catch (err) { if (requestRef.current === requestId) setError(err.message || "No se pudo cargar la revisión."); }
    finally { if (requestRef.current === requestId) setLoading(false); }
  }, [revisionId, customerId]);
  useEffect(() => { load(); headingRef.current?.focus(); return () => { requestRef.current++; }; }, [load]);
  useEffect(() => { onStateChange({ dirty: Boolean(dirty), busy }); }, [dirty, busy, onStateChange]);
  useEffect(() => () => onStateChange({ dirty: false, busy: false }), [onStateChange]);
  const saved = (item) => {
    setOriginalItems((previous) => previous.map((row) => row.id === item.id ? item : row));
    setData((previous) => ({ ...previous, items: previous.items.map((row) => row.id === item.id ? item : row) }));
  };
  const save = async () => {
    await saveRevisionDraft({ items: data.items, originalItems, saveItem: (id, payload) => patchPreventivoRevisionItem(revisionId, id, payload), onSaved: saved });
  };
  const mutate = async (operation) => {
    if (!editable || mutationRef.current) return;
    mutationRef.current = true; setBusy(true); setError(""); setMessage("");
    try { await operation(); }
    catch (err) { setError(err.message || "No se pudo guardar la revisión. Sus cambios siguen en pantalla."); }
    finally { mutationRef.current = false; setBusy(false); }
  };
  const addItem = async () => {
    const result = await postPreventivoRevisionItem(revisionId, { equipo_snapshot: newName.trim(), estado_item: "pendiente", arrastrar_proxima: true });
    setData((previous) => ({ ...previous, items: [...previous.items, result.item] }));
    setOriginalItems((previous) => [...previous, result.item]); setNewName("");
    await onRefresh();
  };
  return <section className="space-y-4 rounded-xl border border-slate-200 bg-slate-50 p-3 sm:p-5" aria-busy={loading || busy}>
    <div className="flex flex-wrap items-center justify-between gap-3"><div>
      <h3 ref={headingRef} tabIndex={-1} className="text-lg font-semibold outline-none">Revisión #{revisionId}</h3>
      <p className="text-sm text-slate-500">{loading ? "Cargando revisión…" : data?.revision?.estado === "cerrada" ? "Revisión cerrada · Solo lectura" : canManage ? "Borrador de revisión institucional" : "Consulta de revisión · Solo lectura"}</p>
    </div><button className={SECONDARY} disabled={busy} onClick={() => { if (!dirty || window.confirm("Hay cambios sin guardar. ¿Desea salir del editor y descartarlos?")) onClose(); }}>Cerrar editor<X size={15} /></button></div>
    <ErrorNotice message={error} onRetry={!data && !loading ? load : undefined} />
    {message && <div role="status" className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-800">{message}</div>}
    {!loading && data && <>
      <div className="flex flex-wrap gap-2" aria-label="Progreso de la revisión">{Object.entries(ITEM_STATES).map(([value, label]) => <span key={value} className="rounded-full border bg-white px-3 py-1 text-xs text-slate-600">{label}: <b>{data.items.filter((item) => item.estado_item === value).length}</b></span>)}</div>
      <div className="flex flex-wrap gap-4 text-sm text-slate-500"><span>Programada: {institutionDate(data.revision.fecha_programada)}</span><span>Realizada: {institutionDate(data.revision.fecha_realizada)}</span></div>
      {data.items.length ? <div className="space-y-3">{data.items.map((item) => <RevisionItem key={item.id} item={item} editable={editable && !busy} dirty={changed.some((row) => row.id === item.id)} onChange={(next) => { setMessage(""); setData((previous) => ({ ...previous, items: previous.items.map((row) => row.id === next.id ? next : row) })); }} />)}</div>
        : <div className="rounded-lg border border-dashed bg-white p-6 text-center text-sm text-slate-500">Esta revisión todavía no tiene elementos.</div>}
      {editable ? <>
        <form className="flex flex-col gap-2 sm:flex-row sm:items-end" onSubmit={(event) => { event.preventDefault(); if (newName.trim()) mutate(addItem); }}>
          <label className="flex-1 space-y-1 text-sm">Agregar elemento libre<input className={INPUT} value={newName} disabled={busy} onChange={(event) => setNewName(event.target.value)} placeholder="Nombre del equipo o elemento" /></label>
          <button type="submit" className={SECONDARY} disabled={busy || !newName.trim()}><Plus size={16} />Agregar elemento</button>
        </form>
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-white p-3"><p className="text-sm text-slate-600">{changed.length ? `${changed.length} elemento(s) con cambios sin guardar` : "Todos los elementos están guardados"}</p>
          <button className={PRIMARY} disabled={busy || (!changed.length && !newName.trim())} onClick={() => mutate(async () => { await save(); if (newName.trim()) await addItem(); setMessage("Cambios de los elementos guardados."); })}><Check size={16} />{busy ? "Guardando…" : "Guardar cambios"}</button></div>
        <div className="space-y-4 rounded-lg border bg-white p-4"><h4 className="font-semibold">Cerrar revisión</h4>
          <div className="grid gap-4 sm:grid-cols-2"><label className="space-y-1 text-sm">Fecha realizada<input type="date" className={INPUT} value={form.fecha_realizada} disabled={busy} onChange={(event) => setForm((previous) => ({ ...previous, fecha_realizada: event.target.value }))} /></label>
            <label className="space-y-1 text-sm">Resumen<input className={INPUT} value={form.resumen} disabled={busy} onChange={(event) => setForm((previous) => ({ ...previous, resumen: event.target.value }))} /></label></div>
          <p className="text-xs text-slate-500">La fecha y el resumen se guardan al cerrar. El cierre también guarda los cambios de los elementos y actualiza la próxima revisión del plan.</p>
          <div className="flex justify-end"><button className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50" disabled={busy || !form.fecha_realizada} onClick={() => mutate(async () => {
            await save();
            if (newName.trim()) await addItem();
            const result = await postPreventivoRevisionCerrar(revisionId, form);
            setData(result); setOriginalItems(result.items || []); const next = closeForm(result.revision); setForm(next); setOriginalForm(next);
            setMessage("Revisión cerrada. Se actualizó el próximo vencimiento."); await onRefresh();
          })}>{busy ? "Guardando…" : "Guardar y cerrar revisión"}</button></div>
        </div>
      </> : data.revision.resumen && <div className="rounded-lg border bg-white p-4"><h4 className="text-sm font-semibold">Resumen</h4><p className="mt-1 whitespace-pre-wrap text-sm text-slate-600">{data.revision.resumen}</p></div>}
    </>}
  </section>;
}

export default function InstitucionesPanel({ active, items, loaded, loading, error, onReload, canManage, canOpenCustomers }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedId = searchParams.get("institucion_id") || "";
  const selected = items.find((customer) => String(customer.customer_id) === selectedId);
  const [query, setQuery] = useState("");
  const [state, setState] = useState("");
  const [draftsOnly, setDraftsOnly] = useState(false);
  const [formMode, setFormMode] = useState(null);
  const [history, setHistory] = useState([]);
  const [historyPlan, setHistoryPlan] = useState(null);
  const [historyCustomerId, setHistoryCustomerId] = useState("");
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");
  const [revisionContext, setRevisionContext] = useState(null);
  const revisionId = revisionContext?.customerId === selectedId ? revisionContext.id : null;
  const setRevisionId = (id) => setRevisionContext(id ? { id, customerId: selectedId } : null);
  const [starting, setStarting] = useState(false);
  const [notice, setNotice] = useState("");
  const [editorStatus, setEditorStatus] = useState({ dirty: false, busy: false });
  const requestRef = useRef(0);
  const selectionRef = useRef(0);
  const startingRef = useRef(false);
  const all = useMemo(() => institutionRows(items), [items]);
  const rows = useMemo(() => institutionRows(items, { query, state, draftsOnly }), [items, query, state, draftsOnly]);
  const visibleHistory = historyCustomerId === selectedId ? history : [];
  const plan = historyCustomerId === selectedId ? historyPlan : selected?.plan;
  const draftId = historyCustomerId === selectedId ? visibleHistory.find((revision) => revision.estado === "borrador")?.id : selected?.borrador_revision_id;
  const busy = editorStatus.busy || starting;
  const canLeave = () => !busy && (!editorStatus.dirty || window.confirm("Hay cambios sin guardar. ¿Desea salir y descartarlos?"));
  const blocker = useBlocker(({ currentLocation, nextLocation }) => active && (busy || editorStatus.dirty) && (currentLocation.pathname !== nextLocation.pathname
    || new URLSearchParams(currentLocation.search).get("institucion_id") !== new URLSearchParams(nextLocation.search).get("institucion_id")
    || new URLSearchParams(currentLocation.search).get("tab") !== new URLSearchParams(nextLocation.search).get("tab")));
  useEffect(() => {
    if (blocker.state !== "blocked") return;
    if (!busy && window.confirm("Hay cambios sin guardar. ¿Desea salir y descartarlos?")) blocker.proceed();
    else blocker.reset();
  }, [blocker, busy]);
  useEffect(() => {
    if (!active || !editorStatus.dirty) return;
    const handler = (event) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [active, editorStatus.dirty]);
  const select = (id) => {
    setNotice("");
    setSearchParams((previous) => { const next = new URLSearchParams(previous); if (id) next.set("institucion_id", String(id)); else next.delete("institucion_id"); return next; });
  };
  const loadHistory = useCallback(async () => {
    if (!selectedId || !active) return;
    const requestId = ++requestRef.current;
    setHistoryLoading(true); setHistoryError("");
    try {
      const result = await getCustomerPreventivoRevisiones(selectedId);
      if (requestId !== requestRef.current) return;
      setHistory(result.items || []); setHistoryPlan(result.plan || null); setHistoryCustomerId(selectedId);
    } catch (err) { if (requestId === requestRef.current) setHistoryError(err.message || "No se pudo cargar el historial."); }
    finally { if (requestId === requestRef.current) setHistoryLoading(false); }
  }, [selectedId, active]);
  useEffect(() => {
    selectionRef.current++;
    setRevisionContext(null); setHistory([]); setHistoryPlan(null); setHistoryCustomerId(""); setHistoryError(""); setEditorStatus({ dirty: false, busy: false }); setStarting(false);
    loadHistory();
    return () => { requestRef.current++; selectionRef.current++; };
  }, [loadHistory]);
  const refresh = async () => { await Promise.all([onReload(), loadHistory()]); };
  const startRevision = async () => {
    if (!canManage || !selectedId || startingRef.current || busy) return;
    if (draftId && revisionId === draftId) return;
    if (!canLeave()) return;
    if (draftId) { setRevisionId(draftId); return; }
    const customerId = selectedId; const selectionId = selectionRef.current;
    startingRef.current = true; setStarting(true); setHistoryError("");
    try {
      const result = await postCustomerPreventivoRevision(customerId, {});
      if (selectionId !== selectionRef.current) return;
      await refresh();
      if (selectionId === selectionRef.current) setRevisionId(result.revision.id);
    } catch (err) { if (selectionId === selectionRef.current) setHistoryError(err.message || "No se pudo iniciar la revisión."); }
    finally { startingRef.current = false; setStarting(false); }
  };
  if (!active) return null;
  return <div className="space-y-5" data-no-route-state="true">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><h1 className="text-xl font-semibold text-slate-900">Instituciones</h1><p className="mt-1 text-sm text-slate-500">Planes preventivos, vencimientos y revisiones de sus clientes.</p></div>
      {canManage && <button className={PRIMARY} onClick={() => setFormMode("add")} disabled={loading || !loaded || busy}><Plus size={17} />Agregar institución</button>}</div>
    <ErrorNotice message={error} onRetry={onReload} />
    {notice && <div role="status" className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-800">{notice}</div>}
    {!selectedId ? <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{[
        ["Instituciones", all.length, Building2, "text-blue-600"], ["Vencidas", all.filter((customer) => customer.preventivo_estado === "vencido").length, CalendarDays, "text-red-600"],
        ["Próximas", all.filter((customer) => customer.preventivo_estado === "proximo").length, CalendarDays, "text-amber-600"], ["Revisiones pendientes", all.filter((customer) => customer.borrador_revision_id).length, ClipboardList, "text-violet-600"],
      ].map(([label, count, Icon, color]) => <div key={label} className="rounded-lg border border-slate-200 bg-white p-4"><div className="flex items-center gap-2 text-xs text-slate-500"><Icon size={16} className={color} />{label}</div><div className="mt-2 text-2xl font-semibold text-slate-900">{loading && !loaded ? "—" : count}</div></div>)}</div>
      <div className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 lg:flex-row lg:items-end">
        <label className="flex-1 space-y-1 text-xs font-medium text-slate-600">Buscar institución<div className="relative"><Search size={17} className="absolute left-3 top-2.5 text-slate-400" /><input className={`${INPUT} pl-9`} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Nombre, alias, código o CUIT" /></div></label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Estado<select className={INPUT} value={state} onChange={(event) => setState(event.target.value)}><option value="">Todos los estados</option>{Object.entries(STATES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="flex items-center gap-2 py-2 text-sm text-slate-600"><input type="checkbox" checked={draftsOnly} onChange={(event) => setDraftsOnly(event.target.checked)} />Con revisión pendiente</label>
        {(query || state || draftsOnly) && <button className={SECONDARY} onClick={() => { setQuery(""); setState(""); setDraftsOnly(false); }}>Limpiar filtros</button>}
        <button className={SECONDARY} disabled={loading} onClick={onReload}>{loading ? "Actualizando…" : "Actualizar"}</button>
      </div>
      {loading && !loaded ? <div role="status" className="p-8 text-center text-sm text-slate-500">Cargando instituciones…</div>
        : !loaded && error ? null : rows.length ? <><p className="text-xs text-slate-500">{rows.length} de {all.length} instituciones · Ordenadas por vencimiento</p>
          <DesktopTableWrap><table className="min-w-full text-left text-sm"><thead className="bg-slate-50 text-xs text-slate-500"><tr>{["Institución", "Estado", "Próxima revisión", "Periodicidad", "Equipos", ""].map((label) => <th key={label} className="px-4 py-3 font-medium">{label}</th>)}</tr></thead><tbody className="divide-y divide-slate-100">{rows.map((customer) => <tr key={customer.customer_id} className="hover:bg-slate-50">
            <td className="px-4 py-4"><button className="text-left font-semibold text-blue-700 hover:underline" onClick={() => select(customer.customer_id)}>{customer.razon_social}</button><div><CustomerMeta customer={customer} /></div>{customer.borrador_revision_id && <span className="mt-1 inline-block text-xs font-medium text-violet-700">Revisión en borrador</span>}</td>
            <td className="px-4 py-4"><StateBadge institution={customer} /></td><td className="px-4 py-4">{institutionDate(customer.plan?.proxima_revision_fecha)}</td><td className="px-4 py-4">{institutionPeriod(customer.plan)}</td><td className="px-4 py-4">{customer.total_equipos || 0}</td><td className="px-4 py-4"><button className={SECONDARY} onClick={() => select(customer.customer_id)} aria-label={`Ver institución ${customer.razon_social}`}>Ver<ChevronRight size={15} /></button></td>
          </tr>)}</tbody></table></DesktopTableWrap>
          <MobileDataList>{rows.map((customer) => <MobileDataCard key={customer.customer_id}><button className="w-full text-left" onClick={() => select(customer.customer_id)}><div className="flex justify-between gap-2"><span className="font-semibold text-blue-700">{customer.razon_social}</span><ChevronRight size={18} className="shrink-0 text-slate-400" /></div><CustomerMeta customer={customer} /><div className="my-3"><StateBadge institution={customer} /></div><div className="grid grid-cols-2 gap-3"><MobileDataField label="Próxima revisión" value={institutionDate(customer.plan?.proxima_revision_fecha)} /><MobileDataField label="Periodicidad" value={institutionPeriod(customer.plan)} /><MobileDataField label="Equipos" value={customer.total_equipos || 0} />{customer.borrador_revision_id && <MobileDataField label="Revisión" value="Borrador pendiente" />}</div></button></MobileDataCard>)}</MobileDataList>
        </> : <div className="rounded-xl border border-dashed p-10 text-center"><Building2 size={32} className="mx-auto mb-3 text-slate-400" /><h3 className="font-semibold text-slate-800">{all.length ? "No hay instituciones para estos filtros" : "Todavía no hay instituciones con plan activo"}</h3><p className="mt-2 text-sm text-slate-500">{all.length ? "Pruebe con otro nombre o quite los filtros." : "Seleccione un cliente existente y configure su primer plan preventivo."}</p></div>}
    </> : <>
      <button className="inline-flex items-center gap-2 text-sm font-medium text-blue-700 hover:underline" disabled={busy} onClick={() => select("")}><ArrowLeft size={17} />Volver a instituciones</button>
      {loading && !loaded ? <div role="status" className="py-8 text-sm text-slate-500">Cargando institución…</div> : !selected ? <ErrorNotice message={error ? "No se pudo verificar la institución. Reintente la carga." : "No se encontró la institución seleccionada."} onRetry={onReload} /> : <>
        <CustomerCard customer={selected} />
        <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5"><div className="mb-4 flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold text-slate-900">Plan preventivo institucional</h3><div className="flex flex-wrap gap-2">
          {canManage && plan && <button className={SECONDARY} disabled={busy || historyLoading} onClick={() => setFormMode("edit")}>Editar plan</button>}
          {canManage && plan && <button className={PRIMARY} disabled={busy || historyLoading} onClick={startRevision}><ClipboardList size={16} />{starting ? "Abriendo…" : draftId ? "Continuar revisión" : "Nueva revisión"}</button>}
        </div></div>
          {plan ? <><div className="grid grid-cols-2 gap-4 lg:grid-cols-5"><MobileDataField label="Periodicidad" value={institutionPeriod(plan)} /><MobileDataField label="Última revisión" value={institutionDate(plan.ultima_revision_fecha)} /><MobileDataField label="Próxima revisión" value={plan.proxima_revision_fecha ? institutionDate(plan.proxima_revision_fecha) : "Sin fecha programada"} /><MobileDataField label="Aviso anticipado" value={`${plan.aviso_anticipacion_dias} días`} /><MobileDataField label="Estado"><StateBadge institution={{ ...selected, plan, preventivo_estado: plan.preventivo_estado }} /></MobileDataField></div>
            {plan.observaciones && <p className="mt-4 whitespace-pre-wrap border-t pt-3 text-sm text-slate-600">{plan.observaciones}</p>}
            {draftId && <p className="mt-4 rounded-md bg-violet-50 p-3 text-sm text-violet-800">Hay una revisión en borrador pendiente de cierre.</p>}</>
            : <div className="text-sm text-slate-500">Sin plan institucional activo. {canManage && <button className="font-medium text-blue-700 underline" onClick={() => { setFormMode("add"); }}>Agregar un plan</button>}</div>}
        </section>
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 sm:p-5"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold text-slate-900">Historial de revisiones <span className="ml-1 text-sm font-normal text-slate-500">({visibleHistory.length})</span></h3><button className={SECONDARY} disabled={historyLoading || busy} onClick={loadHistory}>Actualizar historial</button></div>
          <ErrorNotice message={historyError} onRetry={loadHistory} />
          {historyLoading ? <p role="status" className="py-4 text-sm text-slate-500">Cargando revisiones…</p> : !visibleHistory.length ? <p className="py-4 text-sm text-slate-500">Todavía no hay revisiones registradas.</p> : <div className="divide-y">{visibleHistory.map((revision) => <div key={revision.id} className="flex flex-wrap items-center justify-between gap-3 py-3"><div className="flex items-center gap-3"><span className={`rounded-full px-2.5 py-1 text-xs font-medium ${revision.estado === "borrador" ? "bg-violet-50 text-violet-800" : "bg-emerald-50 text-emerald-800"}`}>{revision.estado === "borrador" ? "Borrador" : "Cerrada"}</span><div><div className="text-sm font-medium">Revisión #{revision.id}</div><div className="text-xs text-slate-500">Programada: {institutionDate(revision.fecha_programada)} · Realizada: {institutionDate(revision.fecha_realizada)} · {revision.total_items || 0} elementos</div></div></div><button className={SECONDARY} disabled={busy} onClick={() => { if (revisionId !== revision.id && canLeave()) setRevisionId(revision.id); }}>{revision.estado === "borrador" && canManage ? "Continuar" : "Ver revisión"}<ChevronRight size={15} /></button></div>)}</div>}
        </section>
        {revisionId && <RevisionEditor key={`${selectedId}:${revisionId}`} revisionId={revisionId} customerId={selectedId} canManage={canManage} onClose={() => setRevisionId(null)} onRefresh={refresh} onStateChange={setEditorStatus} />}
      </>}
    </>}
    {formMode && <InstitutionForm customers={items} initialCustomer={formMode === "edit" ? { ...selected, plan } : null} defaultCustomer={!plan ? selected : null} canOpenCustomers={canOpenCustomers} loading={loading} onReload={onReload} onClose={() => setFormMode(null)} onOpen={(id) => { setFormMode(null); select(id); }} onSaved={(id, isActive) => { setFormMode(null); select(isActive ? id : ""); setNotice(isActive ? "Plan institucional guardado." : "Plan institucional desactivado."); if (String(id) === selectedId) loadHistory(); }} />}
  </div>;
}
