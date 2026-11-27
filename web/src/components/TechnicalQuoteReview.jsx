import { useEffect, useMemo, useRef, useState } from "react";
import { LaborHoursInput } from "./TechnicalInterventionEditor";
import { getTechnicalIntervention, reviewTechnicalLabor } from "../lib/api";
import { hoursTextFromMinutes, laborAmount, minutesFromHoursText } from "../lib/labor-hours";
import { formatMoney } from "../lib/ui-helpers";
import { esPorLargo, textoCantidad } from "../lib/repuestos-unidades";
import { chargePreview, normalizedLabor, technicalReviewView, technicalItemStatus } from "../lib/technical-quote-review";

const priceText = (value) => (value == null ? "" : String(value));

function AmountRow({ label, value, strong = false }) {
  return <div className={`flex items-baseline justify-between gap-3 text-sm ${strong ? "font-semibold" : ""}`}>
    <span>{label}</span><span className="whitespace-nowrap">{value}</span>
  </div>;
}

// Un renglón del cobro por trabajos: se tilda para cobrarlo y recién ahí se escribe su precio.
function ChargeRow({ name, label, checked, onCheck, price, onPrice, onCommit, invalid, note, disabled }) {
  return <li className="text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <label className="flex min-w-0 cursor-pointer items-start gap-2">
        <input type="checkbox" className="mt-0.5" checked={checked} disabled={disabled} onChange={(e) => onCheck(e.target.checked)} />
        <span className={`min-w-0 ${checked ? "" : "text-slate-500"}`}>{label}</span>
      </label>
      {checked
        ? <span className="flex items-center gap-1">$<input type="number" min="0" step="0.01" inputMode="decimal" aria-label={`Precio de ${name}`}
            className={`border rounded p-1 w-32 text-right ${invalid ? "border-red-400" : ""}`} placeholder="Sin precio" value={price}
            onChange={(e) => onPrice(e.target.value)} onBlur={onCommit}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } }} /></span>
        : <span className="text-xs text-slate-500">Sin cargo</span>}
    </div>
    {checked && note && <span className="block pl-6 text-xs text-slate-500">{note}</span>}
  </li>;
}

function catalogNote(text, catalog, format, { general = false } = {}) {
  const typed = String(text ?? "").trim();
  if (catalog == null) {
    return typed === "" ? (general ? "Sin tarifa general: escribí el importe para este presupuesto." : "Sin precio en el catálogo: cargalo para este presupuesto.") : "";
  }
  if (typed === "" || Number(typed) === Number(catalog)) return general ? `Tarifa general: ${format(catalog)}.` : "";
  return general
    ? `Tarifa general: ${format(catalog)}. Si borrás el importe, se usa esa.`
    : `Precio del catálogo: ${format(catalog)}. Si borrás el importe, se usa ese.`;
}

function TechnicalItems({ title, items, observations }) {
  if (!Array.isArray(items)) return null;
  return <div className="text-sm">
    {title && <strong>{title}</strong>}
    {items.length > 0 ? <ul className="list-disc ml-5 space-y-2 mt-2">{items.map((row, index) => <li key={row.id ?? index}>
      <span className="font-medium">{row.tipo === "repuesto" ? (row.codigo ? `Repuesto ${row.codigo}: ` : "Repuesto: ") : "Trabajo: "}{row.descripcion}</span>
      <span className="block text-slate-600">{row.tipo === "repuesto" && esPorLargo(row.unidad_medida) ? <>Largo: {textoCantidad(Math.max(Number(row.cantidad_prevista) || 0, Number(row.cantidad_realizada) || 0), row.unidad_medida)} · </> : row.tipo === "repuesto" && Math.max(Number(row.cantidad_prevista) || 0, Number(row.cantidad_realizada) || 0) > 1 && <>Cantidad: {Math.max(Number(row.cantidad_prevista) || 0, Number(row.cantidad_realizada) || 0)} · </>}{technicalItemStatus(row)}</span>
      {row.observaciones && <p className="whitespace-pre-wrap">{row.observaciones}</p>}
    </li>)}</ul> : <p className="mt-2 text-slate-600">Sin trabajos ni repuestos cargados.</p>}
    {observations && <p className="whitespace-pre-wrap mt-3"><strong>Observaciones generales: </strong>{observations}</p>}
  </div>;
}
function sameTechnicalSummary(currentItems, currentObservations, savedItems, savedObservations) {
  if (!Array.isArray(currentItems) || !Array.isArray(savedItems)) return false;
  const summary = (items, observations) => ({
    observations: String(observations || ""),
    items: items.map((row) => {
      const quantity = Math.max(Number(row.cantidad_prevista) || 0, Number(row.cantidad_realizada) || 0);
      return {
        tipo: row.tipo,
        codigo: row.tipo === "repuesto" ? String(row.codigo || "") : "",
        descripcion: String(row.descripcion || ""),
        // Un largo cuenta siempre: 7 cm son 0,07 m y la regla «más de 1» no lo vería cambiar.
        cantidad: row.tipo === "repuesto" && (esPorLargo(row.unidad_medida) || quantity > 1) ? quantity : null,
        estado: technicalItemStatus(row),
        observaciones: String(row.observaciones || ""),
      };
    }),
  });
  return JSON.stringify(summary(currentItems, currentObservations)) === JSON.stringify(summary(savedItems, savedObservations));
}
// `part` elige qué mostrar: "avance" (lo que cargó el técnico), "cobro" (horas o trabajos)
// o "todo". El presupuesto los muestra en bloques separados, con los repuestos en el medio.
export default function TechnicalQuoteReview({ part = "todo", ingresoId, quote, editable, onUpdated, onError, onVersion, canCreateVersion, money }) {
  const info = quote?.technical;
  const rawLabor = info?.labor_snapshot;
  const labor = useMemo(() => normalizedLabor(rawLabor), [rawLabor]);
  const hasTechnical = Boolean(info);
  const showProgress = part !== "cobro";
  const showLabor = part !== "avance";
  const [currentTechnical, setCurrentTechnical] = useState({ data: null, loading: false, error: "" });
  const [hours, setHours] = useState("0");
  const [bonificarReparacion, setBonificarReparacion] = useState(false);
  const [mode, setMode] = useState("horas");
  const [prices, setPrices] = useState({});
  const [charged, setCharged] = useState({});
  const [feeCharged, setFeeCharged] = useState(false);
  const [feePrice, setFeePrice] = useState("");
  const [busy, setBusy] = useState(false);
  const lastLabor = useRef({ quoteId: null, labor: null });
  useEffect(() => {
    // Al llegar un cálculo nuevo de la misma versión se conserva lo que se está escribiendo
    // y todavía no se guardó; otra versión se muestra tal como quedó.
    const previous = lastLabor.current.quoteId === quote?.quote_id ? lastLabor.current.labor : null;
    lastLabor.current = { quoteId: quote?.quote_id, labor };
    const previousHours = hoursTextFromMinutes(previous?.minutos_presupuestados ?? 0);
    setHours((current) => (previous && current !== previousHours ? current : hoursTextFromMinutes(labor?.minutos_presupuestados ?? 0)));
    setBonificarReparacion(Boolean(labor?.bonificar_reparacion));
    setMode(labor?.modo_cobro === "trabajos" ? "trabajos" : "horas");
    setPrices((current) => Object.fromEntries((labor?.trabajos || []).map((row) => {
      const before = previous?.trabajos?.find((old) => old.technical_item_id === row.technical_item_id);
      const local = current[row.technical_item_id];
      return [row.technical_item_id, before && local !== undefined && local !== priceText(before.precio) ? local : priceText(row.precio)];
    })));
    setCharged(Object.fromEntries((labor?.trabajos || []).map((row) => [row.technical_item_id, row.cobrar !== false])));
    setFeeCharged(Boolean(labor?.diagnostico?.cobrar));
    setFeePrice((current) => (previous?.diagnostico && current !== priceText(previous.diagnostico.precio) ? current : priceText(labor?.diagnostico?.precio)));
  }, [labor]);
  useEffect(() => {
    if (!hasTechnical || !showProgress) {
      setCurrentTechnical({ data: null, loading: false, error: "" });
      return undefined;
    }
    let active = true;
    setCurrentTechnical({ data: null, loading: true, error: "" });
    getTechnicalIntervention(ingresoId)
      .then((data) => { if (active) setCurrentTechnical({ data, loading: false, error: "" }); })
      .catch((error) => {
        if (active) setCurrentTechnical({ data: null, loading: false, error: error?.message || "No se pudo cargar la intervención técnica actual." });
      });
    return () => { active = false; };
  }, [ingresoId, hasTechnical, showProgress, quote]);
  if (!info) return null;
  const view = technicalReviewView(info, currentTechnical.data);
  const snapshotMatchesCurrent = Boolean(
    view.snapshotItems && currentTechnical.data &&
    sameTechnicalSummary(view.currentItems, currentTechnical.data.observaciones, view.snapshotItems, info.technical_snapshot.observaciones)
  );
  const works = labor?.trabajos || [];
  const fee = labor?.diagnostico || null;
  const format = money || formatMoney;
  const parts = Number(quote.tot_repuestos || 0);
  const minutes = minutesFromHoursText(hours);
  const hoursAmount = labor?.tarifa_pendiente ? null : laborAmount(minutes, labor?.primera_hora, labor?.hora_adicional, labor?.hora_desde_septima);
  const preview = chargePreview(works, prices, charged, fee, feeCharged, feePrice);

  async function save(changes = {}) {
    if (!editable) return false;
    const payload = { bonificar_reparacion: changes.bonificarReparacion ?? bonificarReparacion };
    if (labor) {
      const nextMinutes = minutesFromHoursText(changes.hours ?? hours);
      if (nextMinutes === null) {
        onError("Ingresá las horas de trabajo, por ejemplo 1,5.");
        return false;
      }
      const edited = {};
      for (const row of works) {
        const text = String(prices[row.technical_item_id] ?? "").trim();
        if (text === priceText(row.precio)) continue;
        if (text !== "" && !(Number(text) >= 0)) {
          onError(`Revisá el precio de «${row.descripcion}».`);
          return false;
        }
        edited[row.technical_item_id] = text === "" ? null : text;
      }
      const nextCharged = changes.charged ?? charged;
      Object.assign(payload, {
        modo_cobro: changes.mode ?? mode,
        minutos_presupuestados: nextMinutes,
        precios_trabajos: edited,
        cobrar_trabajos: Object.fromEntries(works.map((row) => [row.technical_item_id, nextCharged[row.technical_item_id] ?? row.cobrar !== false])),
      });
      if (fee) {
        const text = String(feePrice).trim();
        if (text !== "" && !(Number(text) >= 0)) {
          onError("Revisá el importe de diagnóstico y limpieza.");
          return false;
        }
        payload.cobrar_diagnostico = changes.feeCharged ?? feeCharged;
        if (text !== priceText(fee.precio)) payload.precio_diagnostico = text === "" ? null : text;
      }
    }
    setBusy(true);
    try {
      onError("");
      onUpdated(await reviewTechnicalLabor(ingresoId, payload));
      return true;
    } catch (error) {
      onError(error.message);
      return false;
    } finally {
      setBusy(false);
    }
  }
  function choose(next) {
    setMode(next);
    save({ mode: next });
  }
  function chargeWork(id, checked) {
    const previous = charged;
    const next = { ...charged, [id]: checked };
    setCharged(next);
    save({ charged: next }).then((saved) => { if (!saved) setCharged(previous); });
  }
  function chargeFee(checked) {
    setFeeCharged(checked);
    save({ feeCharged: checked }).then((saved) => { if (!saved) setFeeCharged(!checked); });
  }
  const hoursChanged = minutes !== labor?.minutos_presupuestados;
  const priceChanged = (row) => String(prices[row.technical_item_id] ?? "").trim() !== priceText(row.precio);
  const feeChanged = fee && String(feePrice).trim() !== priceText(fee.precio);
  const worksAmount = preview.amount != null
    ? format(preview.amount)
    : bonificarReparacion
      ? "No requieren precio para esta versión"
      : preview.missing === 1 ? "Falta 1 precio" : `Faltan ${preview.missing} precios`;
  const card = (selected) => `min-w-0 rounded-lg border-2 bg-white p-4 flex flex-col gap-3 ${selected ? "border-blue-600 shadow-sm" : "border-slate-200"}`;
  const rateText = labor?.primera_hora != null
    ? `Tarifa${labor.alcance_tarifa ? ` (${labor.alcance_tarifa})` : ""}: primera hora ${format(labor.primera_hora)} · de la 2.ª a la 6.ª ${format(labor.hora_adicional)} · desde la 7.ª ${format(labor.hora_desde_septima ?? labor.hora_adicional)}`
    : "";

  return <div className="min-w-0 max-w-full space-y-4">
    {showProgress && <>
      {info.requiere_actualizacion && <p role="alert" className="text-amber-900">Hay cambios técnicos pendientes de incorporar a esta versión.</p>}
      {info.submitted_revision !== info.scope_revision && <p className="text-amber-900">El técnico todavía debe confirmar el envío de la carga actualizada.</p>}
      <div className={`rounded border p-3 space-y-2 ${view.pending ? "border-amber-200 bg-amber-50" : "border-slate-200 bg-slate-50"}`}>
        <p className="font-semibold">{view.pending ? "Carga del técnico pendiente de incorporar a esta versión" : "Avance del técnico"}</p>
        <p className="text-xs text-slate-700">{view.pending
          ? "Tiene cambios que todavía no forman parte de este presupuesto."
          : snapshotMatchesCurrent
            ? "Coincide con el alcance técnico guardado en esta versión."
            : "Puede haber cambiado desde que se guardó el presupuesto. El alcance guardado se puede consultar abajo."}</p>
        {currentTechnical.loading && <p className="text-sm text-slate-600">Cargando la carga técnica actual...</p>}
        {currentTechnical.error && <p role="alert" className="text-sm text-red-800">{currentTechnical.error}</p>}
        {currentTechnical.data && <TechnicalItems items={view.currentItems} observations={currentTechnical.data.observaciones} />}
      </div>
      {view.snapshotItems && !snapshotMatchesCurrent && <details className="rounded border border-slate-200 p-3 text-sm">
        <summary className="cursor-pointer font-medium">Ver el alcance guardado en esta versión</summary>
        <p className="mt-2 text-slate-600">Este es el detalle que quedó asociado al presupuesto al guardar la versión.</p>
        <div className="mt-2"><TechnicalItems title="Alcance guardado" items={view.snapshotItems} observations={info.technical_snapshot.observaciones} /></div>
      </details>}
      {/* Sobre lo emitido o aprobado solo se arma otra versión si el técnico envió una ampliación; si no, se anula primero. */}
      {canCreateVersion && !editable && quote.can_create_new_version && <button type="button" className="rounded bg-slate-700 text-white px-3 py-2" onClick={onVersion}>Crear nueva versión para revisión</button>}
    </>}

    {showLabor && <div className={`rounded border p-3 ${bonificarReparacion ? "border-amber-300 bg-amber-50" : "border-slate-200 bg-white"}`}>
      <label className="flex items-start gap-2 cursor-pointer">
        <input type="checkbox" disabled={!editable || busy} checked={bonificarReparacion}
          onChange={(e) => { const checked = e.target.checked; const previous = bonificarReparacion; setBonificarReparacion(checked); save({ bonificarReparacion: checked }).then((saved) => { if (!saved) setBonificarReparacion(previous); }); }} />
        <span>
          <span className="block font-medium">Bonificar reparación</span>
          <span className="block text-sm text-slate-600">Deja todo el presupuesto en $0, repuestos incluidos: por ejemplo, para un equipo en garantía. Sirve para cualquier reparación, incluso fuera de garantía.</span>
          {labor?.garantia && <span className="block text-sm font-medium text-amber-900">Este equipo tiene {labor.garantia}.</span>}
        </span>
      </label>
      {bonificarReparacion && <p role="status" className="mt-2 text-sm text-amber-900">El presupuesto queda en $0. Los costos netos de los repuestos se conservan para el análisis financiero.</p>}
    </div>}

    {showLabor && labor && <fieldset className="min-w-0 space-y-3" disabled={!editable || bonificarReparacion}>
      <legend className="sr-only">Forma de cobro</legend>
      <p className="text-sm text-slate-700">Elegí cómo se cobra. En las dos se suman los repuestos y el presupuesto toma la opción marcada.</p>
      {labor.sin_falla && <p className="text-sm text-slate-700">Orden sin falla: de entrada se cobra solo el diagnóstico y limpieza. Tildá los trabajos que también se cobran, como una calibración o un mantenimiento preventivo, o destildá todo para cobrar solo los repuestos.</p>}
      <div className="grid gap-3 md:grid-cols-2">
        <div className={card(mode === "horas")}>
          <label className="flex items-start gap-2 cursor-pointer">
            <input type="radio" className="mt-1" name={`forma-cobro-${ingresoId}`} checked={mode === "horas"} disabled={busy} onChange={() => choose("horas")} />
            <span><span className="block font-semibold">Por horas y repuestos</span><span className="block text-sm text-slate-600">La mano de obra sale de las horas de trabajo y la tarifa del equipo.</span></span>
          </label>
          <LaborHoursInput label="Horas de trabajo" value={hours} onChange={setHours} onBlur={() => { if (hoursChanged) save(); }} disabled={!editable} />
          <AmountRow label={bonificarReparacion ? "Mano de obra antes de bonificar" : "Mano de obra"} value={hoursAmount != null ? format(hoursAmount) : "—"} />
          {rateText && <p className="text-xs text-slate-600">{rateText}</p>}
          {labor.tarifa_pendiente && !bonificarReparacion && <p className="text-sm text-red-800">Falta la tarifa de este equipo. Cargala en «Trabajos, tarifas y solicitudes de alta».</p>}
          <AmountRow label={bonificarReparacion ? "Repuestos bonificados" : "Repuestos"} value={bonificarReparacion ? format(0) : format(parts)} />
          <div className="border-t pt-2"><AmountRow strong label={bonificarReparacion ? "Total para el cliente" : "Total sin IVA"} value={bonificarReparacion ? format(0) : (hoursAmount != null ? format(hoursAmount + parts) : "—")} /></div>
        </div>
        <div className={card(mode === "trabajos")}>
          <label className="flex items-start gap-2 cursor-pointer">
            <input type="radio" className="mt-1" name={`forma-cobro-${ingresoId}`} checked={mode === "trabajos"} disabled={busy} onChange={() => choose("trabajos")} />
            <span><span className="block font-semibold">Por trabajos y repuestos</span><span className="block text-sm text-slate-600">Se cobra cada trabajo tildado, con el precio que le pongas. Las horas quedan registradas, pero no se cobran.</span></span>
          </label>
          {fee || works.length ? <ul className="space-y-2">
            {fee && <ChargeRow name="diagnóstico y limpieza" label="Diagnóstico y limpieza" checked={feeCharged} onCheck={chargeFee} disabled={busy}
              price={feePrice} onPrice={setFeePrice} onCommit={() => { if (feeChanged) save(); }} invalid={preview.feeCents == null}
              note={catalogNote(feePrice, fee.precio_catalogo, format, { general: true })} />}
            {preview.lines.map((row) => {
              const quantity = Number(row.cantidad);
              const text = prices[row.technical_item_id] ?? "";
              return <ChargeRow key={row.technical_item_id} name={row.descripcion} label={<>{row.descripcion}{quantity > 1 && ` × ${quantity}`}</>}
                checked={row.cobrar} onCheck={(checked) => chargeWork(row.technical_item_id, checked)} disabled={busy}
                price={text} onPrice={(value) => setPrices((current) => ({ ...current, [row.technical_item_id]: value }))}
                onCommit={() => { if (priceChanged(row)) save(); }} invalid={row.cents == null}
                note={catalogNote(text, row.precio_catalogo, format)} />;
            })}
          </ul> : <p className="text-sm text-slate-600">La carga técnica no tiene trabajos.</p>}
          {preview.count === 0 && <p className="text-xs text-slate-600">No se cobra ningún trabajo: el presupuesto cobra solo los repuestos.</p>}
          <AmountRow label={bonificarReparacion ? "Trabajos antes de bonificar" : "Trabajos"} value={worksAmount} />
          <AmountRow label={bonificarReparacion ? "Repuestos bonificados" : "Repuestos"} value={bonificarReparacion ? format(0) : format(parts)} />
          <div className="border-t pt-2"><AmountRow strong label={bonificarReparacion ? "Total para el cliente" : "Total sin IVA"} value={bonificarReparacion ? format(0) : (preview.amount != null ? format(preview.amount + parts) : "—")} /></div>
        </div>
      </div>
    </fieldset>}

    {showLabor && labor && editable && <div className="flex flex-wrap items-center gap-3">
      <button type="button" disabled={busy} className="rounded border bg-white px-3 py-2 text-sm" onClick={() => save()}>Actualizar cálculo</button>
      <span className="text-xs text-slate-600">{busy ? "Guardando…" : "Se guarda solo. Usá el botón si cambiaste una tarifa o un precio del catálogo."}</span>
    </div>}
    {/* El motivo que impide emitir se muestra en la barra de acciones del presupuesto, junto a «Emitir». */}
  </div>;
}
