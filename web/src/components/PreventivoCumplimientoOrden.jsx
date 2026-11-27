import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getIngresoPreventivoCumplimientos,
  postIngresoPreventivoCumplimientos,
} from "../lib/api";

const todayISO = () => {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
};

const dateLabel = (value) => {
  if (!value) return "Sin fecha";
  const date = new Date(`${String(value).slice(0, 10)}T00:00:00`);
  return Number.isNaN(date.getTime()) ? "Sin fecha" : date.toLocaleDateString("es-AR");
};

export default function PreventivoCumplimientoOrden({ ingresoId, deviceId }) {
  const [payload, setPayload] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [fecha, setFecha] = useState(todayISO());
  const [selected, setSelected] = useState({});
  const [advance, setAdvance] = useState({});

  const obligations = useMemo(() => payload?.obligaciones || [], [payload]);

  const load = useCallback(async () => {
    if (!ingresoId || !deviceId) return;
    try {
      setLoading(true);
      setError("");
      const result = await getIngresoPreventivoCumplimientos(ingresoId);
      setPayload(result);
      const initialSelected = {};
      const initialAdvance = {};
      (result?.obligaciones || []).forEach((item) => {
        initialSelected[item.key] = !!item.cumplida;
        initialAdvance[item.key] = true;
      });
      setSelected(initialSelected);
      setAdvance(initialAdvance);
      const latestCompletion = (result?.obligaciones || []).find((item) => item.cumplida_fecha)?.cumplida_fecha;
      setFecha(latestCompletion ? String(latestCompletion).slice(0, 10) : todayISO());
    } catch (err) {
      setError(err?.message || "No se pudieron consultar los mantenimientos del equipo.");
    } finally {
      setLoading(false);
    }
  }, [ingresoId, deviceId]);

  useEffect(() => {
    setPayload(null);
    setNotice("");
    load();
  }, [load]);

  const selectedItems = obligations.filter((item) => selected[item.key]);
  if (!deviceId || (!loading && !error && !payload?.plan)) return null;

  async function save() {
    if (!selectedItems.length) {
      setError("Seleccione al menos una obligación que se haya completado.");
      return;
    }
    try {
      setSaving(true);
      setError("");
      setNotice("");
      const result = await postIngresoPreventivoCumplimientos(ingresoId, {
        cumplida_fecha: fecha,
        obligaciones: selectedItems.map((item) => ({
          repuesto_id: item.repuesto_id,
          actualizar_proxima: !!advance[item.key],
        })),
      });
      setPayload(result);
      const initialSelected = {};
      (result?.obligaciones || []).forEach((item) => { initialSelected[item.key] = !!item.cumplida; });
      setSelected(initialSelected);
      setNotice("Cumplimiento preventivo guardado en la OS.");
    } catch (err) {
      setError(err?.message || "No se pudo guardar el cumplimiento preventivo.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="mt-5 rounded-lg border border-blue-200 bg-blue-50/50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold text-slate-900">Mantenimiento preventivo del equipo</h3>
          <p className="mt-1 text-sm text-slate-600">
            Confirme únicamente las tareas preventivas realizadas en esta OS. La fecha siguiente se actualiza por obligación.
          </p>
        </div>
        <button type="button" className="rounded border bg-white px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-50" onClick={load} disabled={loading || saving}>
          Actualizar
        </button>
      </div>

      {error && <div role="alert" className="mt-3 rounded border border-red-200 bg-red-50 p-2 text-sm text-red-800">{error}</div>}
      {notice && <div role="status" className="mt-3 rounded border border-emerald-200 bg-emerald-50 p-2 text-sm text-emerald-800">{notice}</div>}
      {loading ? <p className="py-4 text-sm text-slate-500">Cargando obligaciones preventivas…</p> : (
        <>
          {payload?.motivo_bloqueo && <p className="mt-3 rounded bg-amber-50 p-2 text-sm text-amber-900">{payload.motivo_bloqueo}</p>}
          <label className="mt-3 block max-w-xs text-sm text-slate-700">
            Fecha en que se realizó el mantenimiento
            <input type="date" className="mt-1 block w-full rounded border border-slate-300 bg-white px-3 py-2" value={fecha} max={todayISO()} onChange={(event) => setFecha(event.target.value)} />
          </label>
          <div className="mt-3 divide-y rounded border bg-white">
            {obligations.map((item) => (
              <label key={item.key} className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between">
                <span className="flex min-w-0 items-start gap-2">
                  <input
                    className="mt-1"
                    type="checkbox"
                    checked={!!selected[item.key]}
                    disabled={!payload?.elegible || saving}
                    onChange={(event) => setSelected((current) => ({ ...current, [item.key]: event.target.checked }))}
                  />
                  <span>
                    <span className="block font-medium text-slate-900">{item.nombre}</span>
                    <span className="block text-xs text-slate-500">Próxima: {dateLabel(item.proxima_revision_fecha)}{item.cumplida && item.cumplida_fecha ? ` · Registrada el ${dateLabel(item.cumplida_fecha)}` : ""}</span>
                  </span>
                </span>
                <span className="ml-6 inline-flex items-center gap-2 text-xs text-slate-600 sm:ml-0">
                  <input
                    type="checkbox"
                    checked={!!advance[item.key]}
                    disabled={!selected[item.key] || !payload?.elegible || saving}
                    onChange={(event) => setAdvance((current) => ({ ...current, [item.key]: event.target.checked }))}
                  />
                  Actualizar próximo vencimiento
                </span>
              </label>
            ))}
            {!obligations.length && <p className="p-3 text-sm text-slate-500">El plan no tiene obligaciones activas.</p>}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-slate-500">La confirmación requiere una OS terminada y trabajo realizado registrado.</p>
            <button type="button" className="rounded bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-50" onClick={save} disabled={!payload?.elegible || !selectedItems.length || saving}>
              {saving ? "Guardando…" : "Registrar cumplimiento"}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
