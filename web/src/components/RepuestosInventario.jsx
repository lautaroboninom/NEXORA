import { useEffect, useRef, useState } from "react";
import { RefreshCw, Search, X } from "lucide-react";
import { cantidadRepuesto, getSincronizacionRepuestos, solicitarSincronizacionRepuestos, stockRepuesto } from "../lib/repuestos-api";
import { esRepuestoUsado, etiquetaDeposito } from "../lib/repuestos-inventario.js";
import { simboloStock } from "../lib/repuestos-unidades.js";
import ComboInput from "./ComboInput";

const fecha = (value) => value ? new Date(value).toLocaleString("es-AR") : "Sin sincronizar";
const inputClass = "mt-1 h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100";

export function RepuestosFiltros({ q, setQ, tipo, setTipo, equipo, setEquipo, subrubro, setSubrubro, deposito, setDeposito, disponibilidad, setDisponibilidad, subrubros, equipos, count, total, loading, onReload, onExport }) {
  const activos = [q, tipo, equipo, subrubro, deposito, disponibilidad].filter(Boolean).length;
  function limpiar() { setQ(""); setTipo(""); setEquipo(""); setSubrubro(""); setDeposito(""); setDisponibilidad(""); }
  return <div className="mb-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
      <label className="text-sm font-medium text-slate-700 sm:col-span-2 xl:col-span-2">Buscar repuesto
        <div className="relative"><Search className="pointer-events-none absolute left-3 top-4 h-4 w-4 text-slate-400" aria-hidden="true" /><input className={`${inputClass} pl-9`} value={q} onChange={(event) => setQ(event.target.value)} placeholder="Código, nombre o número de parte" /></div>
      </label>
      <label className="text-sm font-medium text-slate-700">Tipo<select className={inputClass} value={tipo} onChange={(event) => setTipo(event.target.value)}><option value="">Nuevos y usados</option><option value="nuevo">Nuevos (stock en Bejerman)</option><option value="usado">Usados (stock en taller)</option></select></label>
      <label className="text-sm font-medium text-slate-700">Subrubro<select className={inputClass} value={subrubro} onChange={(event) => setSubrubro(event.target.value)}><option value="">Todos los subrubros</option>{subrubros.map((row) => <option key={row.codigo} value={row.codigo}>{row.nombre} · {row.codigo}</option>)}</select></label>
      <label className="text-sm font-medium text-slate-700">Depósito<select className={inputClass} value={deposito} onChange={(event) => setDeposito(event.target.value)}><option value="">Todos</option><option value="VAL">VAL</option><option value="SAR">SAR</option><option value="TALLER">Taller (usados)</option></select></label>
      <label className="text-sm font-medium text-slate-700">Disponibilidad<select className={inputClass} value={disponibilidad} onChange={(event) => setDisponibilidad(event.target.value)}><option value="">Todos los repuestos</option><option value="disponible">Con disponibilidad</option><option value="agotado">Sin disponibilidad</option><option value="bajo">Bajo mínimo</option><option value="pendiente">Pendientes de vincular</option><option value="sync">Con sincronización pendiente</option></select></label>
      <label className="text-sm font-medium text-slate-700 sm:col-span-2 xl:col-span-2">Equipo compatible
        <ComboInput inputClassName={inputClass} value={equipo} onChange={setEquipo} options={equipos} placeholder="Elegí o buscá una marca, modelo o variante" toggleLabel="Ver los equipos" emptyText="Ningún equipo coincide con lo escrito." />
        <span className="mt-1 block text-xs font-normal text-slate-500">Podés buscar solo la marca o el modelo.</span>
      </label>
      <div className="flex flex-wrap items-center gap-2 sm:col-span-2 xl:col-span-2 xl:justify-end"><button type="button" className="rounded-lg border bg-white px-3 py-2 text-sm disabled:opacity-50" onClick={onReload} disabled={loading}><RefreshCw className={`mr-1 inline h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />Actualizar vista</button><button type="button" className="rounded-lg border bg-white px-3 py-2 text-sm disabled:opacity-50" onClick={onExport} disabled={!count}>Exportar Excel</button></div>
    </div>
    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-3 text-sm"><span className="text-slate-600" aria-live="polite">{loading ? "Cargando inventario…" : `${count} de ${total} repuestos`}</span>{activos > 0 && <button className="inline-flex items-center gap-1 text-blue-700" type="button" onClick={limpiar}><X className="h-4 w-4" aria-hidden="true" />Limpiar filtros ({activos})</button>}</div>
  </div>;
}

export function RepuestosSincronizacion({ canManage, refreshKey, onUpdated, onEstado }) {
  const [state, setState] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const updateRef = useRef(onUpdated);
  updateRef.current = onUpdated;
  const estadoRef = useRef(onEstado);
  estadoRef.current = onEstado;
  const previousRunning = useRef(false);
  useEffect(() => {
    let live = true;
    let timer;
    const load = async () => {
      try {
        const value = await getSincronizacionRepuestos();
        if (!live) return;
        setState(value); setError("");
        estadoRef.current?.(value);
        const running = !!(value.running || value.requested);
        if (previousRunning.current && !running) updateRef.current?.();
        previousRunning.current = running;
      } catch (e) { if (live) setError(e.message || "No se pudo consultar la sincronización."); }
      if (live) timer = setTimeout(load, 15000);
    };
    load();
    return () => { live = false; clearTimeout(timer); };
  }, [refreshKey]);
  async function sync() {
    if (busy) return;
    setBusy(true); setError("");
    try { await solicitarSincronizacionRepuestos(); previousRunning.current = true; setState((current) => ({ ...current, requested: true })); }
    catch (e) { setError(e.message || "No se pudo solicitar la sincronización."); }
    finally { setBusy(false); }
  }
  const pending = state?.running || state?.requested;
  return <div className="mb-4 rounded-xl border border-blue-100 bg-blue-50/60 px-4 py-3">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><div className="text-sm font-semibold text-slate-800">Bejerman · SEPID <span className="ml-2 rounded-full bg-white px-2 py-1 text-xs font-normal text-slate-600">{pending ? "Sincronización pendiente" : state?.last_error ? "Requiere revisión" : state?.enabled ? "Sincronización automática" : "Sincronización no habilitada"}</span></div><p className="mt-1 text-xs text-slate-600">Stock legal de los nuevos: {fecha(state?.last_stock_at)} · Depósitos VAL y SAR · Fechas de lote: {fecha(state?.last_partidas_at)} · Los usados se cuentan en el taller, sólo en NEXORA</p></div>{canManage && <button type="button" className="inline-flex items-center gap-2 rounded-lg border border-blue-200 bg-white px-3 py-2 text-sm font-medium text-blue-700 disabled:opacity-50" onClick={sync} disabled={busy || pending}><RefreshCw className={`h-4 w-4 ${busy || pending ? "animate-spin" : ""}`} aria-hidden="true" />{pending ? "Actualización solicitada" : "Sincronizar ahora"}</button>}</div>
    {state && state.conteo_emission_enabled === false && <p className="mt-2 text-xs text-amber-900">La emisión de ajustes por conteo está apagada en este entorno: los conteos quedan registrados y sus ajustes esperan en «Movimientos pendientes».</p>}
    {(error || state?.last_error) && <p role="alert" className="mt-2 text-sm text-red-700">{error || state.last_error}</p>}
  </div>;
}

export function RepuestoEstado({ item }) {
  if (item.activo === false) return <span className="rounded-full bg-slate-200 px-2 py-0.5 text-xs font-medium text-slate-800">Inhabilitado en NEXORA</span>;
  if (esRepuestoUsado(item)) return <span className="rounded-full bg-violet-100 px-2 py-0.5 text-xs font-medium text-violet-800">Usado · Taller</span>;
  if (!item.bejerman_vinculado) return <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">Pendiente de vincular</span>;
  if (item.controla_stock === false) return <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">Sin control de stock</span>;
  const labels = { pendiente: "Movimiento pendiente en Bejerman", sin_datos: "Stock pendiente de consultar", error: "Requiere revisión", desactualizado: "Stock desactualizado", sincronizado: "Sincronizado", ok: "Sincronizado" };
  return <span className={`rounded-full px-2 py-0.5 text-xs ${["ok", "sincronizado"].includes(item.estado_sync) ? "bg-emerald-50 text-emerald-800" : "bg-slate-100 text-slate-600"}`}>{labels[item.estado_sync] || item.estado_sync || "Pendiente de sincronizar"}</span>;
}

export function RepuestoStockResumen({ item, deposito = "", compact = false }) {
  const usado = esRepuestoUsado(item);
  const value = stockRepuesto(item, deposito);
  const disponible = value.disponible;
  if (!usado && (!item.bejerman_vinculado || item.controla_stock === false)) return <span className="text-xs text-slate-500">{item.controla_stock === false ? "Sin control de stock" : "Vinculá un código para consultar el stock legal"}</span>;
  if (usado && deposito && deposito !== "TALLER") return <span className="text-xs text-slate-500">Los usados están en el taller</span>;
  const ajuste = Number(value.ajuste_pendiente || 0);
  // El stock va en su unidad: «30 m» o «2,5 kg»; en unidades, sólo el número.
  const simbolo = simboloStock(item.unidad_medida);
  const conUnidad = (cantidad) => { const texto = cantidadRepuesto(cantidad); return simbolo && texto !== "—" ? `${texto} ${simbolo}` : texto; };
  return <div className={`grid grid-cols-3 gap-2 ${compact ? "text-xs" : "text-sm"}`}>
    <div><div className="text-xs text-slate-500">{usado ? "Taller" : `Legal${deposito ? ` ${etiquetaDeposito(deposito)}` : ""}`}</div><div className="font-semibold tabular-nums text-slate-700">{conUnidad(usado ? value.stock_local : value.stock_bejerman)}</div></div>
    <div><div className="text-xs text-slate-500">Reservado</div><div className="font-semibold tabular-nums text-slate-700">{conUnidad(value.reservado_nexora)}</div></div>
    <div><div className="text-xs text-slate-500">Disponible</div><div className={`font-bold tabular-nums ${disponible != null && Number(disponible) <= 0 ? "text-amber-800" : "text-emerald-700"}`}>{conUnidad(disponible)}</div></div>
    {Number(value.consumo_pendiente || 0) !== 0 && <div className="col-span-3 text-xs text-amber-800">Salida pendiente en Bejerman: {conUnidad(value.consumo_pendiente)}</div>}
    {ajuste !== 0 && <div className="col-span-3 text-xs text-amber-800">Ajuste por conteo pendiente en Bejerman: {ajuste > 0 ? "+" : ""}{conUnidad(ajuste)}</div>}
    {Number(value.comprometido_bejerman || 0) !== 0 && <div className="col-span-3 text-xs text-slate-500">Comprometido en Bejerman: {conUnidad(value.comprometido_bejerman)}</div>}
  </div>;
}
