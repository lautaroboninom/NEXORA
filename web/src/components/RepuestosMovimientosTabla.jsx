import { useEffect, useState } from "react";
import { getMovimientosRepuestos } from "../lib/repuestos-api";
import { etiquetaDeposito } from "../lib/repuestos-inventario.js";
import { TIPOS_MOVIMIENTO, cantidadConSigno, estadoMovimiento, etiquetaTipoMovimiento } from "../lib/repuestos-movimientos.js";

const TONOS = {
  green: "bg-emerald-50 text-emerald-800",
  amber: "bg-amber-50 text-amber-900",
  red: "bg-red-50 text-red-700",
  blue: "bg-blue-50 text-blue-800",
  slate: "bg-slate-100 text-slate-600",
};
const fecha = (value) => (value ? new Date(value).toLocaleString("es-AR") : "—");
const selectClass = "mt-1 h-9 rounded-lg border border-slate-300 bg-white px-2 text-sm";

function Estado({ value }) {
  const estado = estadoMovimiento(value);
  return <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-medium ${TONOS[estado.tone] || TONOS.slate}`}>{estado.label}</span>;
}

// Una sola tabla para la pestaña de la ficha y el listado general: los movimientos
// pendientes de Bejerman figuran con su estado, no como stock legal.
export default function RepuestosMovimientosTabla({ repuestoId = null, limit = 100, conFiltros = false, refreshKey = 0 }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [deposito, setDeposito] = useState("");
  const [tipo, setTipo] = useState("");
  useEffect(() => {
    let live = true;
    setLoading(true); setError("");
    getMovimientosRepuestos({ repuesto_id: repuestoId, limit, deposito, tipo })
      .then((data) => { if (live) setRows(Array.isArray(data) ? data : []); })
      .catch((e) => { if (live) { setRows([]); setError(e?.message || "No se pudieron cargar los movimientos."); } })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [repuestoId, limit, deposito, tipo, refreshKey]);
  const global = !repuestoId;
  return <div>
    {conFiltros && <div className="mb-3 flex flex-wrap gap-3">
      <label className="text-xs font-medium text-slate-600">Depósito<select className={`${selectClass} block`} value={deposito} onChange={(e) => setDeposito(e.target.value)}><option value="">Todos</option><option value="VAL">VAL</option><option value="SAR">SAR</option><option value="TALLER">Taller (usados)</option></select></label>
      <label className="text-xs font-medium text-slate-600">Tipo<select className={`${selectClass} block`} value={tipo} onChange={(e) => setTipo(e.target.value)}><option value="">Todos</option>{TIPOS_MOVIMIENTO.map((row) => <option key={row.value} value={row.value}>{row.label}</option>)}</select></label>
    </div>}
    {error && <p role="alert" className="mb-2 rounded-lg bg-red-50 p-2 text-sm text-red-700">{error}</p>}
    <div className="overflow-auto">
      <table className="min-w-full text-xs">
        <thead>
          <tr className="text-left text-slate-500">
            <th className="p-2">Fecha</th>
            {global && <th className="p-2">Repuesto</th>}
            <th className="p-2">Tipo</th>
            <th className="p-2">Depósito</th>
            <th className="p-2">Partida</th>
            <th className="p-2 text-right">Cantidad</th>
            <th className="p-2">Estado</th>
            <th className="p-2">Comprobante / referencia</th>
            <th className="p-2">Usuario</th>
            <th className="p-2">Nota</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const cantidad = Number(row.cantidad);
            return <tr key={row.id} className="border-t align-top">
              <td className="whitespace-nowrap p-2">{fecha(row.fecha)}</td>
              {global && <td className="p-2"><div className="font-medium">{row.codigo || "—"}</div><div className="text-slate-500">{row.nombre || "—"}</div></td>}
              <td className="p-2">{etiquetaTipoMovimiento(row.tipo)}</td>
              <td className="p-2">{etiquetaDeposito(row.deposito) || "—"}</td>
              <td className="p-2 font-mono">{row.partida || "—"}</td>
              <td className={`whitespace-nowrap p-2 text-right font-semibold tabular-nums ${cantidad > 0 ? "text-emerald-700" : cantidad < 0 ? "text-red-700" : "text-slate-500"}`}>{cantidadConSigno(row.cantidad)}{row.deposito === "TALLER" && row.stock_new != null && <div className="text-[11px] font-normal text-slate-500">Taller: {Number(row.stock_prev ?? 0).toLocaleString("es-AR")} → {Number(row.stock_new).toLocaleString("es-AR")}</div>}</td>
              <td className="p-2"><Estado value={row.estado} />{row.error && <div className="mt-1 max-w-xs text-[11px] text-amber-900">{row.error}</div>}</td>
              <td className="p-2">{row.comprobante && <div className="font-medium">{row.comprobante}</div>}<div className="text-slate-500">{row.referencia || (row.comprobante ? "" : "—")}</div></td>
              <td className="p-2">{row.usuario || "—"}</td>
              <td className="max-w-sm p-2 text-slate-600">{row.nota || "—"}</td>
            </tr>;
          })}
          {loading && <tr><td className="p-3 text-slate-500" colSpan={global ? 10 : 9}>Cargando movimientos…</td></tr>}
          {!loading && !error && !rows.length && <tr><td className="p-3 text-slate-500" colSpan={global ? 10 : 9}>Sin movimientos</td></tr>}
        </tbody>
      </table>
    </div>
  </div>;
}
