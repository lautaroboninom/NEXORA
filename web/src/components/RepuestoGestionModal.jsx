import { useEffect, useMemo, useState } from "react";
import RepuestosDialog from "./RepuestosDialog";
import RepuestoModeloBejerman from "./RepuestoModeloBejerman.jsx";
import { simboloStock } from "../lib/repuestos-unidades.js";
import {
  buscarArticulosBejerman,
  cantidadRepuesto,
  crearAltaBejermanRepuesto,
  getAltaBejermanRepuesto,
  registrarConteoRepuesto,
  verificarAltaBejermanRepuesto,
  vincularRepuestoBejerman,
} from "../lib/repuestos-api";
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

const subrubroTexto = (row) => row?.subrubro
  ? `Subrubro ${row.subrubro}${row.subrubro_nombre ? ` · ${row.subrubro_nombre}` : ""}`
  : "Sin subrubro en Bejerman";

function BuscadorVinculo({ item, codigo, setCodigo, disabled }) {
  const [query, setQuery] = useState(item.bejerman_vinculado ? "" : (item.nombre || ""));
  const [estado, setEstado] = useState({ loading: false, error: "", data: null, query: "" });

  async function buscar() {
    const texto = query.trim();
    if (texto.length < 2 || estado.loading) return;
    setEstado({ loading: true, error: "", data: null, query: texto });
    try {
      const data = await buscarArticulosBejerman(texto);
      setEstado({ loading: false, error: "", data, query: texto });
    } catch (e) {
      setEstado({ loading: false, error: e?.message || "No se pudo buscar en Bejerman.", data: null, query: texto });
    }
  }

  const resultados = estado.data?.resultados || [];
  return <div className="space-y-2">
    <label className="block text-sm font-medium">Buscar en Bejerman
      <div className="mt-1 flex gap-2">
        <input className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" value={query} disabled={disabled} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); buscar(); } }} placeholder="Código o descripción en Bejerman" autoFocus />
        <button type="button" onClick={buscar} disabled={disabled || estado.loading || query.trim().length < 2} className="shrink-0 rounded-lg border px-3 py-2 text-sm disabled:opacity-50">{estado.loading ? "Buscando…" : "Buscar"}</button>
      </div>
    </label>
    {estado.loading && <p className="text-xs text-slate-500">Leyendo el maestro de Bejerman; tarda unos segundos.</p>}
    {estado.error && <p role="alert" className="text-xs text-red-700">{estado.error}</p>}
    {estado.data && (resultados.length ? <>
      {resultados[0].parecido && <p className="text-xs text-amber-800">Ninguno tiene todas esas palabras: estos son los más parecidos.</p>}
      <ul className="max-h-56 divide-y overflow-auto rounded-lg border text-sm">
        {resultados.map((row) => {
          const otraFicha = row.ficha && row.ficha.id !== item.id;
          const elegido = codigo.trim() === row.codigo;
          return <li key={row.codigo} className={`flex items-center justify-between gap-2 p-2 ${elegido ? "bg-blue-50" : ""}`}>
            <div className="min-w-0">
              <span className="font-mono font-medium">{row.codigo}</span> · {row.nombre}
              <span className="block text-xs text-slate-500">{subrubroTexto(row)}</span>
              {otraFicha && <span className="block text-xs text-amber-800">Ya está vinculado a la ficha {row.ficha.codigo} · {row.ficha.nombre}.</span>}
            </div>
            {!otraFicha && <button type="button" disabled={disabled} onClick={() => setCodigo(row.codigo)} className={`shrink-0 rounded-lg border px-3 py-1 text-xs ${elegido ? "border-blue-600 bg-blue-600 text-white" : "border-blue-600 text-blue-700"}`}>{elegido ? "Elegido" : "Elegir"}</button>}
          </li>;
        })}
      </ul>
      {estado.data.total > resultados.length && <p className="text-xs text-slate-500">Hay {estado.data.total} coincidencias: agregá palabras para acotar.</p>}
    </> : <p className="text-xs text-amber-800">Ningún artículo de Bejerman coincide con «{estado.query}».</p>)}
    <label className="block text-sm font-medium">Código oficial de artículo<input className={cls} value={codigo} disabled={disabled} onChange={(e) => setCodigo(e.target.value)} required placeholder="Elegilo de la búsqueda o escribí el código exacto" /></label>
  </div>;
}

const ALTAS_PENDIENTES =["enviando", "incierto"];

function AltaBejerman({ item, busy, setBusy, onClose, onCreated }) {
  const [info, setInfo] = useState(null);
  const [infoError, setInfoError] = useState("");
  const [codigoModelo, setCodigoModelo] = useState("");
  const [modelo, setModelo] = useState(null);
  const [existente, setExistente] = useState(false);
  const [buscando, setBuscando] = useState(false);
  const [modeloError, setModeloError] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [error, setError] = useState("");
  const [aviso, setAviso] = useState("");

  useEffect(() => {
    let live = true;
    getAltaBejermanRepuesto(item.id)
      .then((value) => { if (live) { setInfo(value); setDescripcion(value?.nuevo?.descripcion || ""); } })
      .catch((e) => { if (live) setInfoError(e.message || "No se pudo preparar el alta en Bejerman."); });
    return () => { live = false; };
  }, [item.id]);

  async function buscar() {
    setBuscando(true); setModeloError(""); setModelo(null); setExistente(false);
    try {
      const value = await getAltaBejermanRepuesto(item.id, codigoModelo.trim());
      setModelo(value.modelo || null);
      setExistente(!!value.codigo_existente);
    } catch (e) { setModeloError(e.message || "No se pudo leer el artículo modelo."); }
    finally { setBuscando(false); }
  }

  async function enviar(accion) {
    if (busy) return;
    setBusy(true); setError(""); setAviso("");
    try {
      const value = await accion();
      if (value.estado === "confirmado") { await onCreated(value.repuesto); return; }
      setInfo((current) => ({ ...current, alta: value.alta }));
      setAviso(value.mensaje || "");
    } catch (e) { setError(e.message || "No se pudo completar el alta en Bejerman."); }
    finally { setBusy(false); }
  }

  if (infoError) return <p role="alert" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{infoError}</p>;
  if (!info) return <p className="text-sm text-slate-500">Preparando el alta…</p>;
  const largo = info.largo_descripcion || 50;
  const alta = info.alta;
  const pendiente = ALTAS_PENDIENTES.includes(alta?.estado);
  return <div className="space-y-4">
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
    {aviso && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{aviso}</p>}
    {pendiente ? <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
      <p>El alta del artículo <span className="font-mono">{alta.codigo}</span> se envió el {new Date(alta.updated_at || alta.created_at).toLocaleString("es-AR")}{alta.usuario ? ` (${alta.usuario})` : ""} y Bejerman no la confirmó. No la repitas: verificá si quedó registrada.</p>
      <div className="mt-3 flex justify-end gap-2"><button type="button" onClick={onClose} disabled={busy} className="rounded-lg border bg-white px-4 py-2 text-sm">Cerrar</button><button type="button" onClick={() => enviar(() => verificarAltaBejermanRepuesto(item.id))} disabled={busy} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">{busy ? "Verificando…" : "Verificar en Bejerman"}</button></div>
    </div> : <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); enviar(() => crearAltaBejermanRepuesto(item.id, { modelo: modelo.codigo, huella: modelo.huella, descripcion: descripcion.trim() })); }}>
      <p className="text-sm text-slate-600">Se crea el artículo <span className="font-mono font-medium text-slate-900">{info.nuevo.codigo}</span> en el subrubro {info.nuevo.subrubro_nombre ? `${info.nuevo.subrubro_nombre} (${info.nuevo.subrubro})` : info.nuevo.subrubro}. La clase, el proveedor, la moneda, el IVA y los controles de stock y de partida se copian del artículo modelo; los precios quedan en cero.</p>
      <label className="block text-sm font-medium">Descripción en Bejerman
        <input className={cls} value={descripcion} maxLength={largo} onChange={(e) => setDescripcion(e.target.value)} required />
        <span className="mt-1 block text-xs font-normal text-slate-500">{descripcion.length} de {largo} caracteres.</span>
      </label>
      <RepuestoModeloBejerman codigo={codigoModelo} onCodigoChange={(value) => { setCodigoModelo(value); setModelo(null); setExistente(false); }} onBuscar={buscar} modelo={modelo} loading={buscando} error={modeloError} />
      {existente && <p role="alert" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">El código {info.nuevo.codigo} ya existe en Bejerman: vinculalo desde «Ya existe en Bejerman».</p>}
      <div className="flex justify-end gap-2"><button type="button" onClick={onClose} disabled={busy} className="rounded-lg border px-4 py-2 text-sm">Cancelar</button><button disabled={busy || !modelo || existente || !descripcion.trim()} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">{busy ? "Creando…" : "Crear en Bejerman y vincular"}</button></div>
    </form>}
  </div>;
}

export default function RepuestoGestionModal({ item, mode, altaBejermanHabilitada = false, onClose, onUpdated }) {
  const usado = esRepuestoUsado(item);
  const vinculo = mode === "vinculo";
  const [vinculoModo, setVinculoModo] = useState("existente");
  const crearEnBejerman = vinculo && altaBejermanHabilitada && vinculoModo === "crear";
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

  const titulo = vinculo
    ? (altaBejermanHabilitada ? "Vincular o crear en Bejerman" : "Vincular artículo de Bejerman")
    : usado ? "Registrar conteo en el taller" : "Registrar conteo físico";
  const pestana = (value, label) => <button type="button" role="tab" aria-selected={vinculoModo === value} disabled={busy} onClick={() => { setVinculoModo(value); setError(""); }} className={`rounded-md px-3 py-1.5 ${vinculoModo === value ? "bg-blue-600 text-white" : "text-slate-700"}`}>{label}</button>;
  return <RepuestosDialog title={titulo} busy={busy} onClose={onClose}>
    <p className="mb-4 text-sm text-slate-600"><span className="font-medium text-slate-900">{item.nombre}</span><br />{codigoOficialRepuesto(item)}</p>
    {vinculo && altaBejermanHabilitada && <div role="tablist" className="mb-4 inline-flex gap-1 rounded-lg border p-1 text-sm">{pestana("existente", "Ya existe en Bejerman")}{pestana("crear", "Crear en Bejerman")}</div>}
    {error && <p role="alert" className="mb-3 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
    {crearEnBejerman ? <AltaBejerman item={item} busy={busy} setBusy={setBusy} onClose={onClose} onCreated={async (repuesto) => { await onUpdated?.(repuesto); onClose(); }} /> : result ? <Resultado result={result} onClose={onClose} /> : <form onSubmit={save} className="space-y-4">
      {vinculo ? <>
        <BuscadorVinculo item={item} codigo={codigo} setCodigo={setCodigo} disabled={busy} />
        <p className="text-xs text-slate-500">Se verifica el artículo en SEPID y que el código no pertenezca a otra ficha. Se conservan los costos comerciales de NEXORA.</p>
      </> : <>
        <p className="text-sm text-slate-600">{usado
          ? "Los usados sólo tienen stock en NEXORA: la cantidad que cargues pasa a ser el stock del taller."
          : item.controla_stock === false
            ? "Bejerman no controla stock de este artículo: el conteo queda registrado sin movimiento."
            : "La diferencia con lo esperado se registra en Bejerman como entrada o salida por conteo físico."}</p>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">Depósito<select className={cls} value={deposito} onChange={(e) => { setDeposito(e.target.value); setValores({}); }} disabled={usado}>{usado ? <option value="TALLER">Taller</option> : <><option value="VAL">VAL</option><option value="SAR">SAR</option></>}</select></label>
          {!porPartida && <label className="text-sm font-medium">Cantidad contada{simboloStock(item.unidad_medida) ? ` (${simboloStock(item.unidad_medida)})` : ""}<input type="number" min="0" step={usado ? "0.01" : "any"} className={cls} value={cantidad} onChange={(e) => setCantidad(e.target.value)} required /></label>}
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
