import { useMemo, useState } from "react";
import RepuestosDialog from "./RepuestosDialog";
import { cantidadRepuesto, registrarConteoRepuesto, vincularRepuestoBejerman } from "../lib/repuestos-api";
import { codigoOficialRepuesto, esRepuestoUsado, fechaLote, stockRepuesto } from "../lib/repuestos-inventario.js";
import { cantidadConSigno } from "../lib/repuestos-movimientos.js";

const cls = "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm";
const num = (value) => (value === "" || value == null ? null : Number(String(value).replace(",", ".")));
const hora = (value) => (value ? new Date(value).toLocaleString("es-AR") : "sin lectura");

function Resultado({ result, onClose }) {
  const ajustes = result.ajustes || [];
  let texto = "Conteo registrado sin diferencias: no hace falta ajustar el stock.";
  if (result.resultado === "ajuste_local") texto = `Stock del taller actualizado: ${cantidadRepuesto(result.stock_anterior)} → ${cantidadRepuesto(result.stock_nuevo)}.`;
  if (result.resultado === "sin_control_stock") texto = result.mensaje || "El artículo no controla stock en Bejerman: el conteo queda registrado sin movimiento.";
  if (result.resultado === "ajuste") {
    const partes = ajustes.map((row) => row.tipo === "ajuste_entrada" ? `una entrada (ENT) de ${cantidadConSigno(row.cantidad)}` : `una salida (SAL) de ${cantidadConSigno(-Number(row.cantidad))}`);
    texto = `Conteo registrado. Se generó ${partes.join(" y ")} en ${result.deposito}, con la causa de conteo físico.`;
  }
  return <div role="status">
    <p className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">{texto}</p>
    {result.resultado === "ajuste" && <p className="mt-2 text-sm text-slate-600">{result.emision_habilitada
      ? "El ajuste se registra en Bejerman en la próxima sincronización; mientras tanto el disponible ya lo considera. Su estado se ve en Movimientos."
      : "La emisión de ajustes por conteo está apagada en este entorno: el ajuste queda en «Movimientos pendientes» hasta habilitarla."}</p>}
    {(result.lineas || []).length > 1 && <div className="mt-3 max-h-48 overflow-auto text-xs">{result.lineas.map((row) => <div key={row.partida} className="flex justify-between gap-3 border-t py-1"><span className="font-mono">{row.partida}</span><span>Contado {cantidadRepuesto(row.contado)} · esperado {cantidadRepuesto(row.esperado)} · {cantidadConSigno(row.diferencia)}</span></div>)}</div>}
    <button type="button" onClick={onClose} className="mt-4 rounded-lg bg-blue-600 px-4 py-2 text-sm text-white">Cerrar</button>
  </div>;
}

function Esperado({ stock, contado }) {
  const legal = Number(stock.stock_bejerman ?? 0);
  const salidas = Number(stock.consumo_pendiente || 0);
  const ajustes = Number(stock.ajuste_pendiente || 0);
  const esperado = legal - salidas + ajustes;
  const diferencia = contado == null || Number.isNaN(contado) ? null : contado - esperado;
  return <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
    <div>Bejerman: <b>{cantidadRepuesto(stock.stock_bejerman)}</b> (leído {hora(stock.sincronizado_at)}){salidas ? ` · salidas pendientes ${cantidadRepuesto(salidas)}` : ""}{ajustes ? ` · ajustes pendientes ${cantidadConSigno(ajustes)}` : ""}</div>
    <div className="mt-1">Esperado en el estante: <b>{cantidadRepuesto(esperado)}</b>{diferencia != null && <> · Diferencia: <b className={diferencia > 0 ? "text-emerald-700" : diferencia < 0 ? "text-red-700" : ""}>{cantidadConSigno(diferencia)}</b></>}</div>
    {diferencia != null && <div className="mt-1">{diferencia > 0 ? "Se generará una entrada (ENT) en Bejerman." : diferencia < 0 ? "Se generará una salida (SAL) en Bejerman." : "Sin diferencia: no se genera movimiento."} NEXORA vuelve a calcularlo al guardar.</div>}
  </div>;
}

function ConteoPorPartida({ partidas, valores, setValores, nuevas, setNuevas }) {
  return <div className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-sm text-slate-600">Cargá lo que encontraste de cada partida. Las partidas que dejes vacías no se ajustan.</p><button type="button" className="text-xs text-blue-700 underline" onClick={() => setValores(Object.fromEntries(partidas.map((row) => [row.partida, String(Number(row.stock_bejerman ?? 0))])))}>Completar con el saldo de Bejerman</button></div>
    <div className="max-h-64 overflow-auto rounded-lg border">
      <table className="min-w-full text-xs">
        <thead><tr className="bg-slate-50 text-left text-slate-500"><th className="p-2">Partida</th><th className="p-2">Vto./ingreso</th><th className="p-2 text-right">Bejerman</th><th className="p-2">Contado</th></tr></thead>
        <tbody>
          {partidas.map((row) => <tr key={row.partida} className="border-t"><td className="p-2 font-mono">{row.partida}{row.usar_primero && <span className="ml-2 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] text-emerald-800">Más antigua</span>}</td><td className="p-2">{fechaLote(row.fecha_vto_ingreso) || "—"}</td><td className="p-2 text-right">{cantidadRepuesto(row.stock_bejerman)}</td><td className="p-2"><input aria-label={`Cantidad contada de la partida ${row.partida}`} type="number" min="0" step="1" className="w-24 rounded border px-2 py-1" value={valores[row.partida] ?? ""} onChange={(e) => setValores((current) => ({ ...current, [row.partida]: e.target.value }))} /></td></tr>)}
          {!partidas.length && <tr><td className="p-2 text-slate-500" colSpan={4}>Bejerman no tiene partidas con saldo en este depósito.</td></tr>}
        </tbody>
      </table>
    </div>
    {nuevas.map((row, index) => <div key={index} className="grid grid-cols-[1fr_7rem_auto] items-end gap-2"><label className="text-xs font-medium">Partida no registrada<input className={cls} value={row.partida} onChange={(e) => setNuevas((current) => current.map((item, i) => i === index ? { ...item, partida: e.target.value } : item))} placeholder="Código o serie de la partida" /></label><label className="text-xs font-medium">Contado<input type="number" min="0" step="1" className={cls} value={row.cantidad} onChange={(e) => setNuevas((current) => current.map((item, i) => i === index ? { ...item, cantidad: e.target.value } : item))} /></label><button type="button" className="mb-2 text-xs text-red-600 underline" onClick={() => setNuevas((current) => current.filter((_, i) => i !== index))}>Quitar</button></div>)}
    <button type="button" className="text-xs text-blue-700 underline" onClick={() => setNuevas((current) => [...current, { partida: "", cantidad: "" }])}>Agregar partida no registrada</button>
  </div>;
}

export default function RepuestoGestionModal({ item, mode, onClose, onUpdated }) {
  const usado = esRepuestoUsado(item);
  const vinculo = mode === "vinculo";
  const porPartida = !usado && !!item.controla_partida && item.controla_stock !== false;
  const [codigo, setCodigo] = useState(item.bejerman_vinculado ? codigoOficialRepuesto(item) : "");
  const [deposito, setDeposito] = useState(usado ? "TALLER" : "VAL");
  const [cantidad, setCantidad] = useState("");
  const [valores, setValores] = useState({});
  const [nuevas, setNuevas] = useState([]);
  const [nota, setNota] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const stock = stockRepuesto(item, deposito);
  const partidas = useMemo(() => (stock.partidas || []).filter((row) => Number(row.stock_bejerman || 0) !== 0), [stock.partidas]);

  function payload() {
    if (!porPartida) return { cantidad, deposito, nota: nota.trim() };
    const lineas = [
      ...partidas.filter((row) => (valores[row.partida] ?? "") !== "").map((row) => ({ partida: row.partida, cantidad: valores[row.partida] })),
      ...nuevas.filter((row) => row.partida.trim() && row.cantidad !== "").map((row) => ({ partida: row.partida.trim(), cantidad: row.cantidad })),
    ];
    if (!lineas.length) throw new Error("Cargá la cantidad contada de al menos una partida.");
    return { partidas: lineas, deposito, nota: nota.trim() };
  }

  async function save(event) {
    event.preventDefault(); if (busy) return;
    setBusy(true); setError("");
    try {
      const value = vinculo ? await vincularRepuestoBejerman(item.id, codigo.trim()) : await registrarConteoRepuesto(item.id, payload());
      await onUpdated?.(vinculo ? value : null);
      if (vinculo) onClose(); else setResult(value);
    } catch (e) { setError(e.message || "No se pudo guardar."); }
    finally { setBusy(false); }
  }

  const titulo = vinculo ? "Vincular artículo de Bejerman" : usado ? "Registrar conteo en el taller" : "Registrar conteo físico";
  return <RepuestosDialog title={titulo} busy={busy} onClose={onClose}>
    <p className="mb-4 text-sm text-slate-600"><span className="font-medium text-slate-900">{item.nombre}</span><br />{codigoOficialRepuesto(item)}</p>
    {error && <p role="alert" className="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
    {result ? <Resultado result={result} onClose={onClose} /> : <form onSubmit={save} className="space-y-4">
      {vinculo ? <>
        <label className="block text-sm font-medium">Código oficial de artículo<input className={cls} value={codigo} onChange={(e) => setCodigo(e.target.value)} required placeholder="Código exacto en Bejerman" /></label>
        <p className="text-xs text-slate-500">Se verifica el artículo en SEPID y que el código no pertenezca a otra ficha. Se conservan los costos comerciales de NEXORA.</p>
      </> : <>
        <p className="text-sm text-slate-600">{usado
          ? "Los usados sólo tienen stock en NEXORA: la cantidad que cargues pasa a ser el stock del taller."
          : item.controla_stock === false
            ? "Bejerman no controla stock de este artículo: el conteo queda registrado sin movimiento."
            : "La diferencia con lo esperado se registra en Bejerman como entrada o salida por conteo físico."}</p>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">Depósito<select className={cls} value={deposito} onChange={(e) => { setDeposito(e.target.value); setValores({}); }} disabled={usado}>{usado ? <option value="TALLER">Taller</option> : <><option value="VAL">VAL</option><option value="SAR">SAR</option></>}</select></label>
          {!porPartida && <label className="text-sm font-medium">Cantidad contada<input type="number" min="0" step={usado ? "0.01" : "any"} className={cls} value={cantidad} onChange={(e) => setCantidad(e.target.value)} required /></label>}
        </div>
        {porPartida && <ConteoPorPartida partidas={partidas} valores={valores} setValores={setValores} nuevas={nuevas} setNuevas={setNuevas} />}
        {usado && <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600">Stock en el taller: <b>{cantidadRepuesto(stock.stock_local ?? 0)}</b>{num(cantidad) != null && <> → <b>{cantidadRepuesto(num(cantidad))}</b> ({cantidadConSigno(num(cantidad) - Number(stock.stock_local ?? 0))})</>}</div>}
        {!usado && !porPartida && item.controla_stock !== false && <Esperado stock={stock} contado={num(cantidad)} />}
        <label className="block text-sm font-medium">Observación<textarea className={cls} rows={3} value={nota} onChange={(e) => setNota(e.target.value)} placeholder="Estante, diferencias encontradas o aclaraciones" /></label>
      </>}
      <div className="flex justify-end gap-2"><button type="button" onClick={onClose} disabled={busy} className="rounded-lg border px-4 py-2 text-sm">Cancelar</button><button disabled={busy} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">{busy ? "Guardando…" : vinculo ? "Verificar y vincular" : "Guardar conteo"}</button></div>
    </form>}
  </RepuestosDialog>;
}
