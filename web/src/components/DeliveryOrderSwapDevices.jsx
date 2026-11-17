import { useEffect, useState } from "react";

import { getDeliveryOrderSwapCandidates } from "../lib/api";
import { SWAP_ORDER_DESTINO_OPTIONS, SWAP_DESTINO } from "../lib/device-swap.js";
import {
  SWAP_RECEIVED_STATUS_LABELS,
  SWAP_REMITO_MAX_PRINT_LINES,
  swapOrderPrintLineCount,
  swapReceivedLegendLines,
} from "../lib/delivery-orders";

// Equipos que el cliente deja en parte de pago en una orden de cambio de equipos.
//
// Se eligen entre las OS abiertas del cliente cuyo equipo sigue en el taller (STR): el
// backend dice cuáles se pueden tomar y por qué no las otras. A cada equipo se le define el
// destino; quien no tiene el permiso patrimonial lo deja sin definir y lo completa jefatura
// o administración antes del RT. Abajo se ve cómo queda el pie del RT y cuántos renglones
// ocupa el cambio, que tiene que entrar en una sola hoja.

const text = (value) => String(value ?? "").trim();

function CandidateRow({ candidate, selected, onToggle, disabled }) {
  const blocked = !candidate.available && !selected;
  return (
    <label
      className={`flex items-start gap-2 border-b px-3 py-2 text-sm last:border-b-0 ${
        selected ? "bg-blue-50" : blocked ? "bg-gray-50 text-gray-500" : "hover:bg-gray-50"
      }`}
    >
      <input
        type="checkbox"
        className="mt-1"
        checked={selected}
        onChange={() => onToggle(candidate)}
        disabled={disabled || blocked}
      />
      <span className="min-w-0 flex-1">
        <span className="font-medium">{candidate.osLabel}</span>
        {" · "}
        {candidate.equipmentLabel || "Equipo"}
        {candidate.equipmentSerial ? ` · NS ${candidate.equipmentSerial}` : ""}
        <span className="block text-xs text-gray-500">Estado {candidate.estadoLabel}</span>
        {(candidate.reasons || []).map((reason) => (
          <span key={reason} className="block text-xs font-medium text-amber-800">
            {reason}
          </span>
        ))}
        {(candidate.warnings || []).map((warning) => (
          <span key={warning} className="block text-xs text-amber-700">
            {warning}
          </span>
        ))}
      </span>
    </label>
  );
}

/**
 * @param {object} props
 *   customerId, companyKey — cliente y empresa de la orden: las OS tienen que ser suyas
 *   orderId                — orden en edición (sus OS ya reservadas siguen apareciendo)
 *   value                  — equipos elegidos [{ ingresoId, destino, numeroInternoMg, ... }]
 *   onChange(next)         — nueva lista
 *   items, remitoGeneralLegend — para contar los renglones del RT
 */
export default function DeliveryOrderSwapDevices({
  customerId,
  companyKey,
  orderId = "",
  value = [],
  onChange,
  disabled = false,
  items = [],
  remitoGeneralLegend = "",
}) {
  const [candidates, setCandidates] = useState({
    loading: false,
    items: [],
    canSetDestination: false,
    deposit: "STR",
    error: "",
  });

  useEffect(() => {
    if (!customerId) {
      setCandidates((current) => ({ ...current, loading: false, items: [], error: "" }));
      return undefined;
    }
    let active = true;
    setCandidates((current) => ({ ...current, loading: true, error: "" }));
    getDeliveryOrderSwapCandidates({ customerId, companyKey, orderId })
      .then((data) => {
        if (!active) return;
        setCandidates({
          loading: false,
          items: Array.isArray(data?.items) ? data.items : [],
          canSetDestination: Boolean(data?.canSetDestination),
          deposit: text(data?.deposit) || "STR",
          error: "",
        });
      })
      .catch((err) => {
        if (!active) return;
        setCandidates((current) => ({
          ...current,
          loading: false,
          items: [],
          error: err?.message || "No se pudieron cargar las OS del cliente.",
        }));
      });
    return () => {
      active = false;
    };
  }, [customerId, companyKey, orderId]);

  const selectedKeys = new Set(value.map((device) => String(device.ingresoId)));

  const toggle = (candidate) => {
    const key = String(candidate.ingresoId);
    if (selectedKeys.has(key)) {
      onChange(value.filter((device) => String(device.ingresoId) !== key));
      return;
    }
    onChange([
      ...value,
      {
        ingresoId: candidate.ingresoId,
        destino: "",
        numeroInternoMg: "",
        osLabel: candidate.osLabel,
        equipmentLabel: candidate.equipmentLabel,
        equipmentSerial: candidate.equipmentSerial,
        equipmentInternalNumber: candidate.equipmentInternalNumber,
      },
    ]);
  };

  const updateDevice = (ingresoId, patch) =>
    onChange(
      value.map((device) => (String(device.ingresoId) === String(ingresoId) ? { ...device, ...patch } : device))
    );

  const legendLines = swapReceivedLegendLines({ receivedDevices: value });
  const lineCount = swapOrderPrintLineCount({ items, remitoGeneralLegend, receivedDevices: value });
  const tooLong = lineCount > SWAP_REMITO_MAX_PRINT_LINES;
  const deposit = candidates.deposit || "STR";

  return (
    <section className="space-y-3 rounded border border-blue-200 bg-blue-50/40 p-3">
      <div>
        <h3 className="text-sm font-semibold text-gray-900">Equipos que recibimos en parte de pago</h3>
        <p className="text-xs text-gray-600">
          OS abiertas del cliente cuyo equipo está en {deposit}. Mientras la orden esté abierta
          quedan reservadas, y la toma se aplica sola cuando se emite el RT: el equipo pasa a
          SEPID y su OS se resuelve según el destino.
        </p>
      </div>

      {!customerId ? (
        <div className="rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          Elegí primero un cliente registrado: los equipos que se reciben tienen que estar a su nombre.
        </div>
      ) : candidates.loading ? (
        <div className="text-sm text-gray-500">Buscando las OS del cliente…</div>
      ) : candidates.error ? (
        <div className="rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-700">{candidates.error}</div>
      ) : candidates.items.length ? (
        <div className="max-h-64 overflow-y-auto rounded border bg-white">
          {candidates.items.map((candidate) => (
            <CandidateRow
              key={candidate.ingresoId}
              candidate={candidate}
              selected={selectedKeys.has(String(candidate.ingresoId))}
              onToggle={toggle}
              disabled={disabled}
            />
          ))}
        </div>
      ) : (
        <div className="rounded border bg-white px-3 py-2 text-sm text-gray-600">
          El cliente no tiene OS abiertas con el equipo en el taller. Para recibir un equipo en
          parte de pago, primero tiene que ingresar con su OS.
        </div>
      )}

      {value.length ? (
        <div className="space-y-2">
          {value.map((device) => {
            const statusLabel = SWAP_RECEIVED_STATUS_LABELS[text(device.status)] || "";
            const applied = text(device.status) === "aplicado";
            return (
              <div key={device.ingresoId} className="rounded border bg-white p-3 text-sm">
                <div className="font-medium">
                  {device.osLabel || `OS ${device.ingresoId}`} · {device.equipmentLabel || "Equipo"}
                  {device.equipmentSerial ? ` · NS ${device.equipmentSerial}` : ""}
                </div>
                {statusLabel ? <div className="text-xs text-gray-600">{statusLabel}</div> : null}
                {device.applyError ? (
                  <div className="text-xs font-medium text-red-700">{device.applyError}</div>
                ) : null}
                <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-3">
                  <label className="text-xs md:col-span-2">
                    <span className="mb-1 block uppercase text-gray-500">Destino</span>
                    <select
                      className="h-9 w-full rounded border bg-white px-2 disabled:bg-gray-100"
                      value={text(device.destino)}
                      onChange={(event) =>
                        updateDevice(device.ingresoId, {
                          destino: event.target.value,
                          numeroInternoMg: event.target.value === SWAP_DESTINO.MG ? device.numeroInternoMg : "",
                        })
                      }
                      disabled={disabled || applied || !candidates.canSetDestination}
                    >
                      <option value="">Sin definir (lo define jefatura o administración)</option>
                      {SWAP_ORDER_DESTINO_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  {text(device.destino) === SWAP_DESTINO.MG ? (
                    <label className="text-xs">
                      <span className="mb-1 block uppercase text-gray-500">Número MG (opcional)</span>
                      <input
                        className="h-9 w-full rounded border px-2 disabled:bg-gray-100"
                        value={device.numeroInternoMg || ""}
                        onChange={(event) => updateDevice(device.ingresoId, { numeroInternoMg: event.target.value })}
                        disabled={disabled || applied || !candidates.canSetDestination}
                        placeholder="MG 0001"
                      />
                    </label>
                  ) : null}
                </div>
              </div>
            );
          })}
          {!candidates.canSetDestination ? (
            <div className="text-xs text-gray-600">
              El destino lo define jefatura o administración. Guardá la orden sin destino: quedan
              avisados y el RT no se emite hasta que esté definido.
            </div>
          ) : null}
        </div>
      ) : null}

      <div className={`rounded border bg-white p-3 text-xs ${tooLong ? "border-red-300" : ""}`}>
        <div className="mb-1 flex items-center justify-between gap-2">
          <span className="font-semibold uppercase text-gray-500">Pie del RT</span>
          <span className={tooLong ? "font-semibold text-red-700" : "text-gray-600"}>
            Renglones del RT: {lineCount} de {SWAP_REMITO_MAX_PRINT_LINES}
          </span>
        </div>
        {legendLines.length ? (
          <pre className="whitespace-pre-wrap font-mono text-[11px] text-gray-800">{legendLines.join("\n")}</pre>
        ) : (
          <div className="text-gray-500">Elegí al menos un equipo recibido.</div>
        )}
        {tooLong ? (
          <div className="mt-1 font-medium text-red-700">
            El cambio no entra en un solo RT: sacá equipos de esta orden y armá otra orden de cambio
            con el resto.
          </div>
        ) : null}
      </div>
    </section>
  );
}
