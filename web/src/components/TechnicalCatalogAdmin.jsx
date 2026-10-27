import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { can, PERMISSION_CODES } from "../lib/permissions";
import { getTechnicalRates, saveTechnicalRates, getTechnicalWorks, createTechnicalWork, patchTechnicalWork, getTechnicalCatalogRequests, resolveTechnicalCatalogRequest, getTechnicalParts } from "../lib/api";

const newRate = { tipo_equipo: "", marca: "", primera_hora: "", hora_adicional: "", hora_desde_septima: "" };
const editableRate = (row) => ({ ...row, marca: row.marca || "", hora_desde_septima: row.hora_desde_septima ?? row.hora_adicional });

export default function TechnicalCatalogAdmin({ onUpdated }) {
  const { user } = useAuth();
  const location = useLocation();
  const allowed = can(user, PERMISSION_CODES.ACTION_PRESUPUESTO_MANAGE);
  const [open, setOpen] = useState(false);
  const [data, setData] = useState(null);
  const [works, setWorks] = useState([]);
  const [requests, setRequests] = useState([]);
  const [rate, setRate] = useState(newRate);
  const [diagnostic, setDiagnostic] = useState("");
  const [fixedPrice, setFixedPrice] = useState({ trabajo_id: "", precio_final: "" });
  const [newWork, setNewWork] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [resolution, setResolution] = useState(null);
  const [search, setSearch] = useState("");
  const [options, setOptions] = useState([]);
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState("");
  const [requestsLoading, setRequestsLoading] = useState(false);
  const [requestsLoaded, setRequestsLoaded] = useState(false);
  const requestSequence = useRef(0);
  const handledRequest = useRef(null);
  const requestsSection = useRef(null);
  const resolutionForm = useRef(null);
  const pendingRequests = requests.filter((row) => row.estado === "pendiente");
  const linkedRequestId = new URLSearchParams(location.search).get("solicitud_catalogo");

  const refreshRequests = useCallback(async () => {
    const sequence = ++requestSequence.current;
    setRequestsLoading(true);
    try {
      const rows = await getTechnicalCatalogRequests();
      if (sequence === requestSequence.current) { setRequests(rows); setRequestsLoaded(true); }
      return rows;
    } finally {
      if (sequence === requestSequence.current) setRequestsLoading(false);
    }
  }, []);

  async function load() {
    const [rates, catalog] = await Promise.all([getTechnicalRates(), getTechnicalWorks(true), refreshRequests()]);
    setData(rates); setDiagnostic(rates.configuracion?.diagnostico_limpieza ?? ""); setWorks(catalog);
  }
  useEffect(() => {
    if (!allowed) return undefined;
    let alive = true;
    const refresh = () => refreshRequests().catch((e) => { if (alive) setError(e.message); });
    refresh();
    window.addEventListener("focus", refresh);
    return () => { alive = false; requestSequence.current += 1; window.removeEventListener("focus", refresh); };
  }, [allowed, refreshRequests]);
  useEffect(() => { if (allowed && open) load().catch((e) => setError(e.message)); }, [allowed, open]);
  useEffect(() => {
    if (!allowed || !linkedRequestId) { handledRequest.current = null; return; }
    setOpen(true);
    if (handledRequest.current === linkedRequestId) return undefined;
    let alive = true;
    refreshRequests().then((rows) => {
      if (!alive) return;
      const row = rows.find((item) => String(item.id) === linkedRequestId);
      handledRequest.current = linkedRequestId;
      if (row?.estado === "pendiente") {
        setResolution(row); setTarget(""); setSearch(row.nombre); setReason("");
      } else {
        setResolution(null);
        setNotice(row ? `La solicitud «${row.nombre}» ya fue ${row.estado}.` : "La solicitud indicada no está disponible en esta lista.");
      }
    }).catch((e) => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [allowed, linkedRequestId, refreshRequests]);
  useEffect(() => {
    if (!open || !data || (!resolution && !linkedRequestId)) return undefined;
    const frame = window.requestAnimationFrame(() => (resolutionForm.current || requestsSection.current)?.scrollIntoView({ block: "center", behavior: "smooth" }));
    return () => window.cancelAnimationFrame(frame);
  }, [open, Boolean(data), resolution?.id, linkedRequestId]);
  useEffect(() => {
    if (!resolution) return undefined;
    if (resolution.tipo === "trabajo") {
      setOptions(works.filter((row) => row.activo));
      return undefined;
    }
    let alive = true;
    const timer = setTimeout(() => {
      getTechnicalParts(resolution.ingreso_id, search).then((rows) => { if (alive) setOptions(rows); }).catch((e) => { if (alive) setError(e.message); });
    }, 200);
    return () => { alive = false; clearTimeout(timer); };
  }, [resolution, search, works]);
  async function run(task) { setBusy(true); setError(""); setNotice(""); try { await task(); await load(); } catch (e) { setError(e.message); } finally { setBusy(false); } }
  async function resolve(data) {
    const ingresoId = resolution.ingreso_id;
    await resolveTechnicalCatalogRequest(resolution.id, { ...data, respuesta: reason });
    setResolution(null);
    setNotice(data.estado === "rechazada" ? "Solicitud rechazada. El técnico puede consultar el motivo en la ficha." : "Solicitud aprobada y agregada a la orden. El técnico ya puede actualizar su carga.");
    await onUpdated?.(ingresoId);
  }
  if (!allowed) return null;
  return <details className="border rounded-lg bg-white my-4" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
    <summary className="p-3 cursor-pointer font-medium">Trabajos, tarifas y solicitudes de alta{requestsLoaded && <span className={`ml-3 inline-block rounded px-2 py-1 text-sm ${pendingRequests.length ? "bg-amber-100 text-amber-900" : "bg-slate-100 text-slate-600"}`}>{pendingRequests.length} pendientes</span>}</summary>
    <div className="px-4 pb-4 space-y-5">
      {error && <p role="alert" className="bg-red-50 text-red-800 rounded p-3">{error}</p>}
      {notice && <p role="status" className="bg-green-50 text-green-800 rounded p-3">{notice}</p>}
      {!data ? <p>Cargando configuración...</p> : <>
        <section id="solicitudes-catalogo" ref={requestsSection} aria-label="Solicitudes de alta de catálogo">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-2"><h3 className="font-semibold">Solicitudes pendientes ({pendingRequests.length})</h3><button type="button" disabled={busy || requestsLoading} className="border rounded px-3 py-2 disabled:opacity-50" onClick={() => { setError(""); refreshRequests().catch((e) => setError(e.message)); }}>{requestsLoading ? "Actualizando solicitudes..." : "Recargar solicitudes"}</button></div>
          <p className="text-sm mb-2">Podés crear un trabajo desde la solicitud o vincular uno existente. Para un repuesto nuevo, <a className="text-blue-700 underline" href="/catalogo/repuestos" target="_blank" rel="noreferrer">abrí el catálogo de repuestos</a>, crealo y luego vinculalo.</p>
          {!pendingRequests.length && <p className="text-sm text-slate-600">No hay solicitudes de alta pendientes.</p>}
          <ul className="text-sm space-y-2">{pendingRequests.map((row) => <li key={row.id} className="border rounded p-3 flex flex-wrap justify-between gap-2"><span><Link className="text-blue-700 underline" to={`/ingresos/${row.ingreso_id}?tab=diagnostico`}>OS {String(row.ingreso_id).padStart(5, "0")}</Link> · {row.tipo}: {row.nombre}{row.tipo === "repuesto" && Number(row.cantidad) > 1 && ` · cantidad ${row.cantidad}`}{row.solicitante_nombre && <span className="block text-slate-600">Solicitante: {row.solicitante_nombre}</span>}{row.observaciones && <span className="block text-slate-600">{row.observaciones}</span>}</span><button type="button" disabled={busy} className="text-blue-700 underline" onClick={() => { setResolution(row); setTarget(""); setSearch(row.nombre); setReason(""); setNotice(""); }}>Resolver solicitud</button></li>)}</ul>
          {resolution && <form ref={resolutionForm} className="mt-3 rounded border border-blue-200 bg-blue-50 p-3 space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => resolve({ estado: "aprobada", catalog_id: Number(target) })); }}>
            <p className="font-medium">Resolver «{resolution.nombre}» · <Link className="text-blue-700 underline" to={`/ingresos/${resolution.ingreso_id}?tab=diagnostico`}>OS {String(resolution.ingreso_id).padStart(5, "0")}</Link></p>
            {resolution.tipo === "trabajo" && <button type="button" disabled={busy} className="bg-blue-700 text-white rounded px-3 py-2 disabled:opacity-50" onClick={() => run(() => resolve({ estado: "aprobada", crear_trabajo: true }))}>Crear trabajo y agregar a la orden</button>}
            <p className="text-sm">O vinculá un artículo activo del catálogo:</p>
            {resolution.tipo === "repuesto" && <input aria-label="Buscar artículo para vincular" className="border rounded p-2 w-full" value={search} onChange={(e) => { setSearch(e.target.value); setTarget(""); setOptions([]); }} disabled={busy} />}
            <select required aria-label="Artículo aprobado" className="border rounded p-2 w-full" value={target} onChange={(e) => setTarget(e.target.value)} disabled={busy}><option value="">Seleccionar artículo existente</option>{options.map((row) => <option key={row.id} value={row.id}>{row.codigo ? `${row.codigo} · ` : ""}{row.nombre}</option>)}</select>
            <input aria-label="Respuesta a la solicitud" className="border rounded p-2 w-full" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Respuesta o motivo del rechazo" disabled={busy} />
            <div className="flex flex-wrap gap-3"><button disabled={busy || !target} className="bg-blue-700 text-white rounded px-3 py-2">Aprobar y agregar a la orden</button><button type="button" disabled={busy || !reason.trim()} className="text-red-700 underline" onClick={() => run(() => resolve({ estado: "rechazada" }))}>Rechazar con motivo</button><button type="button" disabled={busy} className="underline" onClick={() => setResolution(null)}>Cancelar</button></div>
          </form>}
        </section>
        <section><h3 className="font-semibold mb-2">Tarifas por tipo de equipo</h3><p className="text-sm text-slate-600 mb-3">Importes netos en pesos. Mínimo de una hora; luego se aplica la fracción proporcional del tramo correspondiente. Una tarifa por marca tiene prioridad sobre el tipo de equipo.</p>
          <form className="flex flex-wrap gap-3 items-end" onSubmit={(e) => { e.preventDefault(); run(() => saveTechnicalRates(rate)); }}>
            <label className="text-sm">Tipo de equipo<input required list="technical-equipment-types" className="block border rounded p-2" value={rate.tipo_equipo} onChange={(e) => { const match = data.tarifas.find((row) => row.tipo_equipo === e.target.value.toLowerCase()); setRate(match ? editableRate(match) : { ...rate, tipo_equipo: e.target.value }); }} />
              <datalist id="technical-equipment-types">{data.tipos_equipo.map((row) => <option key={row.nombre} value={row.nombre} />)}</datalist></label>
            <label className="text-sm">Marca (opcional)<input className="block border rounded p-2 w-36" value={rate.marca} onChange={(e) => setRate({ ...rate, marca: e.target.value })} placeholder="Ej.: Inogen" /></label>
            <label className="text-sm">Primera hora<input required type="number" step="0.01" min="0" className="block border rounded p-2 w-36" value={rate.primera_hora} onChange={(e) => setRate({ ...rate, primera_hora: e.target.value })} /></label>
            <label className="text-sm">De la 2.ª a la 6.ª hora<input required type="number" step="0.01" min="0" className="block border rounded p-2 w-36" value={rate.hora_adicional} onChange={(e) => setRate({ ...rate, hora_adicional: e.target.value })} /></label>
            <label className="text-sm">Desde la 7.ª hora<input required type="number" step="0.01" min="0" className="block border rounded p-2 w-36" value={rate.hora_desde_septima} onChange={(e) => setRate({ ...rate, hora_desde_septima: e.target.value })} /></label>
            <button disabled={busy} className="border rounded px-3 py-2">Guardar tarifa</button>
          </form>
          <ul className="text-sm space-y-1 mt-3">{data.tarifas.map((row) => <li key={row.tipo_equipo}><button type="button" className="text-blue-700 underline text-left" onClick={() => setRate(editableRate(row))}>{row.tipo_equipo}{row.marca ? ` (marca: ${row.marca})` : ""}</button>: primera hora $ {row.primera_hora}; de la 2.ª a la 6.ª $ {row.hora_adicional}; desde la 7.ª $ {row.hora_desde_septima ?? row.hora_adicional}</li>)}</ul>
        </section>
        <section><h3 className="font-semibold mb-2">Precios finales por reparación</h3>
          <p className="text-sm text-slate-600 mb-3">Cubren todos los repuestos y la mano de obra de la orden. Se cobran una sola vez por reparación, sin sumar las horas. Dejá el importe vacío para retirar el precio fijo de un trabajo.</p>
          <form className="flex flex-wrap gap-3 items-end" onSubmit={(e) => { e.preventDefault(); run(() => saveTechnicalRates(fixedPrice)); }}>
            <label className="text-sm">Trabajo<select required className="block border rounded p-2" value={fixedPrice.trabajo_id} onChange={(e) => { const row = data.precios_finales.find((work) => String(work.id) === e.target.value); setFixedPrice({ trabajo_id: e.target.value, precio_final: row?.precio_final ?? "" }); }}><option value="">Seleccionar trabajo</option>{data.precios_finales.map((row) => <option key={row.id} value={row.id}>{row.nombre}{!row.activo ? " (inactivo)" : ""}</option>)}</select></label>
            <label className="text-sm">Precio final<input type="number" step="0.01" min="0" className="block border rounded p-2 w-40" value={fixedPrice.precio_final} onChange={(e) => setFixedPrice({ ...fixedPrice, precio_final: e.target.value })} /></label>
            <button disabled={busy} className="border rounded px-3 py-2">Guardar precio final</button>
          </form>
          <ul className="text-sm mt-3 space-y-1">{data.precios_finales.filter((row) => row.precio_final != null).map((row) => <li key={row.id}>{row.nombre}: $ {row.precio_final}</li>)}</ul>
        </section>
        <form className="flex flex-wrap gap-3 items-end" onSubmit={(e) => { e.preventDefault(); run(() => saveTechnicalRates({ diagnostico_limpieza: diagnostic })); }}>
          <label className="text-sm">Diagnóstico y limpieza sin falla · tarifa general<input required type="number" min="0" step="0.01" className="block border rounded p-2 w-40" value={diagnostic} onChange={(e) => setDiagnostic(e.target.value)} /></label>
          <button disabled={busy} className="border rounded px-3 py-2">Guardar tarifa general</button>
        </form>
        <section><h3 className="font-semibold mb-2">Catálogo de trabajos</h3>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => { await createTechnicalWork(newWork); setNewWork(""); }); }}><input required className="border rounded p-2 grow min-w-0" aria-label="Nombre del nuevo trabajo" value={newWork} onChange={(e) => setNewWork(e.target.value)} placeholder="Nombre del trabajo" /><button disabled={busy} className="border rounded px-3">Crear trabajo</button></form>
          <ul className="text-sm mt-3 space-y-2">{works.map((row) => <li key={row.id} className="flex items-center justify-between gap-3"><span>{row.nombre}{!row.activo && " (inactivo)"}</span><button type="button" disabled={busy} className="text-blue-700 underline" onClick={() => run(() => patchTechnicalWork(row.id, { activo: !row.activo }))}>{row.activo ? "Desactivar" : "Activar"}</button></li>)}</ul>
        </section>
      </>}
    </div>
  </details>;
}
