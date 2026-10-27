import { useEffect, useRef, useState } from "react";
import { getTechnicalIntervention, saveTechnicalIntervention, submitTechnicalIntervention, getTechnicalParts, getTechnicalWorks, requestTechnicalCatalogItem } from "../lib/api";
import { hoursTextFromMinutes, minutesFromHoursText } from "../lib/labor-hours";

export const TECHNICAL_STATUS_LABELS = {
  en_preparacion: "En preparación", listo_revision: "Listo para revisar",
  alta_pendiente: "Alta de catálogo pendiente", ampliacion_pendiente: "Ampliación pendiente", historico: "Carga anterior",
};

function prepareForm(value) {
  return { ...value, horas_mano_obra: hoursTextFromMinutes(value.minutos_estimados), items: value.items.map((item) => {
    const quantity = Math.max(Number(item.cantidad_prevista), Number(item.cantidad_realizada));
    return { ...item, cantidad_prevista: quantity, realizado: quantity > 0 && Number(item.cantidad_realizada) >= quantity };
  }) };
}

export function LaborHoursInput({ value, onChange, disabled, label = "Mano de obra (horas)" }) {
  return <label className="block text-sm font-medium">{label}
    <input aria-label={label} type="text" inputMode="decimal" className="block border rounded p-2 w-40 mt-1 font-normal" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} placeholder="Ej.: 1,5" />
  </label>;
}

export default function TechnicalInterventionEditor({ ingresoId, disabled = false, equipmentHint, onSaved, onDirtyChange, refreshKey }) {
  const [form, setForm] = useState(null);
  const [works, setWorks] = useState([]);
  const [parts, setParts] = useState([]);
  const [search, setSearch] = useState("");
  const [selectedWork, setSelectedWork] = useState("");
  const [selectedPart, setSelectedPart] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [request, setRequest] = useState({ tipo: "repuesto", nombre: "", cantidad: 1, observaciones: "" });
  const [showRequest, setShowRequest] = useState(false);
  const statusRef = useRef({ dirty, busy, ingresoId });
  const loadedIngresoRef = useRef(ingresoId);
  const loadSequence = useRef(0);
  statusRef.current = { dirty, busy, ingresoId };

  async function refreshData({ allowBusy = false } = {}) {
    if (statusRef.current.dirty || (statusRef.current.busy && !allowBusy)) return;
    const sequence = ++loadSequence.current;
    const [value, catalog] = await Promise.all([getTechnicalIntervention(ingresoId), getTechnicalWorks()]);
    if (sequence !== loadSequence.current || statusRef.current.ingresoId !== ingresoId ||
        statusRef.current.dirty || (statusRef.current.busy && !allowBusy)) return;
    setForm(prepareForm(value)); setWorks(catalog); setDirty(false);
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
  useEffect(() => {
    if (!dirty) return undefined;
    const listener = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", listener);
    return () => window.removeEventListener("beforeunload", listener);
  }, [dirty]);
  useEffect(() => {
    let alive = true;
    const timer = setTimeout(() => getTechnicalParts(ingresoId, search, equipmentHint)
      .then((rows) => { if (alive) setParts(rows); })
      .catch((e) => { if (alive) setError(e.message); }), 250);
    return () => { alive = false; clearTimeout(timer); };
  }, [ingresoId, search, equipmentHint]);

  function change(patch) { loadSequence.current += 1; statusRef.current.dirty = true; setForm((old) => ({ ...old, ...patch })); setDirty(true); setNotice(""); }
  function changeItem(index, patch) { change({ items: form.items.map((item, i) => i === index ? { ...item, ...patch } : item) }); }
  function changeQuantity(index, value) {
    const item = form.items[index];
    changeItem(index, { cantidad_prevista: value,
      realizado: item.realizado || (Number(value) > 0 && Number(item.cantidad_realizada) >= Number(value)) });
  }
  function add(kind, row) {
    if (!row) return;
    const existing = form.items.findIndex((item) => item.tipo === kind && Number(item[kind === "trabajo" ? "trabajo_id" : "repuesto_id"]) === Number(row.id));
    if (existing >= 0) {
      if (kind === "repuesto") changeItem(existing, { cantidad_prevista: Number(form.items[existing].cantidad_prevista) + 1 });
      return;
    }
    change({ items: [...form.items, { tipo: kind, trabajo_id: kind === "trabajo" ? row.id : null, repuesto_id: kind === "repuesto" ? row.id : null,
      descripcion: row.nombre, codigo: row.codigo, cantidad_prevista: 1, cantidad_realizada: 0, realizado: false, observaciones: "" }] });
  }
  async function persist() {
    const minutes = minutesFromHoursText(form.horas_mano_obra);
    if (minutes === null) throw new Error("Ingresá la mano de obra en horas, por ejemplo 1,5.");
    const payload = { revision: form.revision, diagnostico: form.diagnostico, minutos_estimados: minutes,
      sin_falla: form.sin_falla, observaciones: form.observaciones,
      items: form.items.map(({ id, tipo, trabajo_id, repuesto_id, cantidad_prevista, cantidad_realizada, realizado, observaciones }) =>
        ({ id, tipo, trabajo_id, repuesto_id, cantidad_prevista,
          cantidad_realizada: realizado ? cantidad_prevista : Math.min(Number(cantidad_realizada), Number(cantidad_prevista)), observaciones })) };
    const value = await saveTechnicalIntervention(ingresoId, payload);
    setForm(prepareForm(value)); statusRef.current.dirty = false; setDirty(false); await onSaved?.(); return value;
  }
  async function run(action) {
    loadSequence.current += 1; statusRef.current.busy = true; setBusy(true); setError(""); setNotice("");
    try { await action(); } catch (e) { setError(`${e.message}${e.status === 409 ? " Guardá una copia de tus cambios y recargá la ficha para comparar." : ""}`); }
    finally { statusRef.current.busy = false; setBusy(false); }
  }

  if (!form) return <div className="border rounded p-4 mt-4" role="status">{error || "Cargando intervención técnica..."}</div>;
  const locked = disabled || busy;
  const alreadySent = !dirty && form.submitted_revision != null && form.submitted_revision === form.scope_revision;
  const selectedPartInfo = parts.find((row) => String(row.id) === String(selectedPart));
  const indexedItems = form.items.map((item, index) => ({ item, index }));
  const workItems = indexedItems.filter(({ item }) => item.tipo === "trabajo");
  const partItems = indexedItems.filter(({ item }) => item.tipo === "repuesto");
  const pendingRequests = form.solicitudes.filter((row) => row.estado === "pendiente");
  return <section className="min-w-0 max-w-full border rounded-lg p-4 mt-4 space-y-4" aria-label="Intervención técnica">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="font-semibold text-lg">Diagnóstico, trabajos y repuestos</h2>
      <span className="text-sm rounded bg-slate-100 px-3 py-1">{dirty ? "Cambios sin guardar" : TECHNICAL_STATUS_LABELS[form.estado_revision]}</span>
    </div>
    {error && <div role="alert" className="rounded bg-red-50 p-3 text-red-800">{error}</div>}
    {notice && <div role="status" className="rounded bg-green-50 p-3 text-green-800">{notice}</div>}
    {pendingRequests.length > 0 && <p role="status" className="rounded bg-amber-50 p-3 text-amber-900">Hay {pendingRequests.length === 1 ? "una solicitud de alta pendiente" : `${pendingRequests.length} solicitudes de alta pendientes`}. Administración debe resolverlas antes de enviar a presupuestar.</p>}
    <label className="block font-medium">Diagnóstico
      <textarea className="block w-full border rounded p-2 min-h-[140px] mt-1 font-normal" value={form.diagnostico} disabled={locked} onChange={(e) => change({ diagnostico: e.target.value })} placeholder="Describí la falla encontrada y el diagnóstico técnico." />
    </label>
    {form.trabajos_historicos && <details className="rounded bg-slate-50 p-3"><summary className="cursor-pointer text-sm font-medium">Trabajos registrados anteriormente</summary><p className="whitespace-pre-wrap text-sm mt-2">{form.trabajos_historicos}</p></details>}
    <div className="grid gap-4 md:grid-cols-2">
      <div><label htmlFor={`work-${ingresoId}`} className="block text-sm font-medium mb-1">Trabajo del catálogo</label>
        <div className="flex gap-2"><select id={`work-${ingresoId}`} className="border rounded p-2 w-full min-w-0" disabled={locked} value={selectedWork} onChange={(e) => setSelectedWork(e.target.value)}>
          <option value="">Seleccionar trabajo</option>{works.map((row) => <option key={row.id} value={row.id}>{row.nombre}</option>)}
        </select><button type="button" className="border rounded px-3" disabled={locked || !selectedWork} onClick={() => { add("trabajo", works.find((row) => Number(row.id) === Number(selectedWork))); setSelectedWork(""); }}>Agregar</button></div>
      </div>
      <div><label htmlFor={`part-search-${ingresoId}`} className="block text-sm font-medium mb-1">Repuesto del catálogo</label>
        <input id={`part-search-${ingresoId}`} className="border rounded p-2 w-full mb-2" value={search} disabled={locked} onChange={(e) => { setSearch(e.target.value); setSelectedPart(""); setParts([]); }} placeholder="Buscar por código o nombre" />
        <div className="flex gap-2"><select aria-label="Repuesto encontrado" className="border rounded p-2 w-full min-w-0" disabled={locked} value={selectedPart} onChange={(e) => setSelectedPart(e.target.value)}>
          <option value="">Seleccionar repuesto</option>{parts.map((row) => <option key={row.id} value={row.id}>{row.codigo} · {row.nombre}{row.equipos_asociados?.length ? ` — Equipos: ${row.equipos_asociados.join("; ")}` : ""}</option>)}
        </select><button type="button" className="border rounded px-3" disabled={locked || !selectedPart} onClick={() => { add("repuesto", parts.find((row) => Number(row.id) === Number(selectedPart))); setSelectedPart(""); }}>Agregar</button></div>
        {selectedPartInfo && <div className="mt-2 text-sm text-slate-600" role="status" aria-label="Equipos asociados al repuesto seleccionado">
          {selectedPartInfo.equipos_asociados?.length ? <><p className="font-medium">Equipos asociados</p><ul className="list-disc ml-5 break-words">{selectedPartInfo.equipos_asociados.map((equipment, index) => <li key={`${equipment}-${index}`}>{equipment}</li>)}</ul></> : <p>Sin equipos asociados configurados.</p>}
        </div>}
      </div>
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
          <thead><tr className="text-left text-slate-600"><th className="px-3 py-2 font-medium">Repuesto</th><th className="w-24 px-3 py-2 text-right font-medium">Cantidad</th><th className="w-20 px-3 py-2"><span className="sr-only">Acciones</span></th></tr></thead>
          <tbody>{partItems.map(({ item, index }) => <tr className="border-t align-top" key={item.id || `new-${index}`}>
            <td className="break-words p-3"><span className="block text-xs text-slate-500">{item.codigo}</span>{item.descripcion}
              <label className="mt-2 flex items-center gap-2 text-slate-600"><input aria-label={`Instalado: ${item.descripcion}`} type="checkbox" disabled={locked} checked={item.realizado} onChange={(e) => changeItem(index, { realizado: e.target.checked, cantidad_realizada: 0 })} />Instalado</label>
              {!item.realizado && Number(item.cantidad_realizada) > 0 && <span className="mt-1 block text-xs text-slate-500">En curso</span>}
            </td>
            <td className="p-3"><input aria-label={`Cantidad: ${item.descripcion}`} className="w-full rounded border p-2 text-right" disabled={locked} type="number" min="0.01" step="0.01" value={item.cantidad_prevista} onChange={(e) => changeQuantity(index, e.target.value)} /></td>
            <td className="p-3"><button type="button" className="text-red-700 underline" aria-label={`Quitar repuesto: ${item.descripcion}`} disabled={locked} onClick={() => change({ items: form.items.filter((_, i) => i !== index) })}>Quitar</button></td>
          </tr>)}</tbody>
        </table> : <p className="p-3 text-sm text-slate-500">Agregá los repuestos que requiere la reparación.</p>}
      </section>
    </div>
    <LaborHoursInput value={form.horas_mano_obra} disabled={locked} onChange={(value) => change({ horas_mano_obra: value })} />
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={locked} checked={form.sin_falla} onChange={(e) => change({ sin_falla: e.target.checked })} />No se encontró falla</label>
    <label className="block text-sm font-medium">Observaciones generales<textarea className="block mt-1 w-full border rounded p-2 font-normal" disabled={locked} value={form.observaciones} onChange={(e) => change({ observaciones: e.target.value })} /></label>
    <div className="flex flex-wrap gap-2 items-center">
      <button type="button" disabled={locked || !dirty} className="border rounded px-4 py-2 disabled:opacity-50" onClick={() => run(async () => { await persist(); setNotice("Cambios guardados."); })}>Guardar cambios</button>
      <button type="button" disabled={locked || alreadySent || pendingRequests.length > 0} className="rounded bg-blue-700 text-white px-4 py-2 disabled:bg-slate-200 disabled:text-slate-500 disabled:cursor-not-allowed" onClick={() => run(async () => { const saved = dirty || !form.revision ? await persist() : form; const sent = await submitTechnicalIntervention(ingresoId, saved.revision); setForm(prepareForm(sent)); await onSaved?.(); setNotice("Carga enviada para revisión del presupuesto."); })}>{busy ? "Guardando..." : alreadySent ? "Enviado a presupuestar" : "Enviar a presupuestar"}</button>
      <button type="button" disabled={locked} className="text-blue-700 underline p-2" onClick={() => setShowRequest((value) => !value)}>Solicitar alta de trabajo o repuesto</button>
      <button type="button" disabled={busy || dirty} className="border rounded px-4 py-2 disabled:opacity-50" title={dirty ? "Guardá los cambios antes de actualizar la carga." : undefined} onClick={() => run(async () => { await refreshData({ allowBusy: true }); await onSaved?.(); setNotice("Carga actualizada."); })}>Actualizar carga</button>
    </div>
    {showRequest && <form className="rounded bg-slate-50 border p-3 grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => { if (dirty || !form.revision) await persist(); await requestTechnicalCatalogItem({ ...request, ingreso_id: ingresoId }); setForm(prepareForm(await getTechnicalIntervention(ingresoId))); await onSaved?.(); setRequest({ tipo: "repuesto", nombre: "", cantidad: 1, observaciones: "" }); setShowRequest(false); setNotice("Solicitud de alta enviada a administración."); }); }}>
      <label className="text-sm">Tipo<select className="block border rounded p-2 w-full" disabled={locked} value={request.tipo} onChange={(e) => setRequest({ ...request, tipo: e.target.value, cantidad: 1 })}><option value="repuesto">Repuesto</option><option value="trabajo">Trabajo</option></select></label>
      {request.tipo === "repuesto" && <label className="text-sm">Cantidad<input className="block border rounded p-2 w-full" disabled={locked} type="number" min="0.01" step="0.01" value={request.cantidad} onChange={(e) => setRequest({ ...request, cantidad: e.target.value })} /></label>}
      <label className="text-sm">Nombre solicitado<input required className="block border rounded p-2 w-full" disabled={locked} value={request.nombre} onChange={(e) => setRequest({ ...request, nombre: e.target.value })} /></label>
      <label className="text-sm">Descripción técnica<input className="block border rounded p-2 w-full" disabled={locked} value={request.observaciones} onChange={(e) => setRequest({ ...request, observaciones: e.target.value })} /></label>
      <button type="submit" className="rounded bg-slate-700 text-white px-4 py-2" disabled={locked}>Enviar solicitud</button>
    </form>}
    {form.solicitudes.length > 0 && <div className="text-sm space-y-2"><h3 className="font-medium">Solicitudes de catálogo</h3>{form.solicitudes.map((row) => <p key={row.id}>{row.nombre} · {row.estado}{row.respuesta ? ` · ${row.respuesta}` : ""}</p>)}</div>}
  </section>;
}
