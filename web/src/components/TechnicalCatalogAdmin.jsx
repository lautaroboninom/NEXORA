import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { normalizeRole } from "../lib/authz";
import { can, PERMISSION_CODES } from "../lib/permissions";
import { getTechnicalRates, saveTechnicalRates, getTechnicalWorks, createTechnicalWork, patchTechnicalWork, getTechnicalCatalogRequests, resolveTechnicalCatalogRequest, getTechnicalParts } from "../lib/api";
import { filtrarRepuestos } from "../lib/repuestos-filtro";
import RepuestoCreateModal from "./RepuestoCreateModal";
import ComboInput from "./ComboInput";
import VarianteInput from "./VarianteInput";
import { cantidadSolicitada, esPorLargo, mostrarCantidadSolicitada, pasoDeCarga, solicitudCompatible, unidadDeCarga } from "../lib/repuestos-unidades";

// El código provisional de un repuesto es el subrubro (4 dígitos) más un número (3 dígitos).
const SUBRUBRO_CODE = /^(\d{4})\d{3}$/;
const USED_PART = /\busad[oa]s?\b/i;
// Filas que se dibujan a la vez en la lista de repuestos; el filtro trabaja sobre todas.
const PART_ROWS_SHOWN = 200;
const byName = (a, b) => String(a.nombre || "").localeCompare(String(b.nombre || ""), "es", { sensitivity: "base", numeric: true })
  || String(a.codigo || "").localeCompare(String(b.codigo || ""));

// Alcances de una tarifa, de menor a mayor prioridad: tipo de equipo, marca (en todos sus
// tipos o en uno), modelo y variante del modelo. Al presupuestar gana la más específica.
const newRate = { id: null, nivel: "tipo", tipo_equipo: "", marca: "", todos_los_tipos: true, modelo_id: "", variante: "",
  primera_hora: "", hora_adicional: "", hora_desde_septima: "" };
const editableRate = (row) => ({ ...newRate, ...row, nivel: row.modelo_id ? "modelo" : row.marca ? "marca" : "tipo",
  tipo_equipo: row.tipo_equipo || "", marca: row.marca || "", todos_los_tipos: Boolean(row.marca && !row.tipo_equipo),
  modelo_id: row.modelo_id ?? "", variante: row.variante || "", hora_desde_septima: row.hora_desde_septima ?? row.hora_adicional });

function ratePayload(rate) {
  const base = { id: rate.id || null, primera_hora: rate.primera_hora, hora_adicional: rate.hora_adicional, hora_desde_septima: rate.hora_desde_septima };
  if (rate.nivel === "modelo") return { ...base, modelo_id: rate.modelo_id, variante: rate.variante };
  if (rate.nivel === "marca") return { ...base, marca: rate.marca, todos_los_tipos: rate.todos_los_tipos, tipo_equipo: rate.todos_los_tipos ? "" : rate.tipo_equipo };
  return { ...base, tipo_equipo: rate.tipo_equipo };
}

export default function TechnicalCatalogAdmin({ onUpdated }) {
  const { user } = useAuth();
  const location = useLocation();
  const allowed = can(user, PERMISSION_CODES.ACTION_PRESUPUESTO_MANAGE);
  // Las mismas condiciones con las que el servidor deja dar de alta un repuesto.
  const canCreatePart = can(user, PERMISSION_CODES.ACTION_SPARE_PARTS_MANAGE) && can(user, PERMISSION_CODES.ACTION_SPARE_PARTS_CREATE)
    && ["jefe", "jefe_veedor", "jefe_suplente"].includes(normalizeRole(user?.rol));
  const canEditPartCost = canCreatePart && can(user, PERMISSION_CODES.ACTION_SPARE_PARTS_VIEW_COSTS);
  const [open, setOpen] = useState(false);
  const [data, setData] = useState(null);
  const [works, setWorks] = useState([]);
  const [requests, setRequests] = useState([]);
  const [rate, setRate] = useState(newRate);
  const [diagnostic, setDiagnostic] = useState("");
  const [workPrice, setWorkPrice] = useState({ trabajo_id: "", precio: "" });
  const [newWork, setNewWork] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [resolution, setResolution] = useState(null);
  const [search, setSearch] = useState("");
  const [options, setOptions] = useState([]);
  // Catálogo completo de repuestos activos, cargado una vez por solicitud y filtrado en pantalla.
  const [parts, setParts] = useState({ loading: false, error: "", rows: [] });
  const [creatingPart, setCreatingPart] = useState(false);
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  // Cantidad que la solicitud agrega a la orden, en la unidad de carga del repuesto elegido.
  const [quantity, setQuantity] = useState("");
  const [workName, setWorkName] = useState("");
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
        setResolution(row); setTarget(""); setSearch(""); setWorkName(row.nombre); setReason("");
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
    if (resolution?.tipo === "trabajo") setOptions(works.filter((row) => row.activo));
  }, [resolution, works]);
  const partsRequestId = resolution?.tipo === "repuesto" ? resolution.id : null;
  const partsIngresoId = resolution?.ingreso_id;
  useEffect(() => {
    if (!partsRequestId) return undefined;
    let alive = true;
    setParts({ loading: true, error: "", rows: [] });
    getTechnicalParts(partsIngresoId, "", { todos: true })
      .then((rows) => { if (alive) setParts({ loading: false, error: "", rows: [...(rows || [])].sort(byName) }); })
      .catch((e) => { if (alive) setParts({ loading: false, error: e.message || "No se pudieron cargar los repuestos.", rows: [] }); });
    return () => { alive = false; };
  }, [partsRequestId, partsIngresoId]);
  const filteredParts = useMemo(() => filtrarRepuestos(parts.rows, search), [parts.rows, search]);
  // Subrubro sugerido para el alta: el de un repuesto parecido al nombre de la solicitud.
  const suggestedFrom = useMemo(() => (resolution?.tipo === "repuesto"
    ? filtrarRepuestos(parts.rows, resolution.nombre).rows.find((row) => SUBRUBRO_CODE.test(row.codigo || "")) || null
    : null), [parts.rows, resolution]);
  async function run(task) { setBusy(true); setError(""); setNotice(""); try { await task(); await load(); } catch (e) { setError(e.message); } finally { setBusy(false); } }
  async function resolve(data, message) {
    const ingresoId = resolution.ingreso_id;
    await resolveTechnicalCatalogRequest(resolution.id, data);
    setResolution(null);
    setNotice(message || (data.estado === "rechazada" ? "Solicitud rechazada. El técnico puede consultar el motivo en la ficha." : "Solicitud aprobada y agregada a la orden. El técnico ya puede actualizar su carga."));
    await onUpdated?.(ingresoId);
  }
  const partLabel = (part) => `${part.codigo ? `${part.codigo} · ` : ""}${part.nombre}`;
  async function linkPart(part, message) {
    setCreatingPart(false);
    // El repuesto ya existe: si falla la vinculación, queda elegido para reintentar con «Vincular».
    setParts((current) => current.rows.some((row) => row.id === part.id) ? current : { ...current, rows: [...current.rows, part].sort(byName) });
    setSearch(part.codigo || part.nombre); setTarget(String(part.id));
    await run(() => resolve({ estado: "aprobada", catalog_id: part.id }, message));
  }
  const selectedPart = resolution?.tipo === "repuesto" && target ? parts.rows.find((row) => String(row.id) === target) : null;
  // Si la solicitud mide lo mismo que el repuesto elegido, su cantidad se propone tal cual; si
  // no (unidades contra un repuesto que se mide por largo, o al revés), hay que indicarla.
  const needsQuantity = Boolean(selectedPart) && !solicitudCompatible(resolution?.unidad, selectedPart.unidad_medida);
  useEffect(() => {
    if (!selectedPart || !resolution) { setQuantity(""); return; }
    setQuantity(solicitudCompatible(resolution.unidad, selectedPart.unidad_medida) ? String(Number(resolution.cantidad)) : "");
  }, [resolution?.id, selectedPart?.id, selectedPart?.unidad_medida]);
  const quantityPayload = selectedPart && quantity !== "" ? { cantidad: quantity, unidad: unidadDeCarga(selectedPart.unidad_medida) } : {};
  const shownParts = filteredParts.rows.slice(0, PART_ROWS_SHOWN);
  const usedRequest = USED_PART.test(resolution?.nombre || "");
  const createsPart = resolution?.tipo === "repuesto" && canCreatePart;
  if (!allowed) return null;
  return <details className="border rounded-lg bg-white my-4" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
    <summary className="p-3 cursor-pointer font-medium">Trabajos, tarifas y solicitudes de alta{requestsLoaded && <span className={`ml-3 inline-block rounded px-2 py-1 text-sm ${pendingRequests.length ? "bg-amber-100 text-amber-900" : "bg-slate-100 text-slate-600"}`}>{pendingRequests.length} pendientes</span>}</summary>
    <div className="px-4 pb-4 space-y-5">
      {error && <p role="alert" className="bg-red-50 text-red-800 rounded p-3">{error}</p>}
      {notice && <p role="status" className="bg-green-50 text-green-800 rounded p-3">{notice}</p>}
      {!data ? <p>Cargando configuración...</p> : <>
        <section id="solicitudes-catalogo" ref={requestsSection} aria-label="Solicitudes de alta de catálogo">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-2"><h3 className="font-semibold">Solicitudes pendientes ({pendingRequests.length})</h3><button type="button" disabled={busy || requestsLoading} className="border rounded px-3 py-2 disabled:opacity-50" onClick={() => { setError(""); refreshRequests().catch((e) => setError(e.message)); }}>{requestsLoading ? "Actualizando solicitudes..." : "Recargar solicitudes"}</button></div>
          {canCreatePart
            ? <p className="text-sm mb-2">Podés vincular un trabajo o repuesto que ya existe, o crearlo desde la misma solicitud.</p>
            : <p className="text-sm mb-2">Podés crear un trabajo desde la solicitud o vincular uno existente. Para un repuesto nuevo, <a className="text-blue-700 underline" href="/catalogo/repuestos" target="_blank" rel="noreferrer">abrí el catálogo de repuestos</a>, crealo y luego vinculalo.</p>}
          {!pendingRequests.length && <p className="text-sm text-slate-600">No hay solicitudes de alta pendientes.</p>}
          <ul className="text-sm space-y-2">{pendingRequests.map((row) => <li key={row.id} className="border rounded p-3 flex flex-wrap justify-between gap-2"><span><Link className="text-blue-700 underline" to={`/ingresos/${row.ingreso_id}?tab=diagnostico`}>OS {String(row.ingreso_id).padStart(5, "0")}</Link> · {row.tipo}: {row.nombre}{mostrarCantidadSolicitada(row) && ` · ${cantidadSolicitada(row)}`}{row.solicitante_nombre && <span className="block text-slate-600">Solicitante: {row.solicitante_nombre}</span>}{row.observaciones && <span className="block text-slate-600">{row.observaciones}</span>}</span><button type="button" disabled={busy} className="text-blue-700 underline" onClick={() => { setResolution(row); setTarget(""); setSearch(""); setWorkName(row.nombre); setReason(""); setNotice(""); }}>Resolver solicitud</button></li>)}</ul>
          {resolution && <div ref={resolutionForm} className="mt-3 rounded-lg border border-blue-200 bg-blue-50 p-4 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="font-semibold">Resolver solicitud de {resolution.tipo} «{resolution.nombre}» · <Link className="text-blue-700 underline" to={`/ingresos/${resolution.ingreso_id}?tab=diagnostico`}>OS {String(resolution.ingreso_id).padStart(5, "0")}</Link></p>
                {(resolution.solicitante_nombre || resolution.observaciones) && <p className="text-sm text-slate-600">{resolution.solicitante_nombre && `Solicitante: ${resolution.solicitante_nombre}`}{resolution.solicitante_nombre && resolution.observaciones && " · "}{resolution.observaciones}</p>}
                {resolution.tipo === "repuesto" && <p className="text-sm text-slate-600">Pide {cantidadSolicitada(resolution)}.</p>}
              </div>
              <button type="button" disabled={busy} className="border rounded bg-white px-3 py-2 text-sm" onClick={() => setResolution(null)}>Cancelar</button>
            </div>
            <p className="text-sm">Elegí una de estas opciones:</p>
            <div className={`grid gap-4 ${resolution.tipo === "trabajo" || createsPart ? "md:grid-cols-2" : ""}`}>
              {resolution.tipo === "trabajo" && <form className="rounded border bg-white p-3 flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); run(() => resolve({ estado: "aprobada", crear_trabajo: true, nombre_trabajo: workName.trim() })); }}>
                <h4 className="font-medium">1. Crear un trabajo nuevo</h4>
                <label className="text-sm font-medium">Nombre del trabajo<input required maxLength={250} className="block w-full border rounded p-2 mt-1 font-normal" value={workName} onChange={(e) => setWorkName(e.target.value)} disabled={busy} /></label>
                <p className="text-xs text-slate-600">Se agrega al catálogo con este nombre. Podés corregirlo antes de aprobar.</p>
                <button disabled={busy || !workName.trim()} className="mt-auto self-start bg-blue-700 text-white rounded px-3 py-2 text-sm disabled:opacity-50">Crear trabajo y agregarlo a la orden</button>
              </form>}
              <form className="rounded border bg-white p-3 flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); run(() => resolve({ estado: "aprobada", catalog_id: Number(target), ...quantityPayload })); }}>
                <h4 className="font-medium">{resolution.tipo === "trabajo" ? "2. Usar un trabajo que ya existe" : "1. Vincular un repuesto del catálogo"}</h4>
                {resolution.tipo === "trabajo" ? <>
                  <label className="text-sm font-medium">Trabajo del catálogo<select required className="block w-full border rounded p-2 mt-1 font-normal" value={target} onChange={(e) => setTarget(e.target.value)} disabled={busy}><option value="">Seleccionar trabajo existente</option>{options.map((row) => <option key={row.id} value={row.id}>{row.nombre}</option>)}</select></label>
                  <p className="text-xs text-slate-600">Usalo si el trabajo ya está cargado, aunque tenga otro nombre.</p>
                </> : <>
                  <label className="text-sm font-medium">Buscar repuesto
                    <input type="search" autoComplete="off" className="block w-full border rounded p-2 mt-1 font-normal" value={search} disabled={busy}
                      placeholder="Escribí parte del código o del nombre"
                      onChange={(e) => setSearch(e.target.value)}
                      onKeyDown={(e) => {
                        // Enter no aprueba: con un solo resultado, lo elige.
                        if (e.key !== "Enter") return;
                        e.preventDefault();
                        if (filteredParts.rows.length === 1) setTarget(String(filteredParts.rows[0].id));
                      }} />
                  </label>
                  {search.trim().toLowerCase() !== resolution.nombre.trim().toLowerCase() && <button type="button" disabled={busy} className="self-start text-xs text-blue-700 underline" onClick={() => setSearch(resolution.nombre)}>Buscar «{resolution.nombre}»</button>}
                  {parts.error ? <p role="alert" className="text-xs text-red-700">{parts.error}</p>
                    : parts.loading ? <p className="text-sm text-slate-600">Cargando repuestos...</p>
                    : <>
                      {shownParts.length > 0 && <ul aria-label="Repuestos del catálogo" className="max-h-72 overflow-auto rounded border divide-y">
                        {shownParts.map((row) => {
                          const selected = target === String(row.id);
                          return <li key={row.id}><button type="button" aria-pressed={selected} disabled={busy} onClick={() => setTarget(String(row.id))}
                            className={`block w-full text-left px-3 py-2 text-sm ${selected ? "bg-blue-100 font-medium" : "hover:bg-slate-50"}`}>
                            {row.codigo && <span className="font-mono">{row.codigo} · </span>}{row.nombre}
                            {row.tipo_articulo === "usado" && <span className="ml-2 rounded bg-slate-100 px-1 text-xs text-slate-700">usado</span>}
                            {esPorLargo(row.unidad_medida) && <span className="ml-2 rounded bg-sky-100 px-1 text-xs text-sky-800">por largo (cm)</span>}
                            {row.asociado && <span className="ml-2 rounded bg-green-100 px-1 text-xs text-green-800">de este equipo</span>}
                          </button></li>;
                        })}
                      </ul>}
                      <p role="status" className={`text-xs ${filteredParts.rows.length && !filteredParts.parecidos ? "text-slate-600" : "text-amber-800"}`}>
                        {!filteredParts.rows.length ? `Ningún repuesto del catálogo coincide con «${search.trim()}». Probá con menos palabras${createsPart ? " o crealo con la opción 2" : ", o crealo en el catálogo de repuestos y buscalo de nuevo"}.`
                          : filteredParts.parecidos ? `Ninguno tiene todas esas palabras: estos son los ${filteredParts.rows.length} más parecidos. Revisalos antes de crear uno nuevo.`
                          : `${filteredParts.rows.length === 1 ? "1 repuesto" : `${filteredParts.rows.length} repuestos`}${!search.trim() ? " en el catálogo" : filteredParts.rows.length === 1 ? " coincide" : " coinciden"}${filteredParts.rows.length > PART_ROWS_SHOWN ? `; se ven los primeros ${PART_ROWS_SHOWN}: escribí para acotar` : ""}.`}
                      </p>
                    </>}
                  <p className="text-sm">{selectedPart ? <>Elegido: <strong>{selectedPart.codigo ? `${selectedPart.codigo} · ` : ""}{selectedPart.nombre}</strong></> : <span className="text-slate-600">Tocá un repuesto de la lista para elegirlo.</span>}</p>
                  {selectedPart && <label className="text-sm font-medium">{esPorLargo(selectedPart.unidad_medida) ? "Largo para la orden (cm)" : "Cantidad para la orden"}
                    <input type="number" required={needsQuantity} {...pasoDeCarga(selectedPart.unidad_medida)} className="block w-40 border rounded p-2 mt-1 font-normal" value={quantity} disabled={busy} onChange={(e) => setQuantity(e.target.value)} />
                    {needsQuantity && <span className="mt-1 block text-xs font-normal text-amber-800">La solicitud pide {cantidadSolicitada(resolution)} y este repuesto {esPorLargo(selectedPart.unidad_medida) ? "se mide por largo: indicá los centímetros." : "se cuenta por unidades: indicá la cantidad."}</span>}
                  </label>}
                </>}
                <button disabled={busy || !target || (needsQuantity && !(Number(quantity) > 0))} className="mt-auto self-start bg-blue-700 text-white rounded px-3 py-2 text-sm disabled:opacity-50">Vincular y agregar a la orden</button>
              </form>
              {createsPart && <div className="rounded border bg-white p-3 flex flex-col gap-3">
                <h4 className="font-medium">2. Crear un repuesto nuevo</h4>
                <p className="text-sm">Se abre el alta con el nombre de la solicitud{resolution.equipo ? <>, el equipo <strong>{resolution.equipo}</strong></> : ""}{usedRequest ? " y como artículo usado" : ""}. Elegí el subrubro, o buscá el artículo en Bejerman para que la ficha nazca vinculada; al crearla, queda agregada a la orden.</p>
                <button type="button" disabled={busy} className="mt-auto self-start bg-blue-700 text-white rounded px-3 py-2 text-sm disabled:opacity-50" onClick={() => setCreatingPart(true)}>Crear repuesto y agregarlo a la orden</button>
              </div>}
            </div>
            <form className="rounded border border-red-200 bg-white p-3 space-y-2" onSubmit={(e) => { e.preventDefault(); run(() => resolve({ estado: "rechazada", respuesta: reason.trim() })); }}>
              <h4 className="font-medium text-red-800">{resolution.tipo === "trabajo" || createsPart ? "3" : "2"}. Rechazar la solicitud</h4>
              <div className="flex flex-wrap gap-3 items-end">
                <label className="grow min-w-0 text-sm font-medium">Motivo del rechazo<input required className="block w-full border rounded p-2 mt-1 font-normal" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="El técnico lo verá en la ficha" disabled={busy} /></label>
                <button disabled={busy || !reason.trim()} className="border border-red-300 text-red-800 bg-white rounded px-3 py-2 text-sm disabled:opacity-50">Rechazar solicitud</button>
              </div>
            </form>
          </div>}
          {creatingPart && createsPart && <RepuestoCreateModal canManage canEditCost={canEditPartCost}
            initialName={resolution.nombre} initialTipoArticulo={usedRequest ? "usado" : "nuevo"}
            initialUnidad={resolution.unidad === "cm" ? "metro" : "unidad"}
            initialEquipos={resolution.equipo ? [resolution.equipo] : []}
            initialSubrubro={suggestedFrom ? SUBRUBRO_CODE.exec(suggestedFrom.codigo)[1] : ""}
            subrubroHint={suggestedFrom ? `Sugerido según «${suggestedFrom.nombre}» (${suggestedFrom.codigo}), un repuesto parecido. Cambialo si no corresponde.` : ""}
            submitLabel="Crear y agregar a la orden"
            onCreated={(part) => linkPart(part, `Repuesto ${partLabel(part)} creado y agregado a la orden. El técnico ya puede actualizar su carga.`)}
            useExistingLabel="Usar esa ficha en la orden"
            onUseExisting={(part) => linkPart(part, `Se usó la ficha que ya existía, ${partLabel(part)}, y quedó agregada a la orden. El técnico ya puede actualizar su carga.`)}
            onClose={() => setCreatingPart(false)} />}
        </section>
        <section><h3 className="font-semibold mb-2">Tarifas de mano de obra</h3><p className="text-sm text-slate-600 mb-3">Importes netos en pesos. Mínimo de una hora; luego se aplica la fracción proporcional del tramo correspondiente. Prioridad, de menor a mayor: tipo de equipo, marca en todos sus tipos, marca en un tipo, modelo y variante. Para cada equipo se usa la más específica.</p>
          <form className="flex flex-wrap gap-3 items-end" onSubmit={(e) => { e.preventDefault(); run(async () => { await saveTechnicalRates(ratePayload(rate)); setRate(newRate); }); }}>
            <label className="text-sm">Alcance<select className="block border rounded p-2" value={rate.nivel} onChange={(e) => setRate({ ...rate, nivel: e.target.value })}>
              <option value="tipo">Tipo de equipo</option><option value="marca">Marca</option><option value="modelo">Modelo o variante</option></select></label>
            {rate.nivel === "marca" && <label className="text-sm">Marca<ComboInput required className="w-40" inputClassName="block border rounded p-2" value={rate.marca} onChange={(value) => setRate({ ...rate, marca: value })} options={(data.marcas || []).map((row) => row.nombre)} placeholder="Ej.: Inogen" toggleLabel="Ver las marcas" /></label>}
            {rate.nivel === "marca" && <label className="text-sm flex items-center gap-2 pb-2"><input type="checkbox" checked={rate.todos_los_tipos} onChange={(e) => setRate({ ...rate, todos_los_tipos: e.target.checked })} />Vale para todos los tipos de equipo de la marca</label>}
            {(rate.nivel === "tipo" || (rate.nivel === "marca" && !rate.todos_los_tipos)) && <label className="text-sm">Tipo de equipo<ComboInput required className="w-48" inputClassName="block border rounded p-2" value={rate.tipo_equipo} onChange={(value) => setRate({ ...rate, tipo_equipo: value })} options={data.tipos_equipo.map((row) => row.nombre)} toggleLabel="Ver los tipos de equipo" /></label>}
            {rate.nivel === "modelo" && <label className="text-sm">Modelo<select required className="block border rounded p-2 max-w-xs" value={rate.modelo_id} onChange={(e) => setRate({ ...rate, modelo_id: e.target.value, variante: "" })}>
              <option value="">Elegí el modelo</option>
              {(data.modelos || []).map((row) => <option key={row.id} value={row.id}>{[row.marca, row.nombre].filter(Boolean).join(" ")}{row.tipo_equipo ? ` (${row.tipo_equipo})` : ""}</option>)}</select></label>}
            {rate.nivel === "modelo" && <label className="text-sm">Variante (opcional)<VarianteInput className="w-40" inputClassName="block border rounded p-2" value={rate.variante} onChange={(value) => setRate({ ...rate, variante: value })} options={(data.variantes || []).filter((row) => String(row.modelo_id) === String(rate.modelo_id)).map((row) => row.variante)} /></label>}
            <label className="text-sm">Primera hora<input required type="number" step="0.01" min="0" className="block border rounded p-2 w-36" value={rate.primera_hora} onChange={(e) => setRate({ ...rate, primera_hora: e.target.value })} /></label>
            <label className="text-sm">De la 2.ª a la 6.ª hora<input required type="number" step="0.01" min="0" className="block border rounded p-2 w-36" value={rate.hora_adicional} onChange={(e) => setRate({ ...rate, hora_adicional: e.target.value })} /></label>
            <label className="text-sm">Desde la 7.ª hora<input required type="number" step="0.01" min="0" className="block border rounded p-2 w-36" value={rate.hora_desde_septima} onChange={(e) => setRate({ ...rate, hora_desde_septima: e.target.value })} /></label>
            <button disabled={busy} className="border rounded px-3 py-2">{rate.id ? "Guardar cambios" : "Guardar tarifa"}</button>
            {rate.id && <button type="button" disabled={busy} className="border rounded px-3 py-2" onClick={() => setRate(newRate)}>Nueva tarifa</button>}
            {rate.id && <button type="button" disabled={busy} className="text-red-700 underline p-2" onClick={() => { if (confirm("¿Quitar esta tarifa? Los equipos que la usaban pasan a la tarifa del nivel anterior.")) run(async () => { await saveTechnicalRates({ eliminar_tarifa_id: rate.id }); setRate(newRate); }); }}>Quitar tarifa</button>}
          </form>
          <ul className="text-sm space-y-1 mt-3">{data.tarifas.map((row) => <li key={row.id}><button type="button" className="text-blue-700 underline text-left" onClick={() => setRate(editableRate(row))}>{row.alcance}</button>: primera hora $ {row.primera_hora}; de la 2.ª a la 6.ª $ {row.hora_adicional}; desde la 7.ª $ {row.hora_desde_septima ?? row.hora_adicional}</li>)}</ul>
        </section>
        <section><h3 className="font-semibold mb-2">Precios de los trabajos</h3>
          <p className="text-sm text-slate-600 mb-3">Se usan cuando un presupuesto se cobra por trabajos: cada trabajo realizado suma su precio y los repuestos se cobran aparte. En cada presupuesto se pueden corregir. Dejá el importe vacío si el trabajo no tiene precio fijo.</p>
          <form className="flex flex-wrap gap-3 items-end" onSubmit={(e) => { e.preventDefault(); run(async () => { await saveTechnicalRates(workPrice); setWorkPrice({ trabajo_id: "", precio: "" }); }); }}>
            <label className="text-sm">Trabajo<select required className="block border rounded p-2" value={workPrice.trabajo_id} onChange={(e) => { const row = data.precios_trabajos.find((work) => String(work.id) === e.target.value); setWorkPrice({ trabajo_id: e.target.value, precio: row?.precio ?? "" }); }}><option value="">Seleccionar trabajo</option>{data.precios_trabajos.map((row) => <option key={row.id} value={row.id}>{row.nombre}{!row.activo ? " (inactivo)" : ""}</option>)}</select></label>
            <label className="text-sm">Precio del trabajo<input type="number" step="0.01" min="0.01" className="block border rounded p-2 w-40" value={workPrice.precio} onChange={(e) => setWorkPrice({ ...workPrice, precio: e.target.value })} placeholder="Sin precio" /></label>
            <button disabled={busy} className="border rounded px-3 py-2">Guardar precio</button>
          </form>
          <ul className="text-sm mt-3 space-y-1">{data.precios_trabajos.filter((row) => row.precio != null).map((row) => <li key={row.id}><button type="button" className="text-blue-700 underline text-left" onClick={() => setWorkPrice({ trabajo_id: String(row.id), precio: row.precio })}>{row.nombre}</button>: {Number(row.precio).toLocaleString("es-AR", { style: "currency", currency: "ARS" })}</li>)}</ul>
        </section>
        <form className="flex flex-wrap gap-3 items-end" onSubmit={(e) => { e.preventDefault(); run(() => saveTechnicalRates({ diagnostico_limpieza: diagnostic })); }}>
          <label className="text-sm">Diagnóstico y limpieza sin falla · tarifa general<input required type="number" min="0" step="0.01" className="block border rounded p-2 w-40" value={diagnostic} onChange={(e) => setDiagnostic(e.target.value)} /></label>
          <button disabled={busy} className="border rounded px-3 py-2">Guardar tarifa general</button>
        </form>
        <section><h3 className="font-semibold mb-2">Catálogo de trabajos</h3>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => { await createTechnicalWork(newWork); setNewWork(""); }); }}><input required className="border rounded p-2 grow min-w-0" aria-label="Nombre del nuevo trabajo" value={newWork} onChange={(e) => setNewWork(e.target.value)} placeholder="Nombre del trabajo" /><button disabled={busy} className="border rounded px-3">Crear trabajo</button></form>
          <p className="text-sm text-slate-600 mt-2">Cada trabajo queda asociado a los equipos donde se usó, y los técnicos ven primero esos trabajos. Quitá un equipo si la asociación no corresponde.</p>
          <ul className="text-sm mt-3 space-y-2">{works.map((row) => <li key={row.id}>
            <div className="flex items-center justify-between gap-3"><span>{row.nombre}{!row.activo && " (inactivo)"}</span><button type="button" disabled={busy} className="text-blue-700 underline" onClick={() => run(() => patchTechnicalWork(row.id, { activo: !row.activo }))}>{row.activo ? "Desactivar" : "Activar"}</button></div>
            {row.equipos?.length > 0 && <ul className="mt-1 flex flex-wrap gap-1" aria-label={`Equipos asociados a ${row.nombre}`}>{row.equipos.map((equipment) => <li key={equipment} className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700">{equipment}<button type="button" disabled={busy} className="text-red-700" aria-label={`Quitar ${equipment} de ${row.nombre}`} title="Quitar equipo" onClick={() => run(() => patchTechnicalWork(row.id, { equipos: row.equipos.filter((value) => value !== equipment) }))}>×</button></li>)}</ul>}
          </li>)}</ul>
        </section>
      </>}
    </div>
  </details>;
}
