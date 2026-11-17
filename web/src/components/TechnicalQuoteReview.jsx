import { useEffect, useRef, useState } from "react";
import { LaborHoursInput } from "./TechnicalInterventionEditor";
import { getTechnicalIntervention, reviewTechnicalLabor } from "../lib/api";
import { hoursTextFromMinutes, laborAmount, minutesFromHoursText } from "../lib/labor-hours";
import { formatMoney } from "../lib/ui-helpers";
import { technicalReviewView, technicalItemStatus } from "../lib/technical-quote-review";

const priceText = (value) => (value == null ? "" : String(value));
const toCents = (value) => Math.round(Number(value) * 100);

function workPreview(rows, prices) {
  // Un precio vacío vuelve al del catálogo, como al guardar.
  const lines = rows.map((row) => {
    const text = String(prices[row.technical_item_id] ?? "").trim();
    const value = text === "" ? row.precio_catalogo : text;
    const valid = value != null && value !== "" && Number.isFinite(Number(value)) && Number(value) >= 0;
    return { ...row, cents: valid ? Math.round(Number(row.cantidad) * toCents(value)) : null };
  });
  const missing = lines.filter((row) => row.cents == null).length;
  return { lines, missing, amount: missing ? null : lines.reduce((sum, row) => sum + row.cents, 0) / 100 };
}

function AmountRow({ label, value, strong = false }) {
  return <div className={`flex items-baseline justify-between gap-3 text-sm ${strong ? "font-semibold" : ""}`}>
    <span>{label}</span><span className="whitespace-nowrap">{value}</span>
  </div>;
}

function TechnicalItems({ title, items, observations }) {
  if (!Array.isArray(items)) return null;
  return <div className="text-sm">
    {title && <strong>{title}</strong>}
    {items.length > 0 ? <ul className="list-disc ml-5 space-y-2 mt-2">{items.map((row, index) => <li key={row.id ?? index}>
      <span className="font-medium">{row.tipo === "repuesto" ? (row.codigo ? `Repuesto ${row.codigo}: ` : "Repuesto: ") : "Trabajo: "}{row.descripcion}</span>
      <span className="block text-slate-600">{row.tipo === "repuesto" && Math.max(Number(row.cantidad_prevista) || 0, Number(row.cantidad_realizada) || 0) > 1 && <>Cantidad: {Math.max(Number(row.cantidad_prevista) || 0, Number(row.cantidad_realizada) || 0)} · </>}{technicalItemStatus(row)}</span>
      {row.observaciones && <p className="whitespace-pre-wrap">{row.observaciones}</p>}
    </li>)}</ul> : <p className="mt-2 text-slate-600">Sin trabajos ni repuestos cargados.</p>}
    {observations && <p className="whitespace-pre-wrap mt-3"><strong>Observaciones generales: </strong>{observations}</p>}
  </div>;
}
export default function TechnicalQuoteReview({ ingresoId, quote, editable, onUpdated, onError, onVersion, canCreateVersion, money }) {
  const info = quote?.technical;
  const labor = info?.labor_snapshot;
  const hasTechnical = Boolean(info);
  const [currentTechnical, setCurrentTechnical] = useState({ data: null, loading: false, error: "" });
  const [hours, setHours] = useState("0");
  const [bonified, setBonified] = useState(false);
  const [mode, setMode] = useState("horas");
  const [prices, setPrices] = useState({});
  const [busy, setBusy] = useState(false);
  const lastLabor = useRef({ quoteId: null, labor: null });
  useEffect(() => {
    // Al llegar un cálculo nuevo de la misma versión se conserva lo que se está escribiendo
    // y todavía no se guardó; otra versión se muestra tal como quedó.
    const previous = lastLabor.current.quoteId === quote?.quote_id ? lastLabor.current.labor : null;
    lastLabor.current = { quoteId: quote?.quote_id, labor };
    const previousHours = hoursTextFromMinutes(previous?.minutos_presupuestados ?? 0);
    setHours((current) => (previous && current !== previousHours ? current : hoursTextFromMinutes(labor?.minutos_presupuestados ?? 0)));
    setBonified(labor?.bonificado ?? false);
    setMode(labor?.modo_cobro === "trabajos" ? "trabajos" : "horas");
    setPrices((current) => Object.fromEntries((labor?.trabajos || []).map((row) => {
      const before = previous?.trabajos?.find((old) => old.technical_item_id === row.technical_item_id);
      const local = current[row.technical_item_id];
      return [row.technical_item_id, before && local !== undefined && local !== priceText(before.precio) ? local : priceText(row.precio)];
    })));
  }, [labor]);
  useEffect(() => {
    if (!hasTechnical) {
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
  }, [ingresoId, hasTechnical, quote]);
  if (!info) return null;
  const view = technicalReviewView(info, currentTechnical.data);
  const works = labor?.trabajos || [];
  const format = money || formatMoney;
  const parts = Number(quote.tot_repuestos || 0);
  const minutes = minutesFromHoursText(hours);
  const hoursAmount = labor?.tarifa_pendiente ? null : laborAmount(minutes, labor?.primera_hora, labor?.hora_adicional, labor?.hora_desde_septima);
  const preview = workPreview(works, prices);

  async function save(changes = {}) {
    if (!editable || !labor) return;
    const nextMinutes = labor.sin_falla ? labor.minutos_presupuestados : minutesFromHoursText(changes.hours ?? hours);
    if (nextMinutes === null) {
      onError("Ingresá las horas de trabajo, por ejemplo 1,5.");
      return;
    }
    const edited = {};
    for (const row of works) {
      const text = String(prices[row.technical_item_id] ?? "").trim();
      if (text === priceText(row.precio)) continue;
      if (text !== "" && !(Number(text) >= 0)) {
        onError(`Revisá el precio de «${row.descripcion}».`);
        return;
      }
      edited[row.technical_item_id] = text === "" ? null : text;
    }
    setBusy(true);
    try {
      onError("");
      onUpdated(await reviewTechnicalLabor(ingresoId, {
        modo_cobro: changes.mode ?? mode,
        minutos_presupuestados: nextMinutes,
        bonificado: changes.bonified ?? bonified,
        precios_trabajos: edited,
      }));
    } catch (error) {
      onError(error.message);
    } finally {
      setBusy(false);
    }
  }
  function choose(next) {
    setMode(next);
    save({ mode: next });
  }
  const hoursChanged = minutes !== labor?.minutos_presupuestados;
  const priceChanged = (row) => String(prices[row.technical_item_id] ?? "").trim() !== priceText(row.precio);
  const card = (selected) => `min-w-0 rounded-lg border-2 bg-white p-4 flex flex-col gap-3 ${selected ? "border-blue-600 shadow-sm" : "border-slate-200"}`;
  const rateText = labor?.primera_hora != null
    ? `Tarifa${labor.alcance_tarifa ? ` (${labor.alcance_tarifa})` : ""}: primera hora ${format(labor.primera_hora)} · de la 2.ª a la 6.ª ${format(labor.hora_adicional)} · desde la 7.ª ${format(labor.hora_desde_septima ?? labor.hora_adicional)}`
    : "";

  return <section className="min-w-0 max-w-full rounded-lg border border-blue-200 bg-blue-50 p-4 mb-4 space-y-4">
    <h3 className="font-semibold">Revisión de la carga técnica</h3>
    {info.requiere_actualizacion && <p role="alert" className="text-amber-900">Hay cambios técnicos pendientes de incorporar a esta versión.</p>}
    {info.submitted_revision !== info.scope_revision && <p className="text-amber-900">El técnico todavía debe confirmar el envío de la carga actualizada.</p>}
    <div className={`rounded border p-3 space-y-2 ${view.pending ? "border-amber-200 bg-amber-50" : "border-blue-200 bg-white"}`}>
      <p className="font-semibold">{view.pending ? "Carga técnica actual pendiente de incorporar a esta versión" : "Avance actual de la intervención técnica"}</p>
      <p className="text-xs text-slate-700">{view.pending ? "La carga actual contiene cambios que aún no forman parte del presupuesto seleccionado." : "El avance puede haber cambiado desde que se guardó el presupuesto."}</p>
      {currentTechnical.loading && <p className="text-sm text-slate-600">Cargando la carga técnica actual...</p>}
      {currentTechnical.error && <p role="alert" className="text-sm text-red-800">{currentTechnical.error}</p>}
      {currentTechnical.data && <TechnicalItems items={view.currentItems} observations={currentTechnical.data.observaciones} />}
    </div>
    {view.snapshotItems && <details className="rounded border border-blue-200 bg-white p-3 text-sm">
      <summary className="cursor-pointer font-medium">Alcance técnico del presupuesto seleccionado al guardar la versión</summary>
      <div className="mt-2"><TechnicalItems items={view.snapshotItems} observations={info.technical_snapshot.observaciones} /></div>
    </details>}

    {labor && labor.sin_falla && <div className="rounded-lg border-2 border-blue-600 bg-white p-4 space-y-2">
      <p className="font-semibold">Diagnóstico y limpieza sin falla</p>
      <p className="text-sm">Tarifa general: {labor.tarifa_diagnostico != null ? format(labor.tarifa_diagnostico) : "pendiente"}</p>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={!editable || busy} checked={bonified} onChange={(e) => { setBonified(e.target.checked); save({ bonified: e.target.checked }); }} />Bonificar diagnóstico y limpieza</label>
      <AmountRow label="Repuestos" value={format(parts)} />
      <div className="border-t pt-2"><AmountRow strong label="Total sin IVA" value={labor.tarifa_diagnostico != null ? format((bonified ? 0 : Number(labor.tarifa_diagnostico)) + parts) : "—"} /></div>
    </div>}

    {labor && !labor.sin_falla && <fieldset className="min-w-0 space-y-3" disabled={!editable}>
      <legend className="font-semibold">Forma de cobro</legend>
      <p className="text-sm text-slate-700">Elegí cómo se cobra esta reparación. En las dos formas se suman los repuestos, y el presupuesto toma la opción marcada.</p>
      <div className="grid gap-3 md:grid-cols-2">
        <div className={card(mode === "horas")}>
          <label className="flex items-start gap-2 cursor-pointer">
            <input type="radio" className="mt-1" name={`forma-cobro-${ingresoId}`} checked={mode === "horas"} disabled={busy} onChange={() => choose("horas")} />
            <span><span className="block font-semibold">Por horas y repuestos</span><span className="block text-sm text-slate-600">La mano de obra sale de las horas de trabajo y la tarifa del equipo.</span></span>
          </label>
          <LaborHoursInput label="Horas de trabajo" value={hours} onChange={setHours} onBlur={() => { if (hoursChanged) save(); }} disabled={!editable} />
          <AmountRow label="Mano de obra" value={hoursAmount != null ? format(hoursAmount) : "—"} />
          {rateText && <p className="text-xs text-slate-600">{rateText}</p>}
          {labor.tarifa_pendiente && <p className="text-sm text-red-800">Falta la tarifa de este equipo. Cargala en «Trabajos, tarifas y solicitudes de alta».</p>}
          <AmountRow label="Repuestos" value={format(parts)} />
          <div className="border-t pt-2"><AmountRow strong label="Total sin IVA" value={hoursAmount != null ? format(hoursAmount + parts) : "—"} /></div>
        </div>
        <div className={card(mode === "trabajos")}>
          <label className="flex items-start gap-2 cursor-pointer">
            <input type="radio" className="mt-1" name={`forma-cobro-${ingresoId}`} checked={mode === "trabajos"} disabled={busy} onChange={() => choose("trabajos")} />
            <span><span className="block font-semibold">Por trabajos y repuestos</span><span className="block text-sm text-slate-600">Cada trabajo realizado suma su precio. Las horas quedan registradas, pero no se cobran.</span></span>
          </label>
          {works.length ? <ul className="space-y-2">{preview.lines.map((row) => {
            const quantity = Number(row.cantidad);
            const text = prices[row.technical_item_id] ?? "";
            return <li key={row.technical_item_id} className="text-sm">
              <label className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-w-0">{row.descripcion}{quantity > 1 && ` × ${quantity}`}</span>
                <span className="flex items-center gap-1">$<input type="number" min="0" step="0.01" inputMode="decimal" aria-label={`Precio de ${row.descripcion}`}
                  className={`border rounded p-1 w-32 text-right ${row.cents == null ? "border-red-400" : ""}`} placeholder="Sin precio" value={text}
                  onChange={(e) => setPrices((current) => ({ ...current, [row.technical_item_id]: e.target.value }))}
                  onBlur={() => { if (priceChanged(row)) save(); }}
                  onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } }} /></span>
              </label>
              {row.precio_catalogo == null
                ? String(text).trim() === "" && <span className="block text-xs text-slate-500">Sin precio en el catálogo: cargalo para este presupuesto.</span>
                : String(text).trim() !== "" && Number(text) !== Number(row.precio_catalogo) && <span className="block text-xs text-slate-500">Precio del catálogo: {format(row.precio_catalogo)}. Si borrás el importe, se usa ese.</span>}
            </li>;
          })}</ul> : <p className="text-sm text-slate-600">La carga técnica no tiene trabajos.</p>}
          <AmountRow label="Trabajos" value={preview.amount != null ? format(preview.amount) : (preview.missing === 1 ? "Falta 1 precio" : `Faltan ${preview.missing} precios`)} />
          <AmountRow label="Repuestos" value={format(parts)} />
          <div className="border-t pt-2"><AmountRow strong label="Total sin IVA" value={preview.amount != null ? format(preview.amount + parts) : "—"} /></div>
        </div>
      </div>
    </fieldset>}

    {labor && editable && <div className="flex flex-wrap items-center gap-3">
      <button type="button" disabled={busy} className="rounded border bg-white px-3 py-2 text-sm" onClick={() => save()}>Actualizar cálculo</button>
      <span className="text-xs text-slate-600">{busy ? "Guardando…" : "Los cambios se guardan solos. Usá el botón después de cambiar una tarifa o un precio del catálogo."}</span>
    </div>}
    {editable && info.motivo_bloqueo && <p role="alert" className="rounded bg-white p-3 text-sm text-red-800">Para emitir: {info.motivo_bloqueo}</p>}
    {/* Sobre lo emitido o aprobado solo se arma otra versión si el técnico envió una ampliación; si no, se anula primero. */}
    {canCreateVersion && !editable && quote.can_create_new_version && <button type="button" className="rounded bg-slate-700 text-white px-3 py-2" onClick={onVersion}>Crear nueva versión para revisión</button>}
  </section>;
}
