import { useEffect, useState } from "react";

// Mismo mínimo que exige el backend para anular una versión aprobada: el motivo es lo
// que le llega a Cobranzas y tiene que explicar el error.
const MOTIVO_MINIMO_APROBADO = 10;

export default function AnularPresupuestoModal({
  open,
  tituloDoc = "presupuesto",
  aprobado = false,
  versionNum = null,
  total = "",
  saving = false,
  error = "",
  onClose,
  onConfirm,
}) {
  const [motivo, setMotivo] = useState("");
  const [localError, setLocalError] = useState("");

  useEffect(() => {
    if (!open) return;
    setMotivo("");
    setLocalError("");
  }, [open]);

  async function handleConfirm() {
    const texto = motivo.trim();
    if (aprobado && texto.length < MOTIVO_MINIMO_APROBADO) {
      setLocalError(`Describí el error con al menos ${MOTIVO_MINIMO_APROBADO} caracteres: es lo que se le avisa a Cobranzas.`);
      return;
    }
    setLocalError("");
    await onConfirm({ motivo: texto });
  }

  if (!open) return null;

  const versionLabel = versionNum ? `V${versionNum}` : "vigente";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      onClick={() => !saving && onClose()}
    >
      <div className="w-full max-w-2xl rounded bg-white shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="border-b px-4 py-3">
          <div className="text-lg font-semibold">{`Anular ${tituloDoc} ${versionLabel}`}</div>
          <div className="text-sm text-gray-600">
            {aprobado
              ? "La versión aprobada queda anulada en el historial, se devuelve al stock lo que había descontado y se crea una versión nueva, copiada de ella, para corregir y reemitir."
              : "La versión emitida queda anulada en el historial y se crea una versión nueva, copiada de ella, para editar y reemitir."}
          </div>
        </div>

        <div className="space-y-4 px-4 py-4">
          {aprobado ? (
            <div className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              Si la OS ya podía estar facturada (liberada, entregada o cerrada, con factura registrada o de un equipo propio de MG BIO), Cobranzas recibe un aviso por mail y en la campana con este motivo, para que no la facture o emita la nota de crédito. La OS conserva su estado.
            </div>
          ) : null}

          {total ? (
            <div className="text-sm text-slate-700">
              Total de la versión que se anula: <span className="font-medium">{total}</span>
            </div>
          ) : null}

          <label className="block">
            <div className="mb-1 text-sm text-gray-600">
              {aprobado ? "Motivo de la anulación (obligatorio)" : "Motivo de la anulación"}
            </div>
            <textarea
              className="min-h-[110px] w-full rounded border p-2"
              placeholder={aprobado ? "Qué estaba mal y qué corresponde cobrar. Ej.: se cargó un repuesto que no se usó; corresponde cobrar solo la mano de obra." : "Opcional"}
              value={motivo}
              onChange={(e) => setMotivo(e.target.value)}
              disabled={saving}
              maxLength={1000}
              autoFocus
            />
          </label>

          {localError || error ? (
            <div className="rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-700">
              {localError || error}
            </div>
          ) : null}
        </div>

        <div className="flex items-center justify-end gap-2 border-t px-4 py-3">
          <button
            className="rounded border px-3 py-2 text-sm hover:bg-gray-50"
            onClick={onClose}
            type="button"
            disabled={saving}
          >
            Cancelar
          </button>
          <button
            className="rounded bg-red-600 px-3 py-2 text-sm text-white disabled:opacity-60"
            onClick={handleConfirm}
            type="button"
            disabled={saving}
          >
            {saving ? "Anulando..." : `Anular ${tituloDoc}`}
          </button>
        </div>
      </div>
    </div>
  );
}
