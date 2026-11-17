import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { cantidadRepuesto, descartarOperacionRepuestos, getOperacionesRepuestos, resolverOperacionRepuestos, verificarOperacionRepuestos } from "../lib/repuestos-api";
import { codigoOficialRepuesto } from "../lib/repuestos-inventario.js";

const TIPOS = { consumo: "Consumo de presupuesto", reversion: "Devolución de presupuesto", ajuste_entrada: "Ajuste por conteo · entrada (ENT)", ajuste_salida: "Ajuste por conteo · salida (SAL)" };
const ESTADOS = { pending: "pendiente", running: "en proceso", blocked: "bloqueado", failed_review: "a verificar" };

function AjusteConteo({ operation, onUpdated }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const descartable = ["pending", "blocked"].includes(operation.estado);
  async function run(action) {
    if (busy) return;
    if (action === "descartar" && !window.confirm("¿Descartar este ajuste? El conteo queda registrado, pero Bejerman no se modifica. Después conviene volver a contar.")) return;
    setBusy(true); setError(""); setMessage("");
    try {
      if (action === "descartar") await descartarOperacionRepuestos(operation.id);
      else await verificarOperacionRepuestos(operation.id);
      setMessage(action === "descartar" ? "Ajuste descartado." : "Verificación solicitada.");
      await onUpdated();
    } catch (e) { setError(e.message || "No se pudo actualizar el ajuste."); }
    finally { setBusy(false); }
  }
  return <div className="mt-3 rounded-lg border border-slate-200 bg-white p-3">
    <div className="flex flex-wrap justify-between gap-2 text-sm"><span className="font-medium text-slate-800">{TIPOS[operation.tipo]}</span><span className="text-xs text-slate-500">Conteo físico · {ESTADOS[operation.estado] || operation.estado}</span></div>
    {operation.last_error && <p className="mt-2 text-xs text-amber-900">{operation.last_error}</p>}
    <div className="mt-2 space-y-1 text-xs text-slate-600">{(operation.items || []).map((row, index) => <div key={index} className="flex flex-wrap justify-between gap-2 rounded bg-slate-50 px-2 py-1"><span><b>{row.codigo}</b> {row.nombre || ""}{row.partida ? ` · partida ${row.partida}` : ""} · {row.deposito}</span><span>Contado {cantidadRepuesto(row.contado)} · esperado {cantidadRepuesto(row.esperado)} · {operation.tipo === "ajuste_entrada" ? "+" : "−"}{cantidadRepuesto(row.cantidad)}</span></div>)}</div>
    {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}{message && <p role="status" className="mt-2 text-sm text-emerald-800">{message}</p>}
    <div className="mt-3 flex flex-wrap justify-end gap-2"><button type="button" disabled={busy} onClick={() => run("verificar")} className="rounded-lg border px-3 py-2 text-xs disabled:opacity-50">Verificar en Bejerman</button>{descartable && <button type="button" disabled={busy} onClick={() => run("descartar")} className="rounded-lg border border-red-200 px-3 py-2 text-xs text-red-700 disabled:opacity-50">Descartar ajuste</button>}</div>
  </div>;
}

function Operacion({ operation, catalogo, onUpdated }) {
  const [values, setValues] = useState(() => (operation.items || []).map((row, index) => ({ index, repuesto_id: row.repuesto_id || "", deposito: row.deposito || "VAL", partida: row.partida || "" })));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const editable = operation.tipo === "consumo" && ["pending", "blocked"].includes(operation.estado);
  function change(index, field, value) { setValues((current) => current.map((row) => row.index === index ? { ...row, [field]: value } : row)); }
  async function save(verify) {
    if (busy) return; setBusy(true); setError(""); setMessage("");
    try {
      if (verify) await verificarOperacionRepuestos(operation.id);
      else await resolverOperacionRepuestos(operation.id, values.map((row) => ({ ...row, ...(row.repuesto_id ? { repuesto_id: Number(row.repuesto_id) } : { repuesto_id: undefined }) })));
      setMessage(verify ? "Verificación solicitada." : "Datos guardados. El movimiento queda preparado para procesarse.");
      await onUpdated();
    } catch (e) { setError(e.message || "No se pudo actualizar el movimiento."); }
    finally { setBusy(false); }
  }
  const vinculados = catalogo.filter((item) => item.bejerman_vinculado);
  return <div className="mt-3 rounded-lg border border-slate-200 bg-white p-3"><div className="flex flex-wrap justify-between gap-2 text-sm"><Link className="font-medium text-blue-700 underline" to={`/ingresos/${operation.ingreso_id}`}>Hoja de servicio {operation.ingreso_id}</Link><span className="text-xs text-slate-500">{TIPOS[operation.tipo] || operation.tipo} · {ESTADOS[operation.estado] || operation.estado}</span></div>{operation.last_error && <p className="mt-2 text-xs text-amber-900">{operation.last_error}</p>}
    <div className="mt-3 space-y-2">{(operation.items || []).map((row, index) => <div key={index} className="grid items-end gap-2 rounded-lg bg-slate-50 p-2 sm:grid-cols-6"><label className="text-xs text-slate-600 sm:col-span-3">Artículo · cantidad {cantidadRepuesto(row.cantidad)}<select aria-label={`Artículo del movimiento ${index + 1}`} className="mt-1 w-full rounded border bg-white p-2 text-sm" disabled={busy || !editable} value={values[index]?.repuesto_id || ""} onChange={(e) => change(index, "repuesto_id", e.target.value)}><option value="">Seleccionar artículo vinculado</option>{!vinculados.some((item) => item.id === Number(values[index]?.repuesto_id)) && row.repuesto_id && <option value={row.repuesto_id}>{row.codigo || "Ficha pendiente de vínculo"}</option>}{vinculados.map((item) => <option key={item.id} value={item.id}>{codigoOficialRepuesto(item)} · {item.nombre}</option>)}</select></label><label className="text-xs text-slate-600">Depósito<select className="mt-1 w-full rounded border bg-white p-2 text-sm" value={values[index]?.deposito || "VAL"} disabled={busy || !editable} onChange={(e) => change(index, "deposito", e.target.value)}><option>VAL</option><option>SAR</option></select></label><label className="text-xs text-slate-600 sm:col-span-2">Partida o serie<input className="mt-1 w-full rounded border bg-white p-2 text-sm" disabled={busy || !editable} value={values[index]?.partida || ""} onChange={(e) => change(index, "partida", e.target.value)} placeholder="Si el artículo controla partida" /></label></div>)}</div>
    {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}{message && <p role="status" className="mt-2 text-sm text-emerald-800">{message}</p>}
    <div className="mt-3 flex flex-wrap justify-end gap-2"><button type="button" disabled={busy} onClick={() => save(true)} className="rounded-lg border px-3 py-2 text-xs disabled:opacity-50">Verificar en Bejerman</button>{editable && <button type="button" disabled={busy} onClick={() => save(false)} className="rounded-lg bg-blue-600 px-3 py-2 text-xs font-medium text-white disabled:opacity-50">Guardar vínculo y partida</button>}</div>
  </div>;
}

export default function RepuestosOperaciones({ canManage, items, onUpdated, refreshKey = 0 }) {
  const [operations, setOperations] = useState([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  async function load() {
    setLoading(true); setError("");
    try { const data = await getOperacionesRepuestos(); setOperations(Array.isArray(data) ? data : data.items || []); }
    catch (e) { setError(e.message || "No se pudieron cargar los movimientos pendientes."); }
    finally { setLoading(false); }
  }
  useEffect(() => { if (canManage) load(); }, [canManage, refreshKey]);
  if (!canManage) return null;
  const refresh = async () => { await load(); await onUpdated?.(); };
  return <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)} className="mb-4 rounded-xl border border-slate-200 bg-slate-50 p-4"><summary className="cursor-pointer text-sm font-medium text-slate-700">Movimientos pendientes {operations.length > 0 ? `(${operations.length})` : ""}</summary><p className="mt-2 text-xs text-slate-500">Consumos de presupuestos y ajustes por conteo que todavía no se registraron en Bejerman. Las aprobaciones continúan aunque falte stock, vínculo o partida; completá los datos para registrar la salida. Los movimientos enviados se verifican conservando su identificación.</p><button type="button" className="mt-3 text-xs text-blue-700 underline disabled:opacity-50" onClick={load} disabled={loading}>{loading ? "Actualizando…" : "Actualizar movimientos"}</button>{error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}{operations.map((operation) => ["ajuste_entrada", "ajuste_salida"].includes(operation.tipo)
    ? <AjusteConteo key={`${operation.id}-${operation.estado}`} operation={operation} onUpdated={refresh} />
    : <Operacion key={`${operation.id}-${operation.estado}`} operation={operation} catalogo={items} onUpdated={refresh} />)}{!loading && !error && !operations.length && <p className="mt-3 text-sm text-slate-500">No hay movimientos pendientes.</p>}</details>;
}
