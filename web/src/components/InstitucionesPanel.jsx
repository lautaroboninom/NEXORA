import { memo, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useBlocker, useSearchParams } from "react-router-dom";
import { ArrowLeft, Building2, CalendarDays, Check, CheckCheck, ChevronDown, ChevronRight, ClipboardCheck, ClipboardList, Lightbulb, Pencil, Plus, RefreshCw, Search, X } from "lucide-react";
import {
  postCustomerPreventivoPlan, patchCustomerPreventivoPlan, getCustomerPreventivoRevisiones,
  postCustomerPreventivoRevision, getPreventivoRevision, patchPreventivoRevision, patchPreventivoRevisionItem,
  postPreventivoRevisionItem, postPreventivoRevisionCerrar, getDevices,
  getPreventivoSeguimientos, patchPreventivoSeguimiento,
} from "../lib/api";
import {
  addInstitutionPeriod, changedRevisionItems, institutionDate, institutionDueText, institutionHasPlan, institutionPeriod,
  institutionPlanPayload, institutionRows, matchesInstitution, matchesRevisionItem, nextRevisionPreview, normalizeInstitutionSearch, revisionHeaderPayload,
  revisionProgress, saveRevisionDraft,
} from "../lib/instituciones.js";
import HelpTip from "./HelpTip.jsx";
import { DesktopTableWrap, MobileDataCard, MobileDataField, MobileDataList } from "./Responsive";

// Sin ancho: `w-full` le gana a `w-24` en el CSS de Tailwind, así que los campos angostos parten de acá.
const FIELD = "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-50 disabled:text-slate-500";
const INPUT = `w-full ${FIELD}`;
const SECONDARY = "inline-flex items-center justify-center gap-2 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-50 disabled:opacity-50";
const PRIMARY = "inline-flex items-center justify-center gap-2 rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50";
const SUCCESS = "inline-flex items-center justify-center gap-2 rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50";
const STATES = { vencido: "Vencido", proximo: "Próximo", sin_fecha: "Sin fecha", al_dia: "Al día" };
const ITEM_STATES = [
  { value: "pendiente", label: "Sin revisar", selected: "border-slate-500 bg-slate-100 text-slate-900", help: "Todavía no se controló." },
  { value: "ok", label: "OK", selected: "border-emerald-600 bg-emerald-50 text-emerald-800", help: "Se controló y funciona bien." },
  { value: "no_controlado", label: "No se pudo revisar", selected: "border-amber-500 bg-amber-50 text-amber-900", help: "El equipo está, pero no se pudo controlar (por ejemplo, porque estaba en uso). Hay que anotar el motivo." },
  { value: "retirado", label: "Retirado", selected: "border-slate-500 bg-slate-200 text-slate-800", help: "Ya no está en la institución. Deja de incluirse en las próximas revisiones, salvo que vuelva a tildar «Incluir en la próxima revisión»." },
];
const ITEM_LABELS = Object.fromEntries(ITEM_STATES.map((state) => [state.value, state.label]));
const RESULT_BUTTONS = [
  { value: "ok", short: "OK", on: "border-emerald-600 bg-emerald-600 text-white" },
  { value: "no_controlado", short: "No se pudo", on: "border-amber-500 bg-amber-100 text-amber-900" },
  { value: "retirado", short: "Retirado", on: "border-slate-600 bg-slate-600 text-white" },
];
// Desde 1280 px, una fila por equipo; desde 640 px, dos renglones (equipo y resultado; campos y tildes).
const ROW_COLUMNS = "grid-cols-2 gap-x-2.5 gap-y-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] xl:grid-cols-[minmax(12rem,2.2fr)_12.5rem_minmax(7rem,1fr)_minmax(9rem,1.4fr)_6rem_5rem] xl:items-center";
const CELL = "h-8 w-full rounded-md border border-slate-300 bg-white px-2 text-sm placeholder:text-slate-400 disabled:bg-slate-50 disabled:text-slate-500";
const GUIDE_KEY = "nexora:instituciones:guia";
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
const headerForm = (revision) => ({ fecha_realizada: revision?.fecha_realizada || "", resumen: revision?.resumen || "" });
const plural = (count, singular, pluralForm) => `${count} ${count === 1 ? singular : pluralForm}`;

function ErrorNotice({ message, onRetry }) {
  if (!message) return null;
  return <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
    <span>{message}</span>{onRetry && <button type="button" className="font-semibold underline" onClick={onRetry}>Reintentar</button>}
  </div>;
}

function Field({ label, help, required = false, className = "", children }) {
  const id = useId();
  return <div className={className}>
    <div className="mb-1 flex items-center gap-1 text-sm text-slate-700">
      <label htmlFor={id}>{label}{required && " *"}</label>{help && <HelpTip label={`Ayuda: ${label}`}>{help}</HelpTip>}
    </div>
    {children(id)}
  </div>;
}

function Info({ label, help, children }) {
  return <div>
    <dt className="flex items-center gap-1 text-[11px] font-semibold uppercase text-slate-500">{label}{help && <HelpTip label={`Ayuda: ${label}`}>{help}</HelpTip>}</dt>
    <dd className="mt-0.5 break-words text-sm text-slate-900">{children}</dd>
  </div>;
}

function StateBadge({ institution }) {
  const state = institution.preventivo_estado || institution.plan?.preventivo_estado;
  const next = institution.plan?.proxima_revision_fecha || institution.proxima_revision_fecha;
  const colors = !next ? "bg-slate-100 text-slate-700" : state === "vencido" ? "bg-red-50 text-red-700" : state === "proximo" ? "bg-amber-50 text-amber-800" : "bg-emerald-50 text-emerald-700";
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${colors}`}>{!next ? "Sin fecha programada" : STATES[state] || "Sin plan"}</span>;
}

function RevisionBadge({ estado }) {
  return estado === "borrador"
    ? <span className="inline-flex shrink-0 rounded-full bg-violet-50 px-2.5 py-1 text-xs font-medium text-violet-800">En curso</span>
    : <span className="inline-flex shrink-0 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-800">Finalizada</span>;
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
  // `!mt-0`: el modal vive dentro de contenedores `space-y-*`, cuyo margen corría el fondo 20 px para abajo.
  return <div className="fixed inset-0 z-50 !mt-0 flex items-start justify-center overflow-y-auto bg-black/40 p-3 sm:items-center sm:p-6" onKeyDown={(event) => {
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
        <button type="button" className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-50" aria-label="Cerrar" onClick={onClose} disabled={busy}><X size={20} /></button>
      </div>{children}
    </div>
  </div>;
}

function UsageGuide() {
  const [open, setOpen] = useState(() => { try { return localStorage.getItem(GUIDE_KEY) !== "cerrada"; } catch { return true; } });
  const toggle = () => {
    const next = !open;
    setOpen(next);
    try { localStorage.setItem(GUIDE_KEY, next ? "abierta" : "cerrada"); } catch { /* sin almacenamiento: queda abierta la próxima vez */ }
  };
  const steps = [
    ["Agregar la institución", "Elija el cliente y diga cada cuánto se le hace el mantenimiento (por ejemplo, cada 6 meses). El sistema calcula la fecha de la próxima revisión."],
    ["Cargar la revisión", "En la institución, toque «Registrar revisión»: se arma la planilla de la próxima revisión con todos sus equipos. Marque el resultado de cada uno; se puede cargar de a poco y guardar el avance."],
    ["Finalizar", "Cuando se haga la visita, ponga su fecha y toque «Finalizar revisión»: la próxima revisión se recalcula sola. Si después encuentra un error, la puede corregir desde el historial."],
  ];
  return <section className="rounded-xl border border-blue-100 bg-blue-50/60">
    <button type="button" aria-expanded={open} onClick={toggle} className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left text-sm font-semibold text-blue-900">
      <span className="flex items-center gap-2"><Lightbulb size={17} className="shrink-0" />¿Cómo se usa?</span>
      <ChevronDown size={18} className={`shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
    </button>
    {open && <ol className="grid gap-3 px-4 pb-4 md:grid-cols-3">{steps.map(([title, text], index) => <li key={title} className="flex gap-3 rounded-lg bg-white p-3 text-sm text-slate-600 shadow-sm">
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-blue-600 text-sm font-semibold text-white">{index + 1}</span>
      <div><div className="font-semibold text-slate-900">{title}</div><p className="mt-1">{text}</p></div>
    </li>)}</ol>}
  </section>;
}

function PlanFields({ form, setForm, disabled, editing }) {
  const update = (key) => (event) => setForm((previous) => ({ ...previous, [key]: event.target.value }));
  const computed = addInstitutionPeriod(form.ultima_revision_fecha, Number(form.periodicidad_valor), form.periodicidad_unidad);
  const manualNext = form.proxima_revision_fecha && computed && computed !== form.proxima_revision_fecha;
  return <div className="space-y-5">
    <div>
      <div className="mb-1 flex items-center gap-1 text-sm text-slate-700">¿Cada cuánto se le hace el mantenimiento? *<HelpTip label="Ayuda: frecuencia">Cada cuánto se visita la institución. Al finalizar una revisión, la próxima se calcula sumando este tiempo a la fecha de la visita.</HelpTip></div>
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700">Cada
        <input aria-label="Cantidad" className={`${FIELD} w-24`} type="number" required min="1" step="1" value={form.periodicidad_valor} onChange={update("periodicidad_valor")} placeholder="6" disabled={disabled} />
        <select aria-label="Unidad" className={`${FIELD} w-32`} value={form.periodicidad_unidad} onChange={update("periodicidad_unidad")} disabled={disabled}><option value="dias">días</option><option value="meses">meses</option><option value="anios">años</option></select>
      </div>
    </div>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Última revisión hecha" help="Si ya se le hizo un mantenimiento antes de cargarla en el sistema, ponga esa fecha y la próxima se calcula desde ahí. Si no, déjela vacía.">
        {(id) => <input id={id} className={INPUT} type="date" value={form.ultima_revision_fecha} onChange={update("ultima_revision_fecha")} disabled={disabled} />}
      </Field>
      <Field label="Próxima revisión" help="Déjela vacía para que se calcule sola desde la última revisión. Complétela sólo si quiere fijar otra fecha.">
        {(id) => <input id={id} className={INPUT} type="date" value={form.proxima_revision_fecha} onChange={update("proxima_revision_fecha")} disabled={disabled} />}
      </Field>
    </div>
    <p className="-mt-2 text-xs text-slate-500" aria-live="polite">
      {manualNext ? <>Fecha fijada a mano: según la frecuencia sería el {institutionDate(computed)}. <button type="button" className="font-medium text-blue-700 underline disabled:opacity-50" disabled={disabled} onClick={() => setForm((previous) => ({ ...previous, proxima_revision_fecha: "" }))}>Usar la fecha calculada</button></>
        : form.proxima_revision_fecha ? null
          : computed ? `La próxima revisión se calcula sola: ${institutionDate(computed)}.`
            : "Sin fechas, la institución queda «Sin fecha programada» hasta que se finalice su primera revisión."}
    </p>
    <Field label="Avisar con anticipación (días)" help="Desde cuántos días antes del vencimiento la institución pasa a «Próximo» y entra en el aviso diario de mantenimientos que recibe jefatura.">
      {(id) => <input id={id} className={`${INPUT} sm:w-40`} type="number" required min="0" step="1" value={form.aviso_anticipacion_dias} onChange={update("aviso_anticipacion_dias")} disabled={disabled} />}
    </Field>
    <Field label="Observaciones" help="Notas internas del plan: contacto en la institución, horarios para la visita, qué incluye el servicio.">
      {(id) => <textarea id={id} className={INPUT} rows={3} value={form.observaciones} onChange={update("observaciones")} disabled={disabled} />}
    </Field>
    {editing && <div className="flex items-center gap-1 text-sm">
      <label className="flex items-center gap-2"><input type="checkbox" checked={form.activa} disabled={disabled} onChange={(event) => setForm((previous) => ({ ...previous, activa: event.target.checked }))} />Mantenimiento activo</label>
      <HelpTip label="Ayuda: mantenimiento activo">Si lo destilda, la institución sale de esta lista y deja de figurar en los avisos de vencimiento.</HelpTip>
    </div>}
  </div>;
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
        setError("Este cliente ya tiene un plan de mantenimiento activo. Puede abrir la institución existente.");
      } else setError(err.message || "No se pudo guardar el plan de mantenimiento.");
    } finally { setBusy(false); }
  };
  return <Modal title={editing ? "Editar plan de mantenimiento" : "Agregar institución"} busy={busy} onClose={onClose}>
    <form onSubmit={submit} className="space-y-5 p-4 sm:p-6" aria-busy={busy}>
      <ErrorNotice message={error} />
      {!editing && <div className="space-y-2">
        <p className="text-sm text-slate-500">Elija el cliente y configure cada cuánto se le hace el mantenimiento preventivo.</p>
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
      {existing ? <div className="rounded-lg border border-blue-200 bg-blue-50 p-4 text-sm text-blue-900">Este cliente ya tiene un plan de mantenimiento activo.</div>
        : <PlanFields form={form} setForm={setForm} disabled={busy || !selected || loading} editing={editing} />}
      <div className="flex flex-col-reverse justify-end gap-2 border-t pt-4 sm:flex-row">
        <button type="button" className={SECONDARY} onClick={onClose} disabled={busy}>Cancelar</button>
        {existing ? <button type="button" className={PRIMARY} onClick={() => onOpen(existing.customer_id)}>Ver institución<ChevronRight size={16} /></button>
          : <button type="submit" className={PRIMARY} disabled={busy || !selected || loading}>{busy ? "Guardando…" : editing ? "Guardar plan" : "Agregar institución"}</button>}
      </div>
    </form>
  </Modal>;
}

function FinishRevisionModal({ revision, initial, progress, busy, error, onClose, onConfirm }) {
  // Parte de la fecha puesta arriba de la planilla (aunque no se haya guardado todavía).
  const [form, setForm] = useState(() => ({ fecha_realizada: initial.fecha_realizada || today(), resumen: initial.resumen || "" }));
  const plan = revision.plan || {};
  const preview = nextRevisionPreview(plan, form.fecha_realizada);
  return <Modal title="Finalizar revisión" busy={busy} onClose={onClose}>
    <form className="space-y-4 p-4 sm:p-6" onSubmit={(event) => { event.preventDefault(); if (form.fecha_realizada && !busy) onConfirm(form); }}>
      <ErrorNotice message={error} />
      {progress.counts.pendiente > 0 && <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
        {progress.counts.pendiente === 1 ? "Queda 1 equipo sin revisar. Si finaliza igual, queda registrado como «Sin revisar»." : `Quedan ${progress.counts.pendiente} equipos sin revisar. Si finaliza igual, quedan registrados como «Sin revisar».`}
      </div>}
      <Field label="Fecha de la visita" required help="El día en que efectivamente se hizo el mantenimiento en la institución. Desde esta fecha se calcula la próxima revisión.">
        {(id) => <input id={id} type="date" className={`${INPUT} sm:w-56`} required max={today()} value={form.fecha_realizada} disabled={busy} onChange={(event) => setForm((previous) => ({ ...previous, fecha_realizada: event.target.value }))} />}
      </Field>
      <Field label="Resumen" help="Un comentario general de la visita (opcional). Se ve en el historial.">
        {(id) => <textarea id={id} rows={3} className={INPUT} value={form.resumen} disabled={busy} onChange={(event) => setForm((previous) => ({ ...previous, resumen: event.target.value }))} placeholder="Por ejemplo: se revisaron todos los equipos de UTI; quedó pendiente el quirófano 2." />}
      </Field>
      {form.fecha_realizada && <p className="rounded-md bg-blue-50 p-3 text-sm text-blue-900">{preview.moves
        ? `La próxima revisión quedará para el ${institutionDate(preview.date)} (la institución se revisa ${institutionPeriod(plan).toLocaleLowerCase("es")}).`
        : `Ya hay una revisión registrada el ${institutionDate(plan.ultima_revision_fecha)}, posterior a esta visita: la próxima revisión sigue siendo el ${institutionDate(plan.proxima_revision_fecha)}.`}</p>}
      <div className="flex flex-col-reverse justify-end gap-2 border-t pt-4 sm:flex-row">
        <button type="button" className={SECONDARY} onClick={onClose} disabled={busy}>Seguir revisando</button>
        <button type="submit" className={SUCCESS} disabled={busy || !form.fecha_realizada}><ClipboardCheck size={16} />{busy ? "Finalizando…" : "Finalizar revisión"}</button>
      </div>
    </form>
  </Modal>;
}

function ResultHelp() {
  return <div className="space-y-1">
    {ITEM_STATES.map((option) => <p key={option.value}><b>{option.label}:</b> {option.help}</p>)}
    <p>Si no marca nada, el equipo queda «Sin revisar». Tocar de nuevo el botón marcado lo desmarca.</p>
  </div>;
}

function ResultToggle({ value, name, disabled, onChange }) {
  return <div role="group" aria-label={`Resultado: ${name}`} className="flex flex-wrap gap-1">{RESULT_BUTTONS.map((option) => {
    const pressed = value === option.value;
    const label = ITEM_LABELS[option.value];
    return <button key={option.value} type="button" aria-pressed={pressed} aria-label={label} disabled={disabled}
      title={pressed ? `${label}. Tóquelo de nuevo para dejarlo «Sin revisar».` : label}
      className={`whitespace-nowrap rounded-full border px-2 py-1 text-xs font-semibold transition-colors disabled:opacity-60 ${pressed ? option.on : "border-slate-300 bg-white text-slate-600 hover:border-slate-400 hover:bg-slate-50"}`}
      onClick={() => onChange(pressed ? "pendiente" : option.value)}>{option.short}</button>;
  })}</div>;
}

const EMPTY_CELL = <span className="text-slate-300">—</span>;

// Una fila por equipo: con 150 equipos o más, las tarjetas obligaban a recorrer cientos de renglones.
const RevisionRow = memo(function RevisionRow({ item, editable, disabled, dirty, onChange }) {
  const name = item.equipo_snapshot || "Equipo sin descripción";
  const update = (key, value) => onChange({ ...item, [key]: value });
  const setState = (value) => onChange({
    ...item, estado_item: value,
    // Retirado deja de incluirse en la próxima; si se corrige a otro resultado, vuelve a incluirse.
    arrastrar_proxima: value === "retirado" ? false : item.estado_item === "retirado" ? true : item.arrastrar_proxima,
  });
  const identification = [item.serie_snapshot && `N/S ${item.serie_snapshot}`, item.interno_snapshot && `Interno ${item.interno_snapshot}`].filter(Boolean).join(" · ")
    || (item.device_id ? "Sin N/S cargado" : "Agregado a mano");
  const state = ITEM_STATES.find((option) => option.value === item.estado_item) || ITEM_STATES[0];
  const missingReason = item.estado_item === "no_controlado" && !String(item.motivo_no_control || "").trim();
  const showAccessories = Boolean(item.accesorios_cambiados || item.accesorios_detalle);
  return <li title={dirty ? "Cambios sin guardar" : undefined} className={`grid ${ROW_COLUMNS} border-b border-slate-100 px-3 py-2.5 last:border-b-0 ${dirty ? "bg-amber-50/70 shadow-[inset_3px_0_0_#f59e0b]" : ""}`}>
    <div className="col-span-2 min-w-0 xl:col-span-1">
      <div className="break-words text-sm font-medium leading-snug text-slate-900">{name}</div>
      <div className="text-xs text-slate-500">{identification}{dirty && <span className="sr-only"> (cambios sin guardar)</span>}</div>
    </div>
    {editable ? <>
      <div className="col-span-2 sm:col-span-1 sm:justify-self-end xl:justify-self-start"><ResultToggle value={item.estado_item} name={name} disabled={disabled} onChange={setState} /></div>
      <input className={CELL} aria-label={`Ubicación: ${name}`} placeholder="Ubicación" value={item.ubicacion_detalle || ""} disabled={disabled} onChange={(event) => update("ubicacion_detalle", event.target.value)} />
      <div className="min-w-0 space-y-1.5">
        {item.estado_item === "no_controlado" && <input className={`${CELL} ${missingReason ? "border-amber-500 bg-amber-50" : ""}`} required aria-invalid={missingReason} aria-label={`Por qué no se pudo revisar: ${name}`}
          placeholder="¿Por qué no se pudo revisar? *" value={item.motivo_no_control || ""} disabled={disabled} onChange={(event) => update("motivo_no_control", event.target.value)} />}
        <input className={CELL} aria-label={`Observaciones: ${name}`} placeholder="Observaciones" value={item.notas || ""} disabled={disabled} onChange={(event) => update("notas", event.target.value)} />
        {showAccessories && <input className={CELL} aria-label={`Accesorios cambiados: ${name}`} placeholder="¿Qué accesorios se cambiaron?" value={item.accesorios_detalle || ""} disabled={disabled} onChange={(event) => update("accesorios_detalle", event.target.value)} />}
      </div>
      <div className="col-span-2 flex flex-wrap items-center gap-x-5 gap-y-1 sm:col-span-1 sm:flex-col sm:items-start sm:justify-center xl:contents">
        <label className="flex items-center gap-1.5 text-xs text-slate-600 xl:justify-center">
          <input type="checkbox" aria-label={`Cambió accesorios: ${name}`} checked={Boolean(item.accesorios_cambiados)} disabled={disabled} onChange={(event) => update("accesorios_cambiados", event.target.checked)} />
          <span className="xl:hidden" aria-hidden="true">Cambió accesorios</span>
        </label>
        <label className="flex items-center gap-1.5 text-xs text-slate-600 xl:justify-center">
          <input type="checkbox" aria-label={`Incluir en la próxima revisión: ${name}`} checked={Boolean(item.arrastrar_proxima)} disabled={disabled} onChange={(event) => update("arrastrar_proxima", event.target.checked)} />
          <span className="xl:hidden" aria-hidden="true">Incluir en la próxima revisión</span>
        </label>
      </div>
    </> : <>
      <div className="col-span-2 sm:col-span-1 sm:justify-self-end xl:justify-self-start"><span className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium ${state.selected}`}>{state.label}</span></div>
      <div className={`break-words text-sm text-slate-700 ${item.ubicacion_detalle ? "" : "hidden xl:block"}`}><span className="text-slate-500 xl:hidden">Ubicación: </span>{item.ubicacion_detalle || EMPTY_CELL}</div>
      <div className={`min-w-0 break-words text-sm text-slate-700 ${item.notas || item.motivo_no_control || item.accesorios_cambiados ? "" : "hidden xl:block"}`}>
        {item.estado_item === "no_controlado" && item.motivo_no_control && <div><span className="text-slate-500">Motivo: </span>{item.motivo_no_control}</div>}
        {item.notas && <div><span className="text-slate-500 xl:hidden">Observaciones: </span>{item.notas}</div>}
        {item.accesorios_cambiados && <div><span className="text-slate-500">Accesorios: </span>{item.accesorios_detalle || "se cambiaron"}</div>}
        {!item.notas && !item.motivo_no_control && !item.accesorios_cambiados && EMPTY_CELL}
      </div>
      <div className={`col-span-2 text-xs text-slate-600 sm:col-span-1 xl:contents ${item.arrastrar_proxima ? "hidden" : ""}`}>
        <div className="hidden text-center xl:block">{item.accesorios_cambiados ? "Sí" : EMPTY_CELL}</div>
        <div className={`xl:text-center ${item.arrastrar_proxima ? "hidden xl:block" : ""}`}>{item.arrastrar_proxima ? "Sí" : <><span className="xl:hidden">No va en la próxima revisión</span><span className="hidden xl:inline">No</span></>}</div>
      </div>
    </>}
  </li>;
});

function RevisionList({ items, changedIds, editable, disabled, onChange, onMarkAllOk, bulkOkCount, onUndoBulkOk, query, setQuery, filter, onFilter, counts }) {
  const search = query.trim();
  const visible = items.filter((item) => (!filter.ids || filter.ids.has(item.id)) && (!search || matchesRevisionItem(item, search)));
  const chips = [["", "Todos", items.length], ...ITEM_STATES.map((option) => [option.value, option.label, counts[option.value] || 0])];
  // «Marcar todo OK» toca sólo lo que se ve y sigue «Sin revisar»: lo ya marcado como «No se pudo» o «Retirado» queda como está.
  const narrowed = Boolean(search || filter.state);
  const pendingVisible = editable ? visible.filter((item) => item.estado_item === "pendiente") : [];
  const markAllTitle = pendingVisible.length
    ? `Marca como OK ${pendingVisible.length === 1 ? "el equipo" : `los ${pendingVisible.length} equipos`} «Sin revisar»${narrowed ? " que se ven en la lista" : ""}. Los que ya tienen otro resultado no se tocan.`
    : `No queda ningún equipo «Sin revisar»${narrowed ? " en la lista" : ""}.`;
  return <section className="rounded-xl border border-slate-200 bg-white" aria-label="Equipos de la revisión">
    <div className="flex flex-col gap-2 border-b border-slate-200 p-3 lg:flex-row lg:items-center lg:justify-between">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative sm:flex-1 lg:w-80 lg:flex-none">
          <Search size={16} className="pointer-events-none absolute left-2.5 top-2 text-slate-400" />
          <input type="search" className={`${CELL} pl-8`} aria-label="Buscar equipo" placeholder="Buscar por equipo, N/S, interno o ubicación" value={query} onChange={(event) => setQuery(event.target.value)} />
        </div>
        {editable && <button type="button" title={markAllTitle} disabled={disabled || !pendingVisible.length}
          className="inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-md border border-emerald-600 bg-white px-3 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:border-slate-300 disabled:bg-white disabled:text-slate-400"
          onClick={() => onMarkAllOk(new Set(pendingVisible.map((item) => item.id)))}><CheckCheck size={15} />{narrowed ? "Marcar los visibles como OK" : "Marcar todo OK"}</button>}
      </div>
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filtrar por resultado">
        {chips.map(([value, label, count]) => <button key={value || "todos"} type="button" aria-pressed={filter.state === value}
          className={`rounded-full border px-2.5 py-1 text-xs ${filter.state === value ? "border-blue-500 bg-blue-50 font-semibold text-blue-800" : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"}`}
          onClick={() => onFilter(value)}>{label} <b>{count}</b></button>)}
        <span className="xl:hidden"><HelpTip label="Qué significa cada resultado"><ResultHelp /></HelpTip></span>
      </div>
    </div>
    {(query || filter.state) && <p className="border-b border-slate-100 px-3 py-1.5 text-xs text-slate-500">Mostrando {visible.length} de {items.length}.{filter.state && " Los que marque siguen a la vista hasta que cambie el filtro."}</p>}
    {editable && bulkOkCount > 0 && <p role="status" className="flex flex-wrap items-center gap-x-2 border-b border-emerald-100 bg-emerald-50 px-3 py-1.5 text-xs text-emerald-900">
      <span>{bulkOkCount === 1 ? "Se marcó 1 equipo como OK." : `Se marcaron ${bulkOkCount} equipos como OK.`} Cambie los que no estén bien y después guarde.</span>
      <button type="button" className="font-semibold underline disabled:opacity-50" disabled={disabled} onClick={onUndoBulkOk}>Deshacer</button>
    </p>}
    <div className={`sticky top-0 z-[5] hidden ${ROW_COLUMNS} border-b border-slate-200 bg-slate-50 px-3 py-2 text-[11px] font-semibold uppercase text-slate-500 xl:grid`}>
      <div>Equipo</div>
      <div className="flex items-center gap-1">Resultado<HelpTip label="Qué significa cada resultado"><ResultHelp /></HelpTip></div>
      <div className="flex items-center gap-1">Ubicación<HelpTip label="Ayuda: ubicación">Dónde está el equipo en la institución (sector, piso, sala). Se copia a la próxima revisión para encontrarlo más rápido.</HelpTip></div>
      <div className="flex items-center gap-1">Observaciones<HelpTip label="Ayuda: observaciones">Lo que encontró o hizo en esta visita. Queda en esta revisión; no se copia a la próxima.</HelpTip></div>
      <div className="flex items-center justify-center gap-1">Accesorios<HelpTip label="Ayuda: accesorios">Tíldelo si se cambiaron accesorios: aparece un campo en Observaciones para anotar cuáles.</HelpTip></div>
      <div className="flex items-center justify-center gap-1">Próxima<HelpTip label="Ayuda: incluir en la próxima revisión">Tildado, el equipo vuelve a aparecer en la próxima revisión. Destíldelo si ya no está en la institución; se puede volver a sumar con «Agregar equipo».</HelpTip></div>
    </div>
    {visible.length ? <ul>{visible.map((item) => <RevisionRow key={item.id} item={item} editable={editable} disabled={disabled} dirty={changedIds.has(item.id)} onChange={onChange} />)}</ul>
      : <p className="p-6 text-center text-sm text-slate-500">{items.length ? "Ningún equipo coincide con la búsqueda o el filtro." : `Esta revisión no tiene equipos.${editable ? " Sume los que se revisaron con «Agregar equipo»." : ""}`}</p>}
  </section>;
}

function AddItemForm({ available, busy, choice, setChoice, name, setName, onAdd }) {
  const [filter, setFilter] = useState("");
  const [globalResults, setGlobalResults] = useState([]);
  const [searchingGlobal, setSearchingGlobal] = useState(false);
  const [globalSearched, setGlobalSearched] = useState(false);

  const filteredAvailable = useMemo(() => {
    const q = normalizeInstitutionSearch(filter);
    if (!q) return available;
    return available.filter((device) =>
      normalizeInstitutionSearch([device.equipo, device.numero_serie, device.numero_interno].join(" ")).includes(q)
    );
  }, [available, filter]);

  const searchGlobal = async () => {
    const term = filter.trim();
    if (!term || searchingGlobal) return;
    setSearchingGlobal(true);
    try {
      const res = await getDevices({ q: term, propiedad: "mg" });
      const items = res?.items || (Array.isArray(res) ? res : []);
      const availIds = new Set(available.map((d) => String(d.device_id)));
      const extra = items.filter((d) => !availIds.has(String(d.id))).map((d) => ({
        device_id: d.id,
        equipo: [d.tipo_equipo, d.marca, d.modelo, d.variante].filter(Boolean).join(" "),
        numero_serie: d.numero_serie,
        numero_interno: d.numero_interno,
      }));
      setGlobalResults(extra);
      setGlobalSearched(true);
      if (extra.length === 1 && !choice) {
        setChoice(String(extra[0].device_id));
      }
    } catch {
      setGlobalResults([]);
      setGlobalSearched(true);
    } finally {
      setSearchingGlobal(false);
    }
  };

  return <form className="rounded-xl border border-dashed border-slate-300 bg-white p-4" onSubmit={(event) => { event.preventDefault(); onAdd(); }}>
    <h4 className="flex items-center gap-1 font-semibold text-slate-900">Agregar equipo a esta revisión
      <HelpTip label="Ayuda: agregar equipo">Los equipos propios alquilados a la institución aparecen solos en la lista. Si falta alguno, puede buscarlo por número de serie, interno o modelo para sumarlo.</HelpTip>
    </h4>
    <div className="mt-2 flex flex-col gap-2">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="sm:w-72">
          <label className="text-xs font-medium text-slate-600">Filtrar o buscar por N/S o interno</label>
          <div className="relative mt-1">
            <Search size={15} className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400" />
            <input
              type="search"
              className={`${INPUT} pl-8`}
              placeholder="Ej. MA23050810004 o MG 7206"
              value={filter}
              disabled={busy}
              onChange={(e) => {
                setFilter(e.target.value);
                setGlobalSearched(false);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && filter.trim() && filteredAvailable.length === 0) {
                  e.preventDefault();
                  searchGlobal();
                }
              }}
            />
          </div>
        </div>

        <Field label="Equipo" className="flex-1">
          {(id) => <select id={id} className={INPUT} value={choice} disabled={busy} onChange={(event) => setChoice(event.target.value)}>
            <option value="">Elegir…</option>
            {filteredAvailable.length > 0 && (
              <optgroup label={filter ? `Equipos de la institución (${filteredAvailable.length})` : "Equipos propios alquilados a la institución que no están en la lista"}>
                {filteredAvailable.map((device) => <option key={device.device_id} value={String(device.device_id)}>
                  {[device.equipo, device.numero_serie && `N/S ${device.numero_serie}`, device.numero_interno && `Interno ${device.numero_interno}`].filter(Boolean).join(" · ")}
                </option>)}
              </optgroup>
            )}
            {globalResults.length > 0 && (
              <optgroup label="Otros equipos propios encontrados en el sistema">
                {globalResults.map((device) => <option key={device.device_id} value={String(device.device_id)}>
                  {[device.equipo, device.numero_serie && `N/S ${device.numero_serie}`, device.numero_interno && `Interno ${device.numero_interno}`].filter(Boolean).join(" · ")}
                </option>)}
              </optgroup>
            )}
            <option value="libre">Otro equipo o elemento (escribir el nombre)</option>
          </select>}
        </Field>

        {choice === "libre" && <Field label="Nombre" className="flex-1">
          {(id) => <input id={id} className={INPUT} value={name} disabled={busy} onChange={(event) => setName(event.target.value)} placeholder="Nombre del equipo o elemento" />}
        </Field>}

        <button type="submit" className={SECONDARY} disabled={busy || !choice || (choice === "libre" && !name.trim())}><Plus size={16} />Agregar</button>
      </div>

      {filter.trim() && filteredAvailable.length === 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <span>No coincide ningún equipo pendiente de esta institución.</span>
          <button
            type="button"
            className="font-medium text-blue-600 underline hover:text-blue-800 disabled:opacity-50"
            disabled={busy || searchingGlobal}
            onClick={searchGlobal}
          >
            {searchingGlobal ? "Buscando en el sistema…" : "Buscar en todo el sistema"}
          </button>
          {globalSearched && globalResults.length === 0 && !searchingGlobal && (
            <span className="text-amber-600">No se encontraron equipos en el sistema con ese criterio.</span>
          )}
        </div>
      )}
    </div>
  </form>;
}

function RevisionEditor({ revisionId, customer, canManage, onBack, onRefresh, onStateChange }) {
  const customerId = String(customer.customer_id);
  const [data, setData] = useState(null);
  const [originalItems, setOriginalItems] = useState([]);
  const [header, setHeader] = useState(() => headerForm());
  const [originalHeader, setOriginalHeader] = useState(() => headerForm());
  const [correcting, setCorrecting] = useState(false);
  const [finishing, setFinishing] = useState(false);
  const [addChoice, setAddChoice] = useState("");
  const [newName, setNewName] = useState("");
  const [query, setQuery] = useState("");
  // El filtro guarda qué equipos coincidían al elegirlo: si no, al marcar uno desaparecería de la vista.
  const [filter, setFilter] = useState({ state: "", ids: null });
  // Los que pasó a OK el último «Marcar todo OK», para poder deshacerlo hasta guardar.
  const [bulkOk, setBulkOk] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const requestRef = useRef(0);
  const mutationRef = useRef(false);
  const headingRef = useRef(null);
  const revision = data?.revision;
  const isDraft = revision?.estado === "borrador";
  const editable = canManage && Boolean(revision) && (isDraft || correcting);
  const items = data?.items || [];
  const changed = useMemo(() => changedRevisionItems(items, originalItems), [items, originalItems]);
  const changedIds = useMemo(() => new Set(changed.map((row) => row.id)), [changed]);
  // En curso sólo se edita la fecha de la visita; al corregir una finalizada, también el resumen.
  const headerChanges = editable ? revisionHeaderPayload(header, originalHeader) : {};
  const visitDateId = useId();
  const pendingAdd = addChoice === "libre" ? newName.trim() : addChoice;
  const dirty = editable && (changed.length > 0 || Object.keys(headerChanges).length > 0 || Boolean(pendingAdd));
  const progress = revisionProgress(items);

  const applyDetail = (result) => {
    setData(result); setOriginalItems(result.items || []);
    const nextHeader = headerForm(result.revision); setHeader(nextHeader); setOriginalHeader(nextHeader);
  };
  const load = useCallback(async () => {
    const requestId = ++requestRef.current;
    setLoading(true); setError("");
    try {
      const result = await getPreventivoRevision(revisionId);
      if (requestRef.current !== requestId) return;
      if (String(result.revision?.customer_id) !== customerId) throw new Error("La revisión no corresponde a esta institución.");
      setData(result); setOriginalItems(result.items || []); setBulkOk(null);
      const nextHeader = headerForm(result.revision); setHeader(nextHeader); setOriginalHeader(nextHeader);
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
  const addItem = async () => {
    const payload = addChoice === "libre"
      ? { equipo_snapshot: newName.trim(), estado_item: "pendiente", arrastrar_proxima: true }
      : { device_id: Number(addChoice), estado_item: "pendiente", arrastrar_proxima: true };
    const result = await postPreventivoRevisionItem(revisionId, payload);
    setData((previous) => ({
      ...previous, items: [...previous.items, result.item],
      equipos_disponibles: (previous.equipos_disponibles || []).filter((device) => String(device.device_id) !== String(result.item.device_id)),
    }));
    setOriginalItems((previous) => [...previous, result.item]);
    setFilter((previous) => previous.ids ? { ...previous, ids: new Set([...previous.ids, result.item.id]) } : previous);
    setAddChoice(""); setNewName("");
  };
  const saveItems = async () => {
    await saveRevisionDraft({ items, originalItems, saveItem: (id, payload) => patchPreventivoRevisionItem(revisionId, id, payload), onSaved: saved });
    setBulkOk(null);
    if (pendingAdd) await addItem();
  };
  const mutate = async (operation) => {
    if (!editable || mutationRef.current) return false;
    mutationRef.current = true; setBusy(true); setError(""); setMessage("");
    try { await operation(); return true; }
    catch (err) { setError(err.message || "No se pudo guardar. Sus cambios siguen en pantalla."); return false; }
    finally { mutationRef.current = false; setBusy(false); }
  };
  const saveProgress = () => mutate(async () => {
    await saveItems();
    const payload = revisionHeaderPayload(header, originalHeader);
    if (Object.keys(payload).length) applyDetail(await patchPreventivoRevision(revisionId, payload));
    setMessage("Avance guardado. Puede seguir ahora o más tarde.");
  });
  const add = () => mutate(async () => { await addItem(); setMessage("Equipo agregado a la revisión."); });
  const finish = async (form) => {
    const ok = await mutate(async () => {
      await saveItems();
      const result = await postPreventivoRevisionCerrar(revisionId, form);
      applyDetail(await getPreventivoRevision(revisionId));
      setMessage(result.plan?.ultima_revision_fecha === form.fecha_realizada
        ? `Revisión finalizada. La próxima revisión quedó para el ${institutionDate(result.plan?.proxima_revision_fecha)}.`
        : "Revisión finalizada. La próxima revisión no cambió porque ya había una visita posterior registrada.");
      await onRefresh();
    });
    if (ok) setFinishing(false);
  };
  const saveCorrection = () => {
    if (!header.fecha_realizada) { setError("Indique la fecha de la visita."); return; }
    mutate(async () => {
      await saveItems();
      const payload = revisionHeaderPayload(header, originalHeader);
      const detail = Object.keys(payload).length ? await patchPreventivoRevision(revisionId, payload) : await getPreventivoRevision(revisionId);
      applyDetail(detail); setCorrecting(false);
      setMessage(payload.fecha_realizada
        ? `Corrección guardada. La próxima revisión de la institución es el ${institutionDate(detail.revision?.plan?.proxima_revision_fecha)}.`
        : "Corrección guardada.");
      await onRefresh();
    });
  };
  const cancelCorrection = () => {
    if (dirty && !window.confirm("¿Descartar los cambios de la corrección?")) return;
    setData((previous) => ({ ...previous, items: originalItems })); setHeader(originalHeader);
    setAddChoice(""); setNewName(""); setError(""); setBulkOk(null); setCorrecting(false);
  };
  // Estable: con cientos de filas memorizadas, tipear en una no redibuja las demás.
  const updateItem = useCallback((next) => { setMessage(""); setData((previous) => ({ ...previous, items: previous.items.map((row) => row.id === next.id ? next : row) })); }, []);
  // De «Sin revisar» a OK no cambia «Incluir en la próxima»; deshacer sólo vuelve atrás los que siguen en OK.
  const markAllOk = (ids) => {
    setMessage("");
    setData((previous) => ({ ...previous, items: previous.items.map((row) => ids.has(row.id) && row.estado_item === "pendiente" ? { ...row, estado_item: "ok" } : row) }));
    setBulkOk(ids);
  };
  const undoBulkOk = () => {
    const ids = bulkOk;
    setData((previous) => ({ ...previous, items: previous.items.map((row) => ids?.has(row.id) && row.estado_item === "ok" ? { ...row, estado_item: "pendiente" } : row) }));
    setBulkOk(null);
  };
  const chooseFilter = (state) => setFilter(state ? { state, ids: new Set(items.filter((item) => item.estado_item === state).map((item) => item.id)) } : { state: "", ids: null });
  const status = busy ? changed.length > 1 ? `Guardando… faltan ${changed.length} equipos.` : "Guardando…" : changed.length ? `${plural(changed.length, "equipo", "equipos")} con cambios sin guardar.`
    : Object.keys(headerChanges).length ? "Hay cambios sin guardar en los datos de la visita."
      : pendingAdd ? "Hay un equipo elegido para agregar; se suma al guardar." : isDraft ? "Todo guardado. Puede seguir ahora o más tarde." : "Todavía no hizo cambios.";

  return <div className="space-y-4" aria-busy={loading || busy}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <button type="button" className="inline-flex items-center gap-2 text-sm font-medium text-blue-700 hover:underline disabled:opacity-50" disabled={busy} onClick={onBack}><ArrowLeft size={17} />Volver a {customer.razon_social}</button>
      <button type="button" title="Recargar datos de la revisión" className={SECONDARY} disabled={busy || loading} onClick={load}>
        <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
        Actualizar
      </button>
    </div>
    <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">{revision && <RevisionBadge estado={revision.estado} />}{correcting && <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-medium text-amber-900">Corrigiendo</span>}</div>
          <div className="mt-2 flex items-center gap-1">
            <h3 ref={headingRef} tabIndex={-1} className="text-lg font-semibold text-slate-900 outline-none">{loading && !revision ? "Cargando revisión…" : !revision ? "Revisión"
              : !isDraft ? `Revisión del ${institutionDate(revision.fecha_realizada)}`
                : revision.fecha_programada ? `Revisión programada para el ${institutionDate(revision.fecha_programada)}` : "Revisión en curso"}</h3>
            {isDraft && revision?.fecha_programada && <HelpTip label="Ayuda: fecha programada">Es la fecha en que le toca el mantenimiento según el plan: esta planilla es la de esa revisión. Se puede ir cargando antes; para calcular la próxima se usa la fecha en que efectivamente se hace la visita.</HelpTip>}
          </div>
          {revision && <p className="text-sm text-slate-500">{customer.razon_social}</p>}
        </div>
        {revision && !isDraft && canManage && !correcting && <button type="button" className={SECONDARY} onClick={() => { setMessage(""); setCorrecting(true); }}><Pencil size={15} />Corregir revisión</button>}
      </div>
      {revision && isDraft && <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        {canManage ? <>
          <label htmlFor={visitDateId} className="font-medium text-slate-700">Fecha de la visita</label>
          <HelpTip label="Ayuda: fecha de la visita">El día en que efectivamente se hace el mantenimiento en la institución. Déjela vacía hasta que se haga la visita; al finalizar, la próxima revisión se calcula desde esta fecha.</HelpTip>
          <input id={visitDateId} type="date" className={`${FIELD} py-1.5`} max={today()} value={header.fecha_realizada} disabled={busy} onChange={(event) => setHeader((previous) => ({ ...previous, fecha_realizada: event.target.value }))} />
          {!header.fecha_realizada && <span className="text-xs text-slate-500">Se completa el día de la visita.</span>}
        </> : <><span className="font-medium text-slate-700">Fecha de la visita:</span><span className="text-slate-900">{header.fecha_realizada ? institutionDate(header.fecha_realizada) : "todavía sin indicar"}</span></>}
      </div>}
      {revision && <p className="mt-3 rounded-md bg-slate-50 p-3 text-sm text-slate-600">{isDraft
        ? canManage ? "Marque cada equipo con «OK», «No se pudo» o «Retirado»; si no marca nada, queda «Sin revisar». Si casi todos están bien, toque «Marcar todo OK» y después cambie sólo los que no. Puede ir cargando la planilla de a poco y guardar el avance. Cuando se haga la visita, ponga su fecha y toque «Finalizar revisión»: desde esa fecha se calcula la próxima." : "Esta revisión todavía no se finalizó."
        : correcting ? `Está corrigiendo una revisión ya finalizada; el cambio queda registrado a su nombre. ${revision.es_ultima_cerrada ? "Si cambia la fecha de la visita, la próxima revisión se recalcula." : "Como hay una revisión posterior, cambiar esta fecha no mueve la próxima revisión."}`
          : canManage ? "Revisión finalizada. Si hubo un error de carga, toque «Corregir revisión»." : "Revisión finalizada. Sólo lectura."}</p>}
    </section>
    <ErrorNotice message={error} onRetry={!data && !loading ? load : undefined} />
    {message && <div role="status" className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-800">{message}</div>}
    {revision && <>
      {!isDraft && <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
        <h4 className="mb-3 font-semibold text-slate-900">Datos de la visita</h4>
        {correcting ? <div className="grid gap-4 sm:grid-cols-[14rem_1fr]">
          <Field label="Fecha de la visita" required help="El día en que se hizo el mantenimiento. Si es la última revisión, la próxima se calcula desde esta fecha.">
            {(id) => <input id={id} type="date" className={INPUT} required max={today()} value={header.fecha_realizada} disabled={busy} onChange={(event) => setHeader((previous) => ({ ...previous, fecha_realizada: event.target.value }))} />}
          </Field>
          <Field label="Resumen">{(id) => <textarea id={id} rows={2} className={INPUT} value={header.resumen} disabled={busy} onChange={(event) => setHeader((previous) => ({ ...previous, resumen: event.target.value }))} />}</Field>
        </div> : <dl className="grid gap-4 sm:grid-cols-3">
          <Info label="Fecha de la visita">{institutionDate(revision.fecha_realizada)}</Info>
          <Info label="Finalizada por">{revision.realizada_por_nombre || "—"}</Info>
          <Info label="Resumen"><span className="whitespace-pre-wrap">{revision.resumen || "Sin resumen"}</span></Info>
        </dl>}
      </section>}
      <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5" aria-label="Avance de la revisión">
        <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
          <span className="font-medium text-slate-900">{progress.done} de {plural(progress.total, "equipo", "equipos")} con resultado</span>
          {isDraft && progress.counts.pendiente > 0 && <span className="text-slate-500">{progress.counts.pendiente === 1 ? "Falta 1" : `Faltan ${progress.counts.pendiente}`}</span>}
        </div>
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label="Equipos con resultado" aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}>
          <div className="h-2 rounded-full bg-emerald-500 transition-all" style={{ width: `${progress.total ? Math.round((progress.done / progress.total) * 100) : 0}%` }} />
        </div>
      </section>
      <RevisionList items={items} changedIds={changedIds} editable={editable} disabled={busy} onChange={updateItem}
        onMarkAllOk={markAllOk} bulkOkCount={bulkOk?.size || 0} onUndoBulkOk={undoBulkOk}
        query={query} setQuery={setQuery} filter={filter} onFilter={chooseFilter} counts={progress.counts} />
      {editable && <AddItemForm available={data.equipos_disponibles || []} busy={busy} choice={addChoice} setChoice={setAddChoice} name={newName} setName={setNewName} onAdd={add} />}
      {editable && <div className="sticky bottom-0 z-10 rounded-lg border border-slate-200 bg-white/95 p-3 shadow-[0_-2px_8px_rgba(0,0,0,0.06)] backdrop-blur">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-slate-600" aria-live="polite">{status}</p>
          <div className="grid grid-cols-2 gap-2 sm:flex">
            {isDraft ? <>
              <button type="button" className={`${SECONDARY} px-2 sm:px-3`} disabled={busy || !dirty} onClick={saveProgress}><Check size={16} />Guardar avance</button>
              <button type="button" className={`${SUCCESS} px-2 sm:px-4`} disabled={busy} onClick={() => { setError(""); setFinishing(true); }}><ClipboardCheck size={16} />Finalizar revisión…</button>
            </> : <>
              <button type="button" className={`${SECONDARY} px-2 sm:px-3`} disabled={busy} onClick={cancelCorrection}>Cancelar corrección</button>
              <button type="button" className={`${PRIMARY} px-2 sm:px-4`} disabled={busy || !dirty} onClick={saveCorrection}><Check size={16} />{busy ? "Guardando…" : "Guardar corrección"}</button>
            </>}
          </div>
        </div>
      </div>}
    </>}
    {finishing && revision && <FinishRevisionModal revision={revision} initial={header} progress={progress} busy={busy} error={error} onClose={() => setFinishing(false)} onConfirm={finish} />}
  </div>;
}

function RevisionHistoryRow({ revision, canManage, busy, onOpen }) {
  const isDraft = revision.estado === "borrador";
  const total = Number(revision.total_items || 0);
  const results = [
    revision.items_ok && `${revision.items_ok} OK`,
    revision.items_no_controlados && `${revision.items_no_controlados} no ${Number(revision.items_no_controlados) === 1 ? "se pudo" : "se pudieron"} revisar`,
    revision.items_retirados && plural(Number(revision.items_retirados), "retirado", "retirados"),
    !isDraft && revision.items_pendientes && `${revision.items_pendientes} sin revisar`,
  ].filter(Boolean).join(", ");
  const done = total - Number(revision.items_pendientes || 0);
  const detail = [
    isDraft ? `${done} de ${plural(total, "equipo", "equipos")} con resultado` : `${plural(total, "equipo", "equipos")}${results ? `: ${results}` : ""}`,
    !isDraft && revision.realizada_por_nombre && `Finalizada por ${revision.realizada_por_nombre}`,
  ].filter(Boolean).join(" · ");
  return <li className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between">
    <div className="flex min-w-0 items-start gap-3">
      <RevisionBadge estado={revision.estado} />
      <div className="min-w-0">
        <div className="text-sm font-medium text-slate-900">{revision.fecha_realizada ? `Visita del ${institutionDate(revision.fecha_realizada)}`
          : revision.fecha_programada ? `Programada para el ${institutionDate(revision.fecha_programada)}` : "Revisión en curso"}</div>
        <div className="text-xs text-slate-500">{detail}</div>
        {revision.resumen && <div className="mt-1 line-clamp-2 break-words text-xs text-slate-600">{revision.resumen}</div>}
      </div>
    </div>
    <button type="button" className={`${SECONDARY} shrink-0`} disabled={busy} onClick={() => onOpen(revision.id)}>{isDraft ? (canManage ? "Continuar" : "Ver") : canManage ? "Ver o corregir" : "Ver"}<ChevronRight size={15} /></button>
  </li>;
}

function PreventivoFollowupsPanel({ customerId, canManage }) {
  const [items, setItems] = useState([]);
  const [assignees, setAssignees] = useState([]);
  const [drafts, setDrafts] = useState({});
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await getPreventivoSeguimientos({ ...(customerId ? { customer_id: customerId } : {}), estado: "abiertos" });
      const next = result.items || [];
      setItems(next);
      setAssignees(result.asignables || []);
      setDrafts((current) => {
        const merged = { ...current };
        next.forEach((item) => {
          merged[item.id] = {
            fecha_programada: merged[item.id]?.fecha_programada || item.fecha_programada || "",
            asignado_a: merged[item.id]?.asignado_a ?? item.asignado_a ?? "",
            resultado: merged[item.id]?.resultado || item.resultado || "ok",
            detalle: merged[item.id]?.detalle ?? "",
          };
        });
        return merged;
      });
    } catch (err) {
      setError(err?.message || "No se pudieron cargar los seguimientos pendientes.");
    } finally {
      setLoading(false);
    }
  }, [customerId]);

  useEffect(() => { load(); }, [load]);

  const setDraft = (id, key, value) => setDrafts((current) => ({
    ...current,
    [id]: { ...(current[id] || {}), [key]: value },
  }));

  const save = async (item, patch) => {
    setBusyId(item.id);
    setError("");
    setNotice("");
    try {
      await patchPreventivoSeguimiento(item.id, patch);
      setNotice("Seguimiento actualizado.");
      await load();
    } catch (err) {
      setError(err?.message || "No se pudo actualizar el seguimiento.");
    } finally {
      setBusyId(null);
    }
  };

  return <section className="space-y-3 rounded-xl border border-amber-200 bg-amber-50/40 p-4 sm:p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h3 className="font-semibold text-slate-900">Seguimientos pendientes <span className="text-sm font-normal text-slate-500">({items.length})</span></h3>
        <p className="mt-1 text-xs text-slate-600">Equipos que quedaron pendientes o no se pudieron revisar durante una visita.</p>
      </div>
      <button type="button" className={SECONDARY} disabled={loading || busyId !== null} onClick={load}>{loading ? "Actualizando…" : "Actualizar"}</button>
    </div>
    <ErrorNotice message={error} />
    {notice && <div role="status" className="rounded border border-emerald-200 bg-emerald-50 p-2 text-sm text-emerald-800">{notice}</div>}
    {loading && !items.length ? <p role="status" className="py-2 text-sm text-slate-500">Cargando seguimientos…</p>
      : !items.length ? <p className="rounded-md bg-white p-3 text-sm text-slate-600">No hay seguimientos pendientes para esta institución.</p>
        : <ul className="space-y-3">{items.map((item) => {
          const draft = drafts[item.id] || {};
          const isBusy = busyId === item.id;
          const result = draft.resultado || "ok";
          const equipment = [item.equipo_snapshot, item.serie_snapshot && `N/S ${item.serie_snapshot}`, item.interno_snapshot && `MG ${item.interno_snapshot}`].filter(Boolean).join(" · ") || `Equipo de la visita #${item.revision_id}`;
          return <li key={item.id} className="rounded-lg border border-amber-200 bg-white p-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="font-medium text-slate-900">{equipment}</div>
                {!customerId && <div className="text-xs font-medium text-blue-700">{item.customer_nombre || "Institución"}</div>}
                <div className="mt-1 text-xs text-slate-600">Visita: {institutionDate(item.revision_fecha_realizada || item.revision_fecha_programada)} · {item.estado === "programado" ? "Programado" : "Pendiente"}</div>
                {item.motivo_no_control && <p className="mt-2 whitespace-pre-wrap text-sm text-amber-900">Motivo original: {item.motivo_no_control}</p>}
                {item.detalle && item.detalle !== item.motivo_no_control && <p className="mt-1 whitespace-pre-wrap text-xs text-slate-600">Última gestión: {item.detalle}</p>}
              </div>
              {item.asignado_a_nombre && <span className="rounded-full bg-slate-100 px-2 py-1 text-xs text-slate-700">Asignado a {item.asignado_a_nombre}</span>}
            </div>
            {canManage && <div className="mt-3 grid gap-2 border-t pt-3 md:grid-cols-2">
              <label className="text-xs font-medium text-slate-600">Fecha de próxima visita
                <input className={INPUT} type="date" value={draft.fecha_programada || ""} onChange={(event) => setDraft(item.id, "fecha_programada", event.target.value)} />
              </label>
              <label className="text-xs font-medium text-slate-600">Asignar a
                <select className={INPUT} value={draft.asignado_a || ""} onChange={(event) => setDraft(item.id, "asignado_a", event.target.value)}>
                  <option value="">Sin asignar</option>
                  {assignees.map((user) => <option key={user.id} value={user.id}>{user.nombre}</option>)}
                </select>
              </label>
              <label className="text-xs font-medium text-slate-600 md:col-span-2">Detalle de esta gestión
                <textarea className={INPUT} rows={2} value={draft.detalle || ""} onChange={(event) => setDraft(item.id, "detalle", event.target.value)} />
              </label>
              <div className="flex flex-wrap items-center gap-2 md:col-span-2">
                <button type="button" className={SECONDARY} disabled={isBusy || !draft.fecha_programada} onClick={() => save(item, {
                  estado: "programado", fecha_programada: draft.fecha_programada,
                  asignado_a: draft.asignado_a || null, detalle: draft.detalle,
                })}>{isBusy ? "Guardando…" : "Programar"}</button>
                <select className={`${FIELD} min-w-40`} value={result} onChange={(event) => setDraft(item.id, "resultado", event.target.value)}>
                  <option value="ok">Controlado: OK</option>
                  <option value="retirado">Equipo retirado</option>
                  <option value="no_controlado">No se pudo controlar otra vez</option>
                  <option value="otro">Otro resultado</option>
                </select>
                <button type="button" className={result === "no_controlado" ? SECONDARY : SUCCESS} disabled={isBusy || !String(draft.detalle || "").trim()} onClick={() => save(item, {
                  estado: result === "no_controlado" ? (item.estado === "programado" ? "programado" : "pendiente") : "resuelto",
                  fecha_programada: result === "no_controlado" ? (draft.fecha_programada || null) : undefined,
                  asignado_a: draft.asignado_a || null,
                  resultado: result,
                  detalle: draft.detalle,
                  cumplida_fecha: today(),
                })}>{isBusy ? "Guardando…" : result === "no_controlado" ? "Guardar intento" : "Resolver seguimiento"}</button>
              </div>
            </div>}
          </li>;
        })}</ul>}
  </section>;
}

export default function InstitucionesPanel({ active, items, loaded, loading, error, onReload, canManage, canOpenCustomers }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedId = searchParams.get("institucion_id") || "";
  const revisionId = selectedId ? searchParams.get("revision_id") || "" : "";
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
  const [starting, setStarting] = useState(false);
  const [notice, setNotice] = useState("");
  const [editorStatus, setEditorStatus] = useState({ dirty: false, busy: false });
  const requestRef = useRef(0);
  const selectionRef = useRef(0);
  const startingRef = useRef(false);
  const previousRevisionRef = useRef(revisionId);
  const all = useMemo(() => institutionRows(items), [items]);
  const rows = useMemo(() => institutionRows(items, { query, state, draftsOnly }), [items, query, state, draftsOnly]);
  const visibleHistory = historyCustomerId === selectedId ? history : [];
  const plan = historyCustomerId === selectedId ? historyPlan : selected?.plan;
  const draft = historyCustomerId === selectedId ? visibleHistory.find((revision) => revision.estado === "borrador") : null;
  const draftId = historyCustomerId === selectedId ? draft?.id : selected?.borrador_revision_id;
  const busy = editorStatus.busy || starting;
  const watchedParams = ["institucion_id", "revision_id", "tab"];
  // Sólo frena lo que hace el editor: abrir la revisión recién creada es una navegación propia.
  const blocker = useBlocker(({ currentLocation, nextLocation }) => active && (editorStatus.busy || editorStatus.dirty) && (currentLocation.pathname !== nextLocation.pathname
    || watchedParams.some((key) => new URLSearchParams(currentLocation.search).get(key) !== new URLSearchParams(nextLocation.search).get(key))));
  useEffect(() => {
    if (blocker.state !== "blocked") return;
    if (!editorStatus.busy && window.confirm("Hay cambios sin guardar. ¿Desea salir y descartarlos?")) blocker.proceed();
    else blocker.reset();
  }, [blocker, editorStatus.busy]);
  useEffect(() => {
    if (!active || !editorStatus.dirty) return;
    const handler = (event) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [active, editorStatus.dirty]);
  const setParams = (updates) => setSearchParams((previous) => {
    const next = new URLSearchParams(previous);
    Object.entries(updates).forEach(([key, value]) => { if (value) next.set(key, String(value)); else next.delete(key); });
    return next;
  });
  const select = (id) => { setNotice(""); setParams({ institucion_id: id, revision_id: "" }); };
  const openRevision = (id) => { setNotice(""); setParams({ revision_id: id }); };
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
    setHistory([]); setHistoryPlan(null); setHistoryCustomerId(""); setHistoryError(""); setEditorStatus({ dirty: false, busy: false }); setStarting(false);
    loadHistory();
    return () => { requestRef.current++; selectionRef.current++; };
  }, [loadHistory]);
  // Al volver de una revisión, el historial tiene que mostrar lo que se guardó en ella.
  useEffect(() => {
    if (previousRevisionRef.current && !revisionId) loadHistory();
    previousRevisionRef.current = revisionId;
  }, [revisionId, loadHistory]);
  const refresh = async () => { await Promise.all([onReload(), loadHistory()]); };
  const startRevision = async () => {
    if (!canManage || !selectedId || startingRef.current || busy) return;
    if (draftId) { openRevision(draftId); return; }
    const customerId = selectedId; const selectionId = selectionRef.current;
    startingRef.current = true; setStarting(true); setHistoryError("");
    try {
      const result = await postCustomerPreventivoRevision(customerId, {});
      if (selectionId !== selectionRef.current) return;
      openRevision(result.revision.id);
      refresh();
    } catch (err) { if (selectionId === selectionRef.current) setHistoryError(err.message || "No se pudo empezar la revisión."); }
    finally { startingRef.current = false; setStarting(false); }
  };
  const filterBy = (key) => {
    if (key === "borrador") { setState(""); setDraftsOnly(true); }
    else { setState(key); setDraftsOnly(false); }
  };
  if (!active) return null;

  const summaryCards = [
    { key: "", label: "Instituciones", count: all.length, Icon: Building2, color: "text-blue-600", help: "Clientes con plan de mantenimiento preventivo activo. Toque para ver todas.", activeCard: !state && !draftsOnly },
    { key: "vencido", label: "Vencidas", count: all.filter((customer) => customer.preventivo_estado === "vencido").length, Icon: CalendarDays, color: "text-red-600", help: "Ya pasó la fecha de la próxima revisión y todavía no se finalizó una revisión nueva.", activeCard: state === "vencido" },
    { key: "proximo", label: "Próximas", count: all.filter((customer) => customer.preventivo_estado === "proximo").length, Icon: CalendarDays, color: "text-amber-600", help: "Vencen dentro de los días de aviso configurados en su plan.", activeCard: state === "proximo" },
    { key: "sin_fecha", label: "Sin fecha", count: all.filter((customer) => customer.preventivo_estado === "sin_fecha").length, Icon: CalendarDays, color: "text-violet-600", help: "El plan está activo, pero no tiene una próxima revisión cargada.", activeCard: state === "sin_fecha" },
    { key: "borrador", label: "Revisiones en curso", count: all.filter((customer) => customer.borrador_revision_id).length, Icon: ClipboardList, color: "text-violet-600", help: "Revisiones empezadas que todavía no se finalizaron. Mientras no se finalicen, no se actualiza la próxima fecha.", activeCard: draftsOnly },
  ];

  return <div className="space-y-5" data-no-route-state="true">
    {!revisionId && <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-xl font-semibold text-slate-900">Instituciones</h2><p className="mt-1 text-sm text-slate-500">Mantenimiento preventivo periódico de clientes: cada cuánto se los visita, cuándo toca la próxima revisión y qué se encontró en cada visita.</p></div>
      {canManage && <button className={PRIMARY} onClick={() => setFormMode("add")} disabled={loading || !loaded || busy}><Plus size={17} />Agregar institución</button>}</div>}
    <ErrorNotice message={error} onRetry={onReload} />
    {notice && <div role="status" className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-800">{notice}</div>}
    {!selectedId ? <>
      <UsageGuide />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{summaryCards.map(({ key, label, count, Icon, color, help, activeCard }) => <div key={label} className={`relative rounded-lg border bg-white transition-colors ${activeCard ? "border-blue-400 ring-1 ring-blue-400" : "border-slate-200 hover:border-slate-300"}`}>
        <button type="button" className="w-full p-4 text-left" aria-pressed={activeCard} onClick={() => filterBy(key)}>
          <div className="flex items-center gap-2 pr-6 text-xs text-slate-500"><Icon size={16} className={`shrink-0 ${color}`} />{label}</div>
          <div className="mt-2 text-2xl font-semibold text-slate-900">{loading && !loaded ? "—" : count}</div>
        </button>
        <span className="absolute right-2 top-2"><HelpTip label={`Qué es «${label}»`}>{help}</HelpTip></span>
      </div>)}</div>
      <PreventivoFollowupsPanel canManage={canManage} />
      <div className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 lg:flex-row lg:items-end">
        <label className="flex-1 space-y-1 text-xs font-medium text-slate-600">Buscar institución<div className="relative"><Search size={17} className="absolute left-3 top-2.5 text-slate-400" /><input className={`${INPUT} pl-9`} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Nombre, alias, código o CUIT" /></div></label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Estado<select className={INPUT} value={state} onChange={(event) => setState(event.target.value)}><option value="">Todos los estados</option>{Object.entries(STATES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="flex items-center gap-2 py-2 text-sm text-slate-600"><input type="checkbox" checked={draftsOnly} onChange={(event) => setDraftsOnly(event.target.checked)} />Sólo con revisión en curso</label>
        {(query || state || draftsOnly) && <button className={SECONDARY} onClick={() => { setQuery(""); setState(""); setDraftsOnly(false); }}>Limpiar filtros</button>}
        <button className={SECONDARY} disabled={loading} onClick={onReload}>{loading ? "Actualizando…" : "Actualizar"}</button>
      </div>
      {loading && !loaded ? <div role="status" className="p-8 text-center text-sm text-slate-500">Cargando instituciones…</div>
        : !loaded && error ? null : rows.length ? <><p className="text-xs text-slate-500">{rows.length} de {plural(all.length, "institución", "instituciones")} · Primero las vencidas y las más próximas</p>
          <DesktopTableWrap><table className="min-w-full text-left text-sm"><thead className="bg-slate-50 text-xs text-slate-500"><tr>
            <th className="px-4 py-3 font-medium">Institución</th>
            <th className="px-4 py-3 font-medium"><span className="inline-flex items-center gap-1">Estado<HelpTip label="Ayuda: estado"><b>Vencido:</b> ya pasó la fecha de la próxima revisión. <b>Próximo:</b> vence dentro de los días de aviso. <b>Al día:</b> todavía falta. <b>Sin fecha programada:</b> no tiene última ni próxima revisión cargadas.</HelpTip></span></th>
            <th className="px-4 py-3 font-medium">Próxima revisión</th>
            <th className="px-4 py-3 font-medium">Frecuencia</th>
            <th className="px-4 py-3 font-medium"><span className="inline-flex items-center gap-1">Equipos<HelpTip label="Ayuda: equipos">Equipos cargados a nombre del cliente en la pestaña Equipos. Son los que aparecen solos en cada revisión.</HelpTip></span></th>
            <th className="px-4 py-3 font-medium"><span className="sr-only">Acciones</span></th>
          </tr></thead><tbody className="divide-y divide-slate-100">{rows.map((customer) => <tr key={customer.customer_id} className="hover:bg-slate-50">
            <td className="px-4 py-4"><button className="text-left font-semibold text-blue-700 hover:underline" onClick={() => select(customer.customer_id)}>{customer.razon_social}</button><div><CustomerMeta customer={customer} /></div>{customer.borrador_revision_id && <span className="mt-1 inline-block text-xs font-medium text-violet-700">Revisión en curso</span>}</td>
            <td className="px-4 py-4"><StateBadge institution={customer} />{customer.plan?.proxima_revision_fecha && <div className="mt-1 text-xs text-slate-500">{institutionDueText(customer.preventivo_dias_restantes)}</div>}</td>
            <td className="px-4 py-4">{institutionDate(customer.plan?.proxima_revision_fecha)}</td><td className="px-4 py-4">{institutionPeriod(customer.plan)}</td><td className="px-4 py-4">{customer.total_equipos || 0}</td>
            <td className="px-4 py-4 text-right"><button className={SECONDARY} onClick={() => select(customer.customer_id)} aria-label={`Abrir ${customer.razon_social}`}>Abrir<ChevronRight size={15} /></button></td>
          </tr>)}</tbody></table></DesktopTableWrap>
          <MobileDataList>{rows.map((customer) => <MobileDataCard key={customer.customer_id}><button className="w-full text-left" onClick={() => select(customer.customer_id)}><div className="flex justify-between gap-2"><span className="font-semibold text-blue-700">{customer.razon_social}</span><ChevronRight size={18} className="shrink-0 text-slate-400" /></div><CustomerMeta customer={customer} /><div className="my-3 flex flex-wrap items-center gap-2"><StateBadge institution={customer} /><span className="text-xs text-slate-500">{customer.plan?.proxima_revision_fecha ? institutionDueText(customer.preventivo_dias_restantes) : ""}</span></div><div className="grid grid-cols-2 gap-3"><MobileDataField label="Próxima revisión" value={institutionDate(customer.plan?.proxima_revision_fecha)} /><MobileDataField label="Frecuencia" value={institutionPeriod(customer.plan)} /><MobileDataField label="Equipos" value={customer.total_equipos || 0} />{customer.borrador_revision_id && <MobileDataField label="Revisión" value="En curso" />}</div></button></MobileDataCard>)}</MobileDataList>
        </> : <div className="rounded-xl border border-dashed p-10 text-center"><Building2 size={32} className="mx-auto mb-3 text-slate-400" /><h3 className="font-semibold text-slate-800">{all.length ? "No hay instituciones para estos filtros" : "Todavía no hay instituciones con mantenimiento preventivo"}</h3><p className="mt-2 text-sm text-slate-500">{all.length ? "Pruebe con otro nombre o quite los filtros." : canManage ? "Toque «Agregar institución» para elegir un cliente y armar su plan." : "Cuando alguien con permiso agregue una institución, va a aparecer acá."}</p></div>}
    </> : loading && !loaded ? <div role="status" className="py-8 text-sm text-slate-500">Cargando institución…</div>
      : !selected ? <>
        <button className="inline-flex items-center gap-2 text-sm font-medium text-blue-700 hover:underline" onClick={() => select("")}><ArrowLeft size={17} />Volver a instituciones</button>
        <ErrorNotice message={error ? "No se pudo verificar la institución. Reintente la carga." : "No se encontró la institución seleccionada."} onRetry={onReload} />
      </>
      : revisionId ? <RevisionEditor key={`${selectedId}:${revisionId}`} revisionId={revisionId} customer={selected} canManage={canManage} onBack={() => setParams({ revision_id: "" })} onRefresh={refresh} onStateChange={setEditorStatus} />
        : <>
          <button className="inline-flex items-center gap-2 text-sm font-medium text-blue-700 hover:underline disabled:opacity-50" disabled={busy} onClick={() => select("")}><ArrowLeft size={17} />Volver a instituciones</button>
          <CustomerCard customer={selected} />
          <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
            {plan ? <>
              <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0">
                  <div className="flex items-center gap-1 text-sm font-medium text-slate-500">Próxima revisión<HelpTip label="Ayuda: próxima revisión">Se calcula sola: la fecha de la última revisión finalizada más la frecuencia del plan. También se puede fijar a mano desde «Editar plan».</HelpTip></div>
                  <div className="mt-1 flex flex-wrap items-center gap-3"><span className="text-2xl font-semibold text-slate-900">{plan.proxima_revision_fecha ? institutionDate(plan.proxima_revision_fecha) : "Sin fecha"}</span><StateBadge institution={{ ...selected, plan, preventivo_estado: plan.preventivo_estado }} /></div>
                  {plan.proxima_revision_fecha && <div className="mt-1 text-sm text-slate-600">{institutionDueText(plan.preventivo_dias_restantes)}</div>}
                </div>
                {canManage && <div className="flex flex-col gap-2 sm:items-end">
                  <div className="flex items-center gap-1">
                    <button className={PRIMARY} disabled={busy || historyLoading} onClick={startRevision}><ClipboardList size={16} />{starting ? "Abriendo…" : draftId ? "Continuar revisión en curso" : "Registrar revisión"}</button>
                    <HelpTip label="Ayuda: registrar revisión">{draftId ? "Abre la revisión empezada para seguir cargando resultados o finalizarla." : "Arma la planilla de la próxima revisión con los equipos de la institución, para marcar el resultado de cada uno. Se puede ir completando de a poco; la fecha de la visita se pone cuando se hace."}</HelpTip>
                  </div>
                  <button className={SECONDARY} disabled={busy || historyLoading} onClick={() => setFormMode("edit")}><Pencil size={15} />Editar plan</button>
                </div>}
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-4 border-t pt-4 lg:grid-cols-4">
                <Info label="Frecuencia" help="Cada cuánto se le hace el mantenimiento a la institución.">{institutionPeriod(plan)}</Info>
                <Info label="Última revisión">{institutionDate(plan.ultima_revision_fecha)}</Info>
                <Info label="Aviso anticipado" help="Desde cuántos días antes del vencimiento la institución pasa a «Próximo» y entra en el aviso diario de mantenimientos que recibe jefatura.">{plural(Number(plan.aviso_anticipacion_dias || 0), "día", "días")} antes</Info>
                <Info label="Equipos" help="Equipos cargados a nombre del cliente en la pestaña Equipos. Son los que aparecen solos en cada revisión.">{selected.total_equipos || 0}</Info>
              </dl>
              {plan.observaciones && <p className="mt-4 whitespace-pre-wrap border-t pt-3 text-sm text-slate-600">{plan.observaciones}</p>}
              {draftId && <p className="mt-4 rounded-md bg-violet-50 p-3 text-sm text-violet-800">{draft?.fecha_programada ? `La revisión programada para el ${institutionDate(draft.fecha_programada)} está en curso.` : "Hay una revisión en curso."} Mientras no se finalice, la próxima revisión no se actualiza.</p>}
            </> : <div className="text-sm text-slate-500">Este cliente no tiene un plan de mantenimiento activo. {canManage && <button className="font-medium text-blue-700 underline" onClick={() => setFormMode("add")}>Armar el plan</button>}</div>}
          </section>
          <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-1 font-semibold text-slate-900">Historial de revisiones <span className="text-sm font-normal text-slate-500">({visibleHistory.length})</span>
                <HelpTip label="Ayuda: historial">Cada visita queda registrada acá. Ábrala para ver qué se encontró en cada equipo; las finalizadas se pueden corregir si hubo un error de carga.</HelpTip>
              </h3>
              <button className={SECONDARY} disabled={historyLoading || busy} onClick={loadHistory}>Actualizar</button>
            </div>
            <ErrorNotice message={historyError} onRetry={loadHistory} />
            {historyLoading && !visibleHistory.length ? <p role="status" className="py-4 text-sm text-slate-500">Cargando revisiones…</p>
              : !visibleHistory.length ? <p className="py-4 text-sm text-slate-500">Todavía no hay revisiones.{canManage && plan && " Cuando visite la institución, toque «Registrar revisión»."}</p>
                : <ul className="divide-y">{visibleHistory.map((revision) => <RevisionHistoryRow key={revision.id} revision={revision} canManage={canManage} busy={busy} onOpen={openRevision} />)}</ul>}
          </section>
          <PreventivoFollowupsPanel customerId={selectedId} canManage={canManage} />
        </>}
    {formMode && <InstitutionForm customers={items} initialCustomer={formMode === "edit" ? { ...selected, plan } : null} defaultCustomer={!plan ? selected : null} canOpenCustomers={canOpenCustomers} loading={loading} onReload={onReload} onClose={() => setFormMode(null)} onOpen={(id) => { setFormMode(null); select(id); }} onSaved={(id, isActive) => { setFormMode(null); select(isActive ? id : ""); setNotice(isActive ? "Plan de mantenimiento guardado." : "Mantenimiento desactivado: la institución salió de la lista."); if (String(id) === selectedId) loadHistory(); }} />}
  </div>;
}
