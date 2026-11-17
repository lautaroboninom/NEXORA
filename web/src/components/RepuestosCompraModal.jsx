import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Plus, Trash2 } from "lucide-react";
import { norm } from "../lib/ui-helpers";
import { actualizarCompraRepuestos, buscarProveedoresCompra, cantidadRepuesto, crearCompraRepuestos, emitirCompraRepuestos, validarCompraRepuestos, verificarCompraRepuestos } from "../lib/repuestos-api";
import RepuestosDialog from "./RepuestosDialog";
import { codigoOficialRepuesto } from "../lib/repuestos-inventario.js";

const cls = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-50 disabled:text-slate-500";
const today = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const numero = (value) => Number(String(value).replace(",", "."));
const requestId = () => globalThis.crypto?.randomUUID?.() || "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => { const value = Math.floor(Math.random() * 16); return (char === "x" ? value : (value & 3) | 8).toString(16); });
let sequence = 0;
const newLine = (item = null) => ({ key: ++sequence, item, quantity: "1", unitValue: "", partida: "", query: item ? `${codigoOficialRepuesto(item)} · ${item.nombre}` : "" });

function ArticuloCompra({ line, items, disabled, onChange }) {
  const [open, setOpen] = useState(false);
  const needle = norm(line.query);
  const candidates = items.filter((item) => item.bejerman_vinculado && (!needle || norm(`${codigoOficialRepuesto(item)} ${item.codigo} ${item.nombre} ${item.nro_parte || ""}`).includes(needle))).slice(0, 30);
  return <div className="relative"><input aria-label="Buscar artículo de compra" className={cls} disabled={disabled} value={line.query} placeholder="Código o nombre del artículo" onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)} onChange={(e) => { onChange({ query: e.target.value, item: null }); setOpen(true); }} />{open && !disabled && <div className="absolute left-0 right-0 z-20 mt-1 max-h-52 overflow-auto rounded-lg border bg-white shadow-lg" onMouseDown={(e) => e.preventDefault()}>{candidates.length ? candidates.map((item) => <button key={item.id} className="block w-full border-b px-3 py-2 text-left text-sm hover:bg-blue-50" type="button" onClick={() => { onChange({ item, query: `${codigoOficialRepuesto(item)} · ${item.nombre}` }); setOpen(false); }}><span className="font-mono text-xs text-blue-700">{codigoOficialRepuesto(item)}</span>{item.bejerman_codigo && item.bejerman_codigo !== item.codigo && <span className="ml-2 text-[11px] text-slate-400">Ficha: {item.codigo}</span>}<span className="ml-2">{item.nombre}</span></button>) : <p className="p-3 text-xs text-slate-500">Sin artículos vinculados. Vinculá primero el código en el catálogo.</p>}</div>}</div>;
}

export default function RepuestosCompraModal({ items, initialItem, open = true, onClose, onRegistered }) {
  const [header, setHeader] = useState({ issueDate: today(), comprobanteLetra: "R", comprobantePtoVenta: "", comprobanteNumero: "", depositCode: "VAL", notes: "" });
  const [supplier, setSupplier] = useState(null);
  const [query, setQuery] = useState("");
  const [providers, setProviders] = useState([]);
  const [lines, setLines] = useState(() => [newLine(initialItem)]);
  const [entry, setEntry] = useState(null);
  const [validation, setValidation] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [createUncertain, setCreateUncertain] = useState(false);
  const operation = useRef(false);
  const clientRequestId = useRef(requestId());
  const createRequest = useRef(null);
  const total = lines.reduce((sum, row) => sum + (numero(row.quantity) || 0) * (numero(row.unitValue) || 0), 0);
  const terminal = ["generated", "verified", "confirmed"].includes(entry?.status);
  const reviewOnly = uncertain || ["running", "verifying", "failed_review", "importing"].includes(entry?.status);
  const locked = busy || createUncertain || reviewOnly || terminal;
  useEffect(() => {
    if (open && initialItem && !entry && !createRequest.current && lines.length === 1 && !lines[0].item && !lines[0].query) setLines([newLine(initialItem)]);
  }, [open, initialItem]);
  function close() {
    if (busy) return;
    if (terminal) {
      setEntry(null); setValidation(null); setUncertain(false); setCreateUncertain(false); setError(""); setMessage("");
      setLines([newLine()]); updateHeader("comprobanteNumero", ""); createRequest.current = null; clientRequestId.current = requestId();
    }
    onClose();
  }
  function changed() { setValidation(null); setMessage(""); }
  function updateHeader(field, value) { changed(); setHeader((current) => ({ ...current, [field]: value })); }
  function updateLine(key, patch) { changed(); setLines((current) => current.map((row) => row.key === key ? { ...row, ...patch } : row)); }
  async function run(action) {
    if (operation.current) return;
    operation.current = true; setBusy(true); setError("");
    try { await action(); } catch (e) { setError(e.message || "No se pudo completar la operación."); }
    finally { operation.current = false; setBusy(false); }
  }
  async function searchProviders() {
    if (query.trim().length < 2) { setError("Escribí al menos dos caracteres para buscar el proveedor."); return; }
    await run(async () => { const result = await buscarProveedoresCompra(query.trim()); setProviders(result.items || []); if (!result.items?.length) setError("No se encontraron proveedores en Bejerman."); });
  }
  function validateLocal() {
    if (!supplier?.code) return "Seleccioná un proveedor de Bejerman.";
    if (!header.comprobantePtoVenta.trim() || !header.comprobanteNumero.trim()) return "Completá el punto de venta y el número del comprobante.";
    if (!header.issueDate) return "Completá la fecha del comprobante.";
    if (!lines.length) return "Agregá al menos un artículo.";
    for (const [index, row] of lines.entries()) {
      if (!row.item?.id || !row.item.bejerman_vinculado) return `Seleccioná el artículo del renglón ${index + 1}.`;
      if (!Number.isFinite(numero(row.quantity)) || numero(row.quantity) <= 0) return `La cantidad del renglón ${index + 1} debe ser mayor que cero.`;
      if (!String(row.unitValue).trim() || !Number.isFinite(numero(row.unitValue)) || numero(row.unitValue) <= 0) return `Completá un costo unitario mayor que cero en el renglón ${index + 1}.`;
      if (row.item.controla_partida && !row.partida.trim()) return `Completá la partida del renglón ${index + 1}.`;
    }
    return "";
  }
  async function prepare() {
    const issue = createUncertain ? "" : validateLocal(); if (issue) { setError(issue); return; }
    await run(async () => {
      let current = entry;
      const payload = { ...header, companyKey: "SEPID", accountingDate: header.issueDate, ddjjDate: header.issueDate, supplier, origin: "repuestos", lines: lines.map((row) => ({ articleCode: codigoOficialRepuesto(row.item), articleDescription: row.item.nombre, quantity: numero(row.quantity), unitValue: numero(row.unitValue), ...(row.partida.trim() ? { partida: row.partida.trim() } : {}) })) };
      if (!current) {
        try {
          if (!createUncertain) createRequest.current = { ...payload, clientRequestId: clientRequestId.current };
          current = await crearCompraRepuestos(createRequest.current);
          setEntry(current);
          setCreateUncertain(false);
        } catch (e) { setCreateUncertain(!e.status || e.status >= 500 || e.status === 408); throw e; }
      } else { current = await actualizarCompraRepuestos(current.id, payload); setEntry(current); }
      const result = await validarCompraRepuestos(current.id);
      setValidation(result); if (result.entry) setEntry(result.entry);
      setMessage(result.ok ? "Compra preparada. Revisá el resumen y registrala en Bejerman." : "El borrador quedó guardado. Corregí los datos indicados y volvé a preparar la compra.");
    });
  }
  async function emit() {
    if (!entry?.id || !validation?.ok || reviewOnly) return;
    await run(async () => {
      setUncertain(true);
      const result = await emitirCompraRepuestos(entry.id, { confirmed: true, preflightFingerprint: validation.preflightFingerprint });
      setEntry(result);
      setMessage(["generated", "verified", "confirmed"].includes(result.status) ? "Compra registrada y verificada en Bejerman." : "Compra enviada. Falta completar la verificación en Bejerman.");
      await onRegistered?.();
    });
  }
  async function verify() {
    await run(async () => { const result = await verificarCompraRepuestos(entry.id); const next = result.entry || result; setEntry(next); setMessage(["generated", "verified", "confirmed"].includes(next.status) ? "Compra verificada en Bejerman." : "La verificación sigue pendiente. El ingreso conserva su identificación."); await onRegistered?.(); });
  }
  const errors = validation?.errors || [];
  if (!open) return null;
  return <RepuestosDialog title="Registrar compra de repuestos" wide busy={busy} onClose={close}>
    <p className="mb-4 text-sm text-slate-600">Cargá todos los artículos del mismo comprobante. El ingreso actualiza Bejerman y después se refleja en NEXORA.</p>
    {error && <div role="alert" className="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</div>}
    {message && <div role="status" className="mb-3 rounded-lg bg-blue-50 p-3 text-sm text-blue-800">{message}</div>}
    {createUncertain && <p className="mb-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">La preparación no devolvió una confirmación. Reintentá la misma solicitud: se conserva su identificación para recuperar el borrador.</p>}
    {entry?.id && <p className="mb-3 text-xs text-slate-500">Ingreso guardado: {entry.id} · Estado: {entry.status}{entry.remitoNumber ? ` · Comprobante: ${entry.remitoNumber}` : ""}</p>}
    <fieldset disabled={locked} className="space-y-4 disabled:opacity-80">
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><label className="block text-sm font-medium text-slate-700">Proveedor de Bejerman</label><div className="mt-1 flex gap-2"><input aria-label="Buscar proveedor de Bejerman" className={cls} value={query} onChange={(e) => { changed(); setQuery(e.target.value); setSupplier(null); setProviders([]); }} placeholder="Código, razón social o CUIT" /><button type="button" onClick={searchProviders} className="rounded-lg border bg-white px-3 py-2 text-sm">Buscar</button></div>{supplier && <p className="mt-2 text-sm text-emerald-800">{supplier.code} · {supplier.name}</p>}{providers.length > 0 && <div className="mt-2 max-h-40 overflow-auto rounded-lg border bg-white">{providers.map((row) => <button key={row.rawCode || row.code} type="button" className="block w-full border-b px-3 py-2 text-left text-sm hover:bg-blue-50" onClick={() => { changed(); setSupplier(row); setQuery(`${row.code} · ${row.name}`); setProviders([]); }}>{row.code} · {row.name}{row.cuit ? ` · ${row.cuit}` : ""}</button>)}</div>}</div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5"><label className="text-sm font-medium">Fecha<input type="date" className={`${cls} mt-1`} value={header.issueDate} onChange={(e) => updateHeader("issueDate", e.target.value)} /></label><label className="text-sm font-medium">Letra<select className={`${cls} mt-1`} value={header.comprobanteLetra} onChange={(e) => updateHeader("comprobanteLetra", e.target.value)}><option>R</option><option>A</option><option>B</option><option>C</option><option>X</option></select></label><label className="text-sm font-medium">Punto de venta<input className={`${cls} mt-1`} inputMode="numeric" value={header.comprobantePtoVenta} onChange={(e) => updateHeader("comprobantePtoVenta", e.target.value.replace(/\D/g, ""))} placeholder="00001" /></label><label className="text-sm font-medium">Número<input className={`${cls} mt-1`} inputMode="numeric" value={header.comprobanteNumero} onChange={(e) => updateHeader("comprobanteNumero", e.target.value.replace(/\D/g, ""))} placeholder="00000001" /></label><label className="text-sm font-medium">Depósito<select className={`${cls} mt-1`} value={header.depositCode} onChange={(e) => updateHeader("depositCode", e.target.value)}><option>VAL</option><option>SAR</option></select></label></div>
      <div className="space-y-3">{lines.map((line, index) => <div key={line.key} className="rounded-xl border border-slate-200 p-3"><div className="mb-2 flex items-center justify-between"><span className="text-xs font-semibold text-slate-500">ARTÍCULO {index + 1}</span><button type="button" disabled={lines.length === 1} className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-700 disabled:opacity-30" aria-label={`Quitar artículo ${index + 1}`} onClick={() => { changed(); setLines((current) => current.filter((row) => row.key !== line.key)); }}><Trash2 className="h-4 w-4" /></button></div><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6"><div className="sm:col-span-2 lg:col-span-3"><label className="mb-1 block text-xs font-medium text-slate-600">Artículo</label><ArticuloCompra line={line} items={items} disabled={locked} onChange={(patch) => updateLine(line.key, patch)} /></div><label className="text-xs font-medium text-slate-600">Cantidad<input className={`${cls} mt-1`} type="number" min="0.01" step="0.01" value={line.quantity} onChange={(e) => updateLine(line.key, { quantity: e.target.value })} /></label><label className="text-xs font-medium text-slate-600">Costo unitario<input className={`${cls} mt-1`} type="number" min="0.01" step="0.01" value={line.unitValue} onChange={(e) => updateLine(line.key, { unitValue: e.target.value })} placeholder="0,00" /></label><label className="text-xs font-medium text-slate-600">Partida{line.item?.controla_partida ? " *" : " (si aplica)"}<input className={`${cls} mt-1`} value={line.partida} onChange={(e) => updateLine(line.key, { partida: e.target.value })} placeholder="Partida o serie" /></label></div></div>)}</div>
      <button type="button" className="inline-flex items-center gap-2 rounded-lg border border-blue-200 px-3 py-2 text-sm text-blue-700" onClick={() => { changed(); setLines((current) => [...current, newLine()]); }}><Plus className="h-4 w-4" />Agregar artículo</button>
      <label className="block text-sm font-medium">Observaciones<textarea className={`${cls} mt-1`} rows={2} value={header.notes} onChange={(e) => updateHeader("notes", e.target.value)} /></label>
    </fieldset>
    {errors.length > 0 && <ul className="mt-4 list-disc space-y-1 rounded-lg bg-amber-50 p-4 pl-8 text-sm text-amber-900">{errors.map((row, index) => <li key={index}>{row.message || row.detail || row.code}</li>)}</ul>}
    {validation?.warnings?.length > 0 && <ul className="mt-3 list-disc pl-5 text-xs text-amber-800">{validation.warnings.map((row, index) => <li key={index}>{row.message || row.code}</li>)}</ul>}
    <div className="mt-5 border-t pt-4"><div className="mb-3 flex flex-wrap justify-between gap-2 text-sm"><span>{lines.length} artículos · Depósito {header.depositCode} · SEPID</span><span className="font-semibold">Importe neto: {cantidadRepuesto(validation?.documentTotals?.netValue ?? total)}</span></div><p className="mb-4 text-xs text-slate-500">Los costos de este comprobante no cambian los costos ni los precios comerciales del catálogo. Las partidas distintas se cargan en renglones separados.</p><div className="flex flex-wrap justify-between gap-2"><Link aria-disabled={busy} onClick={(event) => { if (busy) event.preventDefault(); }} className="py-2 text-sm text-blue-700 underline" to="/ingresos/nuevo?tab=mercaderia">Abrir ingresos de mercadería</Link><div className="flex gap-2"><button type="button" disabled={busy} onClick={close} className="rounded-lg border px-4 py-2 text-sm">{entry || terminal ? "Cerrar" : "Cancelar"}</button>{!entry && <button type="button" disabled={busy} onClick={prepare} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">{busy ? "Preparando…" : createUncertain ? "Recuperar preparación" : "Preparar compra"}</button>}{entry && !terminal && (reviewOnly ? <button type="button" disabled={busy} onClick={verify} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">{busy ? "Consultando…" : "Verificar en Bejerman"}</button> : validation?.ok ? <button type="button" disabled={busy} onClick={emit} className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">{busy ? "Registrando…" : "Registrar en Bejerman"}</button> : <button type="button" disabled={busy} onClick={prepare} className="rounded-lg bg-blue-600 px-4 py-2 text-sm text-white disabled:opacity-50">Volver a validar</button>)}</div></div></div>
  </RepuestosDialog>;
}
