import { useEffect, useState } from "react";
import { LaborHoursInput } from "./TechnicalInterventionEditor";
import { getTechnicalRates, reviewTechnicalLabor } from "../lib/api";
import { hoursTextFromMinutes, minutesFromHoursText } from "../lib/labor-hours";

export default function TechnicalQuoteReview({ ingresoId, quote, editable, onUpdated, onError, onVersion, canCreateVersion }) {
  const info = quote?.technical;
  const [hours, setHours] = useState("0");
  const [bonified, setBonified] = useState(false);
  const [busy, setBusy] = useState(false);
  const [fixedWorks, setFixedWorks] = useState([]);
  const [fixedWork, setFixedWork] = useState("");
  const [fixedAmount, setFixedAmount] = useState("");
  useEffect(() => {
    setHours(hoursTextFromMinutes(info?.labor_snapshot?.minutos_presupuestados ?? 0));
    setBonified(info?.labor_snapshot?.bonificado ?? false);
    setFixedWork(String(info?.labor_snapshot?.precio_final_trabajo_id ?? ""));
    setFixedAmount(info?.labor_snapshot?.modo_cobro === "precio_final" ? info.labor_snapshot.importe : "");
  }, [info]);
  const hasTechnical = Boolean(info);
  useEffect(() => {
    if (!editable || !hasTechnical) return undefined;
    let alive = true;
    getTechnicalRates().then((data) => { if (alive) setFixedWorks(data.precios_finales.filter((row) => row.activo && row.precio_final != null)); }).catch((error) => { if (alive) onError(error.message); });
    return () => { alive = false; };
  }, [editable, hasTechnical, onError]);
  if (!info) return null;
  const labor = info.labor_snapshot;
  const snapshot = info.technical_snapshot;
  async function updateLabor(event) {
    event.preventDefault();
    const minutes = minutesFromHoursText(hours);
    if (!labor.sin_falla && minutes === null) {
      onError("Ingresá la mano de obra en horas, por ejemplo 1,5.");
      return;
    }
    setBusy(true);
    try {
      onUpdated(await reviewTechnicalLabor(ingresoId, {
        minutos_presupuestados: minutes ?? labor.minutos_presupuestados,
        bonificado: bonified,
        precio_final_trabajo_id: fixedWork ? Number(fixedWork) : null,
        ...(fixedWork ? { importe_precio_final: fixedAmount } : {}),
      }));
    } catch (error) {
      onError(error.message);
    } finally {
      setBusy(false);
    }
  }
  return <section className="min-w-0 max-w-full rounded-lg border border-blue-200 bg-blue-50 p-4 mb-4 space-y-3">
    <h3 className="font-semibold">Revisión de la carga técnica</h3>
    {info.requiere_actualizacion && <p role="alert" className="text-amber-900">Hay cambios técnicos pendientes de incorporar a esta versión.</p>}
    {info.submitted_revision !== info.scope_revision && <p className="text-amber-900">El técnico todavía debe confirmar el envío de la carga actualizada.</p>}
    {labor?.tarifa_pendiente && <p role="alert" className="text-red-800">Falta configurar la tarifa. Completala en «Trabajos, tarifas y solicitudes de alta» y actualizá el cálculo.</p>}
    {labor?.requiere_seleccion_precio_final && <p role="alert" className="text-red-800">Hay varios trabajos con precio final. Revisá cuál cubre toda la reparación antes de emitir.</p>}
    {labor?.modo_cobro === "precio_final" && <p className="rounded bg-white p-3 text-sm"><strong>{labor.nombre_precio_final}: $ {labor.importe}.</strong> Precio final de toda la reparación. Incluye los repuestos detallados y la mano de obra; las horas quedan registradas sin cargo adicional.</p>}
    {snapshot?.items && <div className="text-sm"><strong>Alcance técnico de esta versión</strong><ul className="list-disc ml-5 space-y-2 mt-2">{snapshot.items.map((row) => <li key={row.id}>
      <span className="font-medium">{row.tipo === "repuesto" ? `Repuesto ${row.codigo}: ` : "Trabajo: "}{row.descripcion}</span>
      <span className="block text-slate-600">{row.tipo === "repuesto" && Math.max(Number(row.cantidad_prevista), Number(row.cantidad_realizada)) > 1 && <>Cantidad: {Math.max(Number(row.cantidad_prevista), Number(row.cantidad_realizada))} · </>}{Number(row.cantidad_realizada) >= Number(row.cantidad_prevista) ? (row.tipo === "repuesto" ? "Instalado" : "Realizado") : Number(row.cantidad_realizada) > 0 ? "En curso" : "Pendiente"}</span>
      {row.observaciones && <p className="whitespace-pre-wrap">{row.observaciones}</p>}
    </li>)}</ul>{snapshot.observaciones && <p className="whitespace-pre-wrap mt-3"><strong>Observaciones generales: </strong>{snapshot.observaciones}</p>}</div>}
    {labor && <form className="space-y-2" onSubmit={updateLabor}>
      <div className="flex flex-wrap gap-4 items-end">
        {!labor.sin_falla && editable && <label className="min-w-0 w-full sm:w-auto max-w-full text-sm font-medium">Forma de cobro<select className="block w-full border rounded p-2 mt-1 font-normal" disabled={busy} value={fixedWork} onChange={(e) => { setFixedWork(e.target.value); setFixedAmount(fixedWorks.find((row) => String(row.id) === e.target.value)?.precio_final ?? ""); }}><option value="">Mano de obra por horas y repuestos aparte</option>{fixedWorks.map((row) => <option key={row.id} value={row.id}>{row.nombre} · Precio final</option>)}</select></label>}
        {!labor.sin_falla && fixedWork && editable && <label className="text-sm font-medium">Precio final revisado<input required type="number" min="0" step="0.01" disabled={busy} className="block border rounded p-2 mt-1 w-40 font-normal" value={fixedAmount} onChange={(e) => setFixedAmount(e.target.value)} /></label>}
        {labor.sin_falla ? <div><p className="font-medium">Diagnóstico y limpieza sin falla</p><p className="text-sm">Tarifa general: $ {labor.tarifa_diagnostico ?? "pendiente"}</p><label className="flex items-center gap-2 mt-2 text-sm"><input type="checkbox" disabled={!editable || busy} checked={bonified} onChange={(e) => setBonified(e.target.checked)} />Bonificar diagnóstico y limpieza</label></div>
          : <LaborHoursInput value={hours} onChange={setHours} disabled={!editable || busy} />}
        {editable && <button disabled={busy} className="rounded border bg-white px-3 py-2 text-sm">Actualizar cálculo</button>}
      </div>
      {!labor.sin_falla && !fixedWork && <p className="text-xs text-slate-600">Primera hora: $ {labor.primera_hora ?? "pendiente"} · De la 2.ª a la 6.ª: $ {labor.hora_adicional ?? "pendiente"} · Desde la 7.ª: $ {labor.hora_desde_septima ?? labor.hora_adicional ?? "pendiente"}{labor.alcance_tarifa ? ` · Tarifa: ${labor.alcance_tarifa}` : labor.marca_tarifa ? ` · Tarifa por marca: ${labor.marca_tarifa}` : ""}</p>}
    </form>}
    {/* Sobre lo emitido o aprobado solo se arma otra versión si el técnico envió una ampliación; si no, se anula primero. */}
    {canCreateVersion && !editable && quote.can_create_new_version && <button type="button" className="rounded bg-slate-700 text-white px-3 py-2" onClick={onVersion}>Crear nueva versión para revisión</button>}
  </section>;
}
