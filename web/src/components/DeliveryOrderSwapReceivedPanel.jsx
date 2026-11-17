import { useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../context/AuthContext";
import { patchDeliveryOrderReceivedDevice, postDeliveryOrderSwapApply } from "../lib/api";
import { SWAP_DESTINO, SWAP_ORDER_DESTINO_OPTIONS } from "../lib/device-swap.js";
import {
  SWAP_RECEIVED_STATUS_LABELS,
  activeReceivedDevices,
  swapOrderState,
  swapReceivedLegendLines,
} from "../lib/delivery-orders";
import { can, PERMISSION_CODES } from "../lib/permissions";

// Detalle de un cambio de equipos: lo que el cliente deja en parte de pago.
//
// Recepción puede emitir el RT aunque jefatura todavía no haya definido el destino.
// El equipo queda pendiente y la notificación permite completar su toma después del RT.

const text = (value) => String(value ?? "").trim();

const STATUS_CLASSES = {
  sin_destino: "border-amber-300 bg-amber-50 text-amber-800",
  pendiente_rt: "border-sky-200 bg-sky-50 text-sky-800",
  aplicado: "border-emerald-200 bg-emerald-50 text-emerald-800",
  error: "border-red-300 bg-red-50 text-red-700",
  descartado: "border-gray-200 bg-gray-50 text-gray-600",
};

function ReceivedDeviceRow({ order, device, editable, onSaved }) {
  const [destino, setDestino] = useState(text(device.destino));
  const [numeroMg, setNumeroMg] = useState(text(device.numeroInternoMg));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const status = text(device.status);
  const changed = destino !== text(device.destino) || (destino === SWAP_DESTINO.MG && numeroMg !== text(device.numeroInternoMg));

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      const updated = await patchDeliveryOrderReceivedDevice(order.id, device.id, {
        destino: destino || null,
        numeroInternoMg: destino === SWAP_DESTINO.MG ? numeroMg : "",
      });
      onSaved?.(updated);
    } catch (err) {
      setError(err?.message || "No se pudo guardar el destino.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="rounded border bg-white p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <Link className="font-mono text-xs font-semibold text-sky-700 hover:underline" to={`/ingresos/${device.ingresoId}`}>
            {device.osLabel || `OS ${device.ingresoId}`}
          </Link>
          <div className="font-medium text-gray-900">
            {device.equipmentLabel || "Equipo"}
            {device.equipmentSerial ? ` · NS ${device.equipmentSerial}` : ""}
          </div>
        </div>
        <span className={`rounded border px-2 py-0.5 text-xs ${STATUS_CLASSES[status] || STATUS_CLASSES.pendiente_rt}`}>
          {SWAP_RECEIVED_STATUS_LABELS[status] || status}
        </span>
      </div>
      {device.destinoLabel ? (
        <div className="mt-1 text-xs text-gray-700">
          Destino: <span className="font-medium">{device.destinoLabel}</span>
          {device.numeroInternoMg ? ` (${device.numeroInternoMg})` : ""}
          {device.destinoEfecto ? ` — ${device.destinoEfecto}.` : ""}
        </div>
      ) : null}
      {device.appliedAt ? (
        <div className="text-xs text-gray-600">
          Aplicado con el RT {device.appliedRemitoNumber || ""}.
        </div>
      ) : null}
      {device.applyError ? <div className="mt-1 text-xs font-medium text-red-700">{device.applyError}</div> : null}

      {editable ? (
        <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-4">
          <label className="text-xs md:col-span-2">
            <span className="mb-1 block uppercase text-gray-500">Destino</span>
            <select
              className="h-9 w-full rounded border bg-white px-2"
              value={destino}
              onChange={(event) => setDestino(event.target.value)}
              disabled={saving}
            >
              <option value="">Sin definir</option>
              {SWAP_ORDER_DESTINO_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          {destino === SWAP_DESTINO.MG ? (
            <label className="text-xs">
              <span className="mb-1 block uppercase text-gray-500">Número MG (opcional)</span>
              <input
                className="h-9 w-full rounded border px-2"
                value={numeroMg}
                onChange={(event) => setNumeroMg(event.target.value)}
                disabled={saving}
                placeholder="MG 0001"
              />
            </label>
          ) : null}
          <div className="flex items-end">
            <button
              type="button"
              className="h-9 rounded border px-3 text-sm hover:bg-gray-50 disabled:opacity-50"
              onClick={save}
              disabled={saving || !changed}
            >
              {saving ? "Guardando..." : "Guardar destino"}
            </button>
          </div>
        </div>
      ) : null}
      {error ? <div className="mt-1 text-xs text-red-700">{error}</div> : null}
    </div>
  );
}

/**
 * @param {object} props
 *   order           — orden de entrega de tipo 'swap'
 *   onOrderChanged  — recibe la orden actualizada después de guardar o reintentar
 */
export default function DeliveryOrderSwapReceivedPanel({ order, onOrderChanged }) {
  const { user } = useAuth();
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState("");
  if (!order) return null;

  const devices = activeReceivedDevices(order);
  const discarded = (order.receivedDevices || []).filter((device) => text(device.status) === "descartado");
  const state = swapOrderState(order);
  const hasRemito = Boolean(text(order.remitoNumber));
  const canSetDestination =
    can(user, PERMISSION_CODES.ACTION_INGRESO_BAJA_ALTA) ||
    can(user, PERMISSION_CODES.ACTION_DEVICES_PREVENTIVOS_MANAGE);
  const canRetry =
    can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_GENERATE_BEJERMAN_REMITO) ||
    can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_PREPARE);
  const editable = canSetDestination && text(order.status) !== "cancelado";
  const pendingAfterRemito = hasRemito && devices.some((device) => text(device.status) === "error");
  const legendLines = swapReceivedLegendLines(order);

  const retry = async () => {
    setRetrying(true);
    setError("");
    try {
      const updated = await postDeliveryOrderSwapApply(order.id);
      onOrderChanged?.(updated);
    } catch (err) {
      setError(err?.message || "No se pudo aplicar la toma.");
    } finally {
      setRetrying(false);
    }
  };

  return (
    <div className="mt-4 rounded border border-blue-200 bg-blue-50/40 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-gray-900">Equipos que se reciben en parte de pago</h3>
        {pendingAfterRemito && canRetry ? (
          <button
            type="button"
            className="rounded bg-slate-900 px-3 py-1.5 text-sm text-white hover:bg-slate-800 disabled:opacity-50"
            onClick={retry}
            disabled={retrying}
          >
            {retrying ? "Aplicando..." : "Reintentar aplicación"}
          </button>
        ) : null}
      </div>
      <p className="mt-0.5 text-xs text-gray-600">
        {hasRemito
          ? state.destinationsPending
            ? "El RT ya fue emitido. Al definir el destino, se aplicará la toma y se resolverá la OS."
            : "La toma se aplica con el RT o cuando jefatura define el destino pendiente."
          : "Las OS quedan reservadas hasta emitir el RT. Si Recepción no define el destino, jefatura o administración recibe una notificación y puede completarlo después."}
      </p>
      {state.pendingReason ? (
        <div className="mt-2 rounded border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          {state.pendingReason}
          {!canSetDestination ? " Lo define jefatura o administración." : ""}
        </div>
      ) : null}
      {pendingAfterRemito ? (
        <div className="mt-2 rounded border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-700">
          El RT ya se emitió, pero no se pudo aplicar la toma de algún equipo. Revisá el error y reintentá.
        </div>
      ) : null}
      {error ? <div className="mt-2 text-xs text-red-700">{error}</div> : null}
      <div className="mt-2 space-y-2">
        {devices.map((device) => (
          <ReceivedDeviceRow
            key={device.id || device.ingresoId}
            order={order}
            device={device}
            editable={editable && text(device.status) !== "aplicado"}
            onSaved={onOrderChanged}
          />
        ))}
        {discarded.length ? (
          <div className="text-xs text-gray-500">
            Liberadas al cancelar la orden: {discarded.map((device) => device.osLabel).join(", ")}.
          </div>
        ) : null}
      </div>
      {legendLines.length ? (
        <div className="mt-2 rounded border bg-white p-2 text-xs">
          <div className="mb-1 font-semibold uppercase text-gray-500">Pie del RT</div>
          <pre className="whitespace-pre-wrap font-mono text-[11px] text-gray-800">{legendLines.join("\n")}</pre>
        </div>
      ) : null}
    </div>
  );
}
