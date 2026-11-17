import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { useAuth } from "../context/AuthContext";
import { can, PERMISSION_CODES } from "../lib/permissions";
import { deleteCambioEquipo, postCambioEquipo } from "../lib/api";
import {
  SWAP_DESTINO,
  SWAP_DESTINO_OPTIONS,
  deliveryOrderHref,
  getDeviceSwapState,
  newSwapOrderHref,
} from "../lib/device-swap.js";
import { describeBejermanStockJob } from "../lib/device-actions.js";
import { patrimonialEmailMessage, watchPatrimonialEmail } from "../lib/patrimonialEmail";
import { deviceCustomerTitle, ingresoIdOf, tipoEquipoOf } from "../lib/ui-helpers";
import DeviceIdentifier from "./DeviceIdentifier.jsx";

// La parte de pago sin entrega se registra desde la OS. Si se entrega otro equipo,
// el cambio se gestiona desde una orden de entrega. Los cambios anteriores se conservan
// para consulta y, cuando corresponde, para deshacerlos.

function errorMessage(error, fallback) {
  const raw = error?.data?.detail || error?.message || String(error || "");
  return raw || fallback;
}

/**
 * @param {object} props
 *   open      — visibilidad
 *   row       — detalle de la OS o fila de listado (para el encabezado y el estado)
 *   ingresoId — OS sobre la que actuar; por defecto, la de `row`
 *   canSwap   — permiso `action.ingreso.device_swap`
 *   onDone    — se llama después de registrar o deshacer, para refrescar
 *
 * El permiso del **destino patrimonial** se lee acá adentro y no se pasa por props a
 * propósito: `canSwap` viaja por tres pantallas y el patrón de olvidarse el gate en uno de
 * los call sites ya nos costó varios bugs.
 */
export default function DeviceSwapModal({
  open,
  row,
  ingresoId: ingresoIdProp,
  canSwap = false,
  onClose,
  onDone,
}) {
  const ingresoId = Number(ingresoIdProp || 0) || Number(ingresoIdOf(row) || 0);
  const { user } = useAuth();
  // 'pasa a MG BIO' y 'desguace' mueven patrimonio (y stock real, en desguace). El backend
  // los exige con estos mismos dos permisos; recepción registra la parte de pago, sin destino.
  const canSetDestino =
    can(user, PERMISSION_CODES.ACTION_INGRESO_BAJA_ALTA) ||
    can(user, PERMISSION_CODES.ACTION_DEVICES_PREVENTIVOS_MANAGE);
  const canCreateOrder = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_CREATE);

  const [destino, setDestino] = useState(SWAP_DESTINO.PENDIENTE);
  const [numeroMg, setNumeroMg] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [notice, setNotice] = useState("");
  const [emailStatus, setEmailStatus] = useState("");
  const emailWatchRef = useRef(null);

  const state = getDeviceSwapState(row || {}, { canSwap });

  useEffect(() => {
    if (!open) return;
    setDestino(state.destino || SWAP_DESTINO.PENDIENTE);
    setNumeroMg("");
    setErr("");
    setNotice("");
    setEmailStatus("");
    // Sólo al abrir o al cambiar de OS: no se reinicia mientras el operador tipea.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, ingresoId]);

  useEffect(
    () => () => {
      if (emailWatchRef.current) emailWatchRef.current();
    },
    []
  );

  if (!open || !row) return null;

  // El evento lo decide el destino: el desguace avisa una baja, los otros un alta en MG BIO.
  const anunciarPatrimonial = (base, info, evento = "alta_mg") => {
    if (!info) {
      setNotice(base);
      return;
    }
    setEmailStatus(String(info?.status || ""));
    setNotice(`${base} ${patrimonialEmailMessage(info, { evento })}`.trim());
    if (emailWatchRef.current) emailWatchRef.current();
    emailWatchRef.current = watchPatrimonialEmail(
      info,
      (msg, next) => {
        setEmailStatus(String(next?.status || ""));
        setNotice(`${base} ${msg}`.trim());
      },
      { evento }
    );
  };

  const necesitaMg = destino === SWAP_DESTINO.MG;
  // El número interno es opcional: lo que hace propio al equipo es pasarlo al cliente
  // MG BIO, no el código. Sin MG igual habilita el circuito de baja a Desguace.
  const puedeConfirmar = Boolean(state.canRegister && !saving);

  async function confirmar() {
    if (!puedeConfirmar) return;
    try {
      setSaving(true);
      setErr("");
      const payload = { sin_entrega: true, destino_viejo: destino };
      if (necesitaMg && numeroMg.trim()) payload.numero_interno_mg = numeroMg.trim();
      let resp;
      try {
        resp = await postCambioEquipo(ingresoId, payload);
      } catch (e) {
        setErr(errorMessage(e, "No se pudo registrar la parte de pago."));
        return;
      }
      // A partir de acá la parte de pago ya está registrada en el backend. Si lo que sigue
      // falla no se puede decir "no se pudo registrar": eso mandaba a reintentar un registro
      // hecho, y se perdían los avisos del pase a Desguace y del mail patrimonial.
      try {
        // Si fue a Desguace hay un movimiento de stock real detrás: se reporta su estado,
        // igual que en la baja, para que nadie lo dé por hecho si quedó trabado.
        const titulo =
          destino === SWAP_DESTINO.PENDIENTE
            ? "Parte de pago registrada. Falta definir el destino del equipo."
            : resp?.pase_estanteria
              ? "Parte de pago registrada. El taller ya había terminado la OS: el equipo pasó a la Estantería de Alquiler y se pidió el pase de su stock a STL."
              : "Parte de pago registrada.";
        const base = resp?.bejerman_sync_job
          ? `${titulo} ${describeBejermanStockJob(
              resp.bejerman_sync_job,
              resp?.bejerman_sync_label || "Movimiento de stock"
            )}`
          : titulo;
        anunciarPatrimonial(base, resp?.patrimonial_email, resp?.patrimonial_evento || "alta_mg");
        // Se pasa el cambio ya registrado para que quien abrió el modal pueda reflejarlo sin
        // esperar a que vuelva el refresco (el modal de salida lo usa para no quedar viejo).
        await onDone?.({ cambio: resp?.cambio ?? null, estado: resp?.estado });
      } catch {
        setErr("La parte de pago quedó registrada, pero no se pudo refrescar la pantalla.");
      }
    } finally {
      setSaving(false);
    }
  }

  async function deshacer() {
    if (saving || !state.canUndo) return;
    try {
      setSaving(true);
      setErr("");
      await deleteCambioEquipo(ingresoId);
      await onDone?.({ cambio: null });
      setNotice("Registro deshecho. El equipo sigue siendo del cliente y la OS quedó como antes.");
    } catch (e) {
      setErr(errorMessage(e, "No se pudo deshacer el cambio."));
    } finally {
      setSaving(false);
    }
  }

  const recibido =
    [row?.numero_serie, row?.numero_interno].filter(Boolean).join(" | ") || "el equipo del cliente";
  const noticeClass =
    emailStatus === "sent"
      ? "border-emerald-300 bg-emerald-50 text-emerald-800"
      : emailStatus === "failed" || emailStatus === "sin_destinatarios"
        ? "border-red-300 bg-red-100 text-red-800"
        : "border-amber-300 bg-amber-50 text-amber-800";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <div className="flex max-h-full w-full max-w-2xl flex-col overflow-hidden rounded bg-white shadow-lg">
        <div className="border-b px-4 py-3">
          <div className="text-lg font-semibold">
            {state.hasSwap && !state.sinEntrega ? "Cambio de equipo registrado" : "Parte de pago sin entrega"}
          </div>
          <div className="text-sm text-gray-600">
            {ingresoId ? `OS #${ingresoId}` : "Sin OS"} · {deviceCustomerTitle(row)}
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
          <div className="mb-3 rounded border bg-gray-50 p-3 text-sm">
            <div className="text-xs font-semibold uppercase text-gray-500">Equipo recibido</div>
            <div className="mt-0.5">
              <DeviceIdentifier row={row} />
            </div>
            <div className="text-xs text-gray-500">
              {[row?.marca, row?.modelo, tipoEquipoOf(row, "")].filter((v) => v && v !== "-").join(" · ")}
            </div>
          </div>

          {state.hasSwap ? (
            <div className="mb-3 rounded border border-blue-300 bg-blue-50 p-3 text-sm text-blue-900">
              <div className="font-medium">
                {state.sinEntrega
                  ? "Esta OS ya tiene una parte de pago registrada."
                  : "Esta OS ya tiene un cambio registrado."}
              </div>
              {state.sinEntrega || state.deliveredLabel ? (
                <div className="mt-0.5">
                  {state.sinEntrega
                    ? "No se entrega ningún equipo a cambio."
                    : `Se entrega: ${state.deliveredLabel}`}
                </div>
              ) : null}
              {state.orden ? (
                <Link className="mt-1 inline-block underline" to={deliveryOrderHref(state.orden.id)}>
                  Ver orden de cambio {state.orden.numero}
                </Link>
              ) : null}
              {state.destinoResumen ? (
                <div className="text-xs">Equipo recibido: {state.destinoResumen}.</div>
              ) : null}
              {!state.isLinked && !state.sinEntrega && !state.orden ? (
                <div className="mt-1 text-xs text-amber-800">
                  Es un cambio del circuito anterior, cargado como texto y sin equipo vinculado.
                </div>
              ) : null}
            </div>
          ) : null}

          {state.blockedReason ? (
            <div className="mb-3 rounded border border-amber-300 bg-amber-50 p-2 text-sm text-amber-800">
              {state.blockedReason}
            </div>
          ) : null}

          {state.canRegister ? (
            <>
              <div className="mb-3 rounded border p-3 text-sm">
                <div className="font-medium">Tomamos el equipo del cliente como parte de pago.</div>
                <div className="mt-1 text-xs text-gray-600">
                  Si el cliente se lleva otro equipo, armá una orden de cambio de equipos: el RT
                  deja registrado lo que se le vende y este equipo como recibido en parte de pago,
                  y la OS se cierra sola al emitirlo.
                </div>
                {canCreateOrder && !state.hasSwap ? (
                  <Link
                    className="mt-2 inline-block rounded border px-3 py-1.5 text-sm hover:bg-gray-50"
                    to={newSwapOrderHref(ingresoId)}
                    onClick={() => onClose?.()}
                  >
                    Crear orden de cambio con esta OS
                  </Link>
                ) : null}
              </div>

              <label className="mb-2 block">
                <div className="mb-1 text-sm text-gray-700">
                  Qué pasa con el equipo recibido
                </div>
                <select
                  className="w-full rounded border p-2 text-sm"
                  value={destino}
                  onChange={(e) => setDestino(e.target.value)}
                  disabled={saving}
                >
                  {SWAP_DESTINO_OPTIONS.map((opt) => (
                    <option
                      key={opt.value}
                      value={opt.value}
                      disabled={!canSetDestino && opt.patrimonial}
                    >
                      {opt.label}
                    </option>
                  ))}
                </select>
                <div className="mt-1 text-xs text-gray-600">
                  Los tres destinos de “Propiedad de SEPID” pasan el equipo a nuestro nombre;
                  “se decide después” lo deja como del cliente.
                </div>
                {!canSetDestino ? (
                  <div className="mt-1 text-xs text-gray-500">
                    El destino del equipo recibido lo define jefatura: vos registrás la parte de pago y
                    queda como “se decide después”.
                  </div>
                ) : null}
              </label>

              {necesitaMg ? (
                <label className="mb-2 block">
                  <div className="mb-1 text-sm text-gray-700">
                    Número interno MG <span className="text-gray-500">(opcional)</span>
                  </div>
                  <input
                    className="w-full rounded border p-2 text-sm"
                    value={numeroMg}
                    onChange={(e) => setNumeroMg(e.target.value)}
                    disabled={saving}
                    placeholder="MG 0001"
                  />
                  <div className="mt-1 text-xs text-gray-600">
                    Si lo dejás vacío el equipo queda igual como propio de MG BIO y se le
                    puede dar de baja a Desguace. El número se puede asignar después.
                  </div>
                </label>
              ) : null}

              <div className="mt-3 rounded border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-900">
                <div className="font-semibold">Revisá antes de confirmar</div>
                <div className="mt-1">
                  <span className="font-medium">Sale al cliente:</span> nada. Es una parte de
                  pago sin entrega de equipo.
                </div>
                <div>
                  <span className="font-medium">Queda en SEPID:</span> {recibido}
                </div>
                {destino === SWAP_DESTINO.DESGUACE ? (
                  <div className="mt-1 text-xs font-medium text-amber-800">
                    Pasa a propiedad de SEPID, la OS queda en baja y el equipo se mueve al depósito
                    de Desguace (DES) en Bejerman.
                  </div>
                ) : null}
                {destino === SWAP_DESTINO.VENTA ? (
                  <div className="mt-1 text-xs font-medium text-amber-800">
                    Pasa a propiedad de SEPID, la OS se cierra y el equipo se transfiere al depósito
                    de ventas (VAL) en Bejerman, para poder venderlo.
                  </div>
                ) : null}
                {destino === SWAP_DESTINO.MG ? (
                  <div className="mt-1 text-xs">
                    Pasa a propiedad de SEPID para el parque propio
                    {numeroMg.trim() ? ` como ${numeroMg.trim()}` : ""}. Si el taller ya terminó la
                    OS, el equipo pasa en el momento a la estantería de alquiler (STL); si no, sigue
                    en el taller como reparación interna y pasa cuando se la termine.
                  </div>
                ) : null}
                {destino === SWAP_DESTINO.PENDIENTE ? (
                  <div className="mt-1 text-xs font-medium text-amber-800">
                    Ojo: sin destino el equipo NO pasa a propiedad de SEPID, no se mueve el stock y
                    la OS no se puede liberar ni entregar hasta que alguien lo defina.
                  </div>
                ) : null}
                <div className="mt-1 text-xs">
                  Esta OS no genera remito ni mueve stock al cliente: el equipo se queda acá.
                </div>
              </div>
            </>
          ) : null}

          {err ? (
            <div className="mt-3 rounded border border-red-300 bg-red-100 p-2 text-sm text-red-800">
              {err}
            </div>
          ) : null}

          {notice ? (
            <div className={`mt-3 rounded border p-2 text-sm ${noticeClass}`}>{notice}</div>
          ) : null}
        </div>

        <div className="flex justify-end gap-2 border-t px-4 py-3">
          {state.canUndo && !notice ? (
            <button
              type="button"
              className="mr-auto rounded border border-red-300 px-3 py-1.5 text-sm text-red-700 hover:bg-red-50 disabled:opacity-50"
              onClick={deshacer}
              disabled={saving}
            >
              {state.sinEntrega ? "Deshacer parte de pago" : "Deshacer cambio"}
            </button>
          ) : null}
          <button
            type="button"
            className="rounded border px-3 py-1.5 text-sm"
            onClick={onClose}
            disabled={saving}
          >
            {notice || !state.canRegister ? "Cerrar" : "Cancelar"}
          </button>
          {!notice && state.canRegister ? (
            <button
              type="button"
              className="rounded bg-blue-600 px-3 py-1.5 text-sm text-white hover:bg-blue-700 disabled:opacity-50"
              onClick={confirmar}
              disabled={!puedeConfirmar}
            >
              {saving ? "Guardando..." : "Registrar parte de pago"}
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
