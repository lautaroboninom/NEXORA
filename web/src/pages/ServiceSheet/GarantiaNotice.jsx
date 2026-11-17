export default function GarantiaNotice({ data }) {
  if (!data?.garantia && !data?.garantia_reparacion) return null;

  const garantiaTrabajos = (data?.garantia_reparacion_trabajos || "").trim();

  return (
    <div className="bg-yellow-100 border border-yellow-300 text-yellow-800 p-2 rounded mb-3" role="status" aria-label="Aviso de garantía">
      <span className="font-medium">Aviso:</span>
      <span> Equipo en {data?.garantia ? "garantía de fábrica" : ""}{data?.garantia && data?.garantia_reparacion ? " y " : ""}{data?.garantia_reparacion ? "garantía de reparación" : ""}.</span>
      {data?.faja_garantia ? (
        <span className="ml-2 text-xs text-yellow-700">Faja: {data.faja_garantia}</span>
      ) : null}
      {data?.garantia_reparacion ? (
        <div className="mt-1 text-sm text-yellow-900">
          <span className="font-medium">Trabajos realizados (último servicio):</span>{" "}
          <span className="whitespace-pre-wrap">{garantiaTrabajos || "-"}</span>
        </div>
      ) : null}
    </div>
  );
}
