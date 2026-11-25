import { useId } from "react";

const CAMPOS = [
  ["clase", "Clase"],
  ["proveedor", "Proveedor"],
  ["moneda", "Moneda"],
  ["tipo_cambio", "Tipo de cambio"],
  ["iva_compras", "IVA de compras"],
  ["iva_ventas", "IVA de ventas"],
  ["rubro_credito_fiscal", "Rubro de crédito fiscal"],
  ["controla_stock", "Controla stock"],
  ["controla_partida", "Controla partida"],
  ["deposito", "Depósito"],
  ["rubro", "Rubro"],
];

const valor = (value) => {
  if (value == null || value === "") return "Sin dato";
  if (typeof value === "boolean") return value ? "Sí" : "No";
  return String(value);
};

// Búsqueda y revisión del artículo modelo. No llama a la API: el formulario padre consulta y envía.
export default function RepuestoModeloBejerman({ codigo, onCodigoChange, onBuscar, modelo, loading = false, error = "" }) {
  const id = useId();
  const campos = modelo?.campos || {};
  const puedeBuscar = !loading && !!String(codigo || "").trim();
  return (
    <section className="space-y-3 rounded-lg border border-blue-200 bg-blue-50 p-3" aria-labelledby={`${id}-titulo`}>
      <div>
        <h3 id={`${id}-titulo`} className="text-sm font-semibold text-slate-900">Artículo modelo de Bejerman</h3>
        <p className="mt-1 text-xs text-slate-600">Buscá un repuesto parecido que ya exista en Bejerman y revisá sus datos antes de crear el nuevo.</p>
      </div>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <label className="flex-1 text-xs font-medium text-slate-700" htmlFor={`${id}-codigo`}>
          Código del artículo modelo
          <input
            id={`${id}-codigo`}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            value={codigo}
            onChange={(event) => onCodigoChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== "Enter") return;
              event.preventDefault();
              if (puedeBuscar) onBuscar();
            }}
            placeholder="Por ejemplo, 1501001"
            disabled={loading}
          />
        </label>
        <button type="button" className="rounded-lg border bg-white px-3 py-2 text-sm disabled:opacity-60" onClick={onBuscar} disabled={!puedeBuscar}>
          {loading ? "Buscando…" : "Buscar modelo"}
        </button>
      </div>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {modelo && (
        <div className="rounded-lg border bg-white p-3">
          <p className="text-sm font-medium text-slate-900"><span className="font-mono">{modelo.codigo}</span> · {modelo.nombre}</p>
          <dl className="mt-2 grid gap-x-4 gap-y-2 text-xs sm:grid-cols-2 md:grid-cols-3">
            {CAMPOS.map(([key, label]) => (
              <div key={key}>
                <dt className="text-slate-500">{label}</dt>
                <dd className="break-words text-slate-900">{valor(campos[key])}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </section>
  );
}
