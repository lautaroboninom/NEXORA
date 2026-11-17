import { useEffect, useRef, useState } from "react";
import { AlertTriangle, X } from "lucide-react";

import { ResponsiveModalOverlay, ResponsiveModalPanel } from "./Responsive.jsx";
import {
  fetchBlobAuth,
  getDerivacionesPorIngreso,
  getProveedoresExternos,
  postDerivarIngreso,
} from "../lib/api";
import {
  catalogEquipmentLabel,
  deviceIdentifierPartsOf,
  formatDateOnly,
  formatOS,
  localDateInputValue,
} from "../lib/ui-helpers";

// Mismo criterio que el backend (derivations.CLOSED_INGRESO_STATES): estas OS no se derivan.
const ESTADOS_NO_DERIVABLES = new Set([
  "liberado",
  "entregado",
  "alquilado",
  "baja",
  "vendido_pendiente_entrega",
  "vendido_entregado",
]);

export const esDerivacionActiva = (d) =>
  !d?.fecha_entrega && ["derivado", "en_servicio"].includes(String(d?.estado || "").toLowerCase());

const LABEL_CLASS = "mb-1 block text-sm font-medium text-gray-700";

const formVacio = () => ({
  proveedor_id: "",
  fecha_deriv: localDateInputValue(),
  comentarios: "",
});

function ContactoItem({ label, children, className = "" }) {
  if (!children) return null;
  return (
    <div className={`min-w-0 ${className}`}>
      <dt className="text-[11px] font-semibold uppercase text-gray-500">{label}</dt>
      <dd className="whitespace-pre-line break-words text-sm text-gray-900">{children}</dd>
    </div>
  );
}

/**
 * Alta de una derivación a un servicio técnico externo. Al confirmar abre el
 * remito de derivación en una pestaña nueva y avisa con `onDerived`.
 */
export default function DerivarIngresoModal({ open, ingresoId, ingreso = null, derivacionActiva = null, onClose, onDerived }) {
  const [form, setForm] = useState(formVacio);
  const [proveedores, setProveedores] = useState([]);
  const [proveedoresCargando, setProveedoresCargando] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const busyRef = useRef(false); // barrera sincrónica contra doble submit

  useEffect(() => {
    if (!open) return;
    setForm(formVacio());
    setError("");
    let cancelado = false;
    setProveedoresCargando(true);
    (async () => {
      try {
        const rows = await getProveedoresExternos();
        if (!cancelado) setProveedores(rows || []);
      } catch (e) {
        if (!cancelado) setError(e?.message || "No se pudieron cargar los proveedores.");
      } finally {
        if (!cancelado) setProveedoresCargando(false);
      }
    })();
    return () => { cancelado = true; };
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape" && !saving) onClose?.();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose, saving]);

  if (!open) return null;

  const onChange = (e) => {
    const { name, value } = e.target;
    setForm((f) => ({ ...f, [name]: value }));
  };

  const abrirRemito = async (derivId, win) => {
    const { blob } = await fetchBlobAuth(`/api/ingresos/${ingresoId}/derivaciones/${derivId}/remito/`);
    const url = URL.createObjectURL(blob);
    if (win) { try { win.location = url; } catch { window.open(url, "_blank"); } } else { window.open(url, "_blank"); }
    setTimeout(() => URL.revokeObjectURL(url), 20000);
  };

  const abrirRemitoDerivacionAbierta = async (win) => {
    try {
      const list = await getDerivacionesPorIngreso(ingresoId);
      const abierta = Array.isArray(list) ? list.find(esDerivacionActiva) : null;
      if (abierta) {
        await abrirRemito(abierta.id, win);
        return;
      }
    } catch { /* noop */ }
    try { if (win) win.close(); } catch {}
  };

  const derivacionVigente = derivacionActiva
    || (ingreso?.derivacion_activa
      ? { id: ingreso.derivacion_id, proveedor: ingreso.derivacion_proveedor, fecha_deriv: ingreso.derivacion_fecha }
      : null);

  const verRemitoActivo = async () => {
    let win = null;
    try { win = window.open("", "_blank"); } catch (_) {}
    setError("");
    try {
      await abrirRemito(derivacionVigente.id, win);
    } catch (e) {
      try { if (win) win.close(); } catch {}
      setError(e?.message || "No se pudo abrir el remito de derivación.");
    }
  };

  const onSubmit = async (e) => {
    e.preventDefault();
    if (saving || busyRef.current) return;
    busyRef.current = true;
    setError("");
    if (!form.proveedor_id) {
      setError("Seleccioná un proveedor.");
      busyRef.current = false;
      return;
    }

    // Abrir ventana anticipada para evitar bloqueos de pop-ups tras await
    let win = null;
    try { win = window.open("", "_blank"); } catch (_) {}
    setSaving(true);
    try {
      const res = await postDerivarIngreso(ingresoId, {
        proveedor_id: Number(form.proveedor_id),
        fecha_deriv: form.fecha_deriv || null,
        comentarios: form.comentarios || null,
      });
      // Intentar abrir el remito de derivación inmediatamente.
      try {
        if (!res?.deriv_id) throw new Error("Sin derivación en la respuesta");
        await abrirRemito(res.deriv_id, win);
      } catch (_) {
        // Fallback: abrir la derivación activa si existe.
        await abrirRemitoDerivacionAbierta(win);
      }
      // La derivación ya quedó grabada: un fallo al refrescar la hoja no es un error de la derivación.
      try { await onDerived?.(res); } catch { /* noop */ }
      onClose?.();
    } catch (e) {
      setError(e?.data?.detail || e?.message || "No se pudo registrar la derivación.");
      // Si el POST falló por una derivación activa, intentar abrir el PDF correspondiente.
      await abrirRemitoDerivacionAbierta(win);
    } finally {
      setSaving(false);
      busyRef.current = false;
    }
  };

  const estado = String(ingreso?.estado || "").toLowerCase();
  const bloqueo = derivacionVigente
    ? "derivacion_activa"
    : ESTADOS_NO_DERIVABLES.has(estado)
      ? "os_cerrada"
      : "";
  const serial = ingreso ? deviceIdentifierPartsOf(ingreso, "").primary : "";
  const subtitulo = [
    formatOS(ingreso || ingresoId),
    catalogEquipmentLabel(ingreso, ""),
    serial ? `NS/MG: ${serial}` : "",
  ].filter(Boolean).join(" - ");
  const proveedor = proveedores.find((p) => String(p.id) === String(form.proveedor_id)) || null;
  const proveedorTieneContacto = Boolean(
    proveedor && (proveedor.contacto || proveedor.telefono || proveedor.email || proveedor.direccion || proveedor.notas)
  );

  return (
    <ResponsiveModalOverlay role="dialog" aria-modal="true" aria-labelledby="derivar-titulo" onClick={() => !saving && onClose?.()} className="bg-black/45">
      <ResponsiveModalPanel className="max-w-2xl" onClick={(event) => event.stopPropagation()}>
        <form onSubmit={onSubmit}>
          <div className="flex items-start justify-between gap-3 border-b px-4 py-3">
            <div className="min-w-0">
              <h2 id="derivar-titulo" className="text-lg font-semibold text-gray-950">Derivar equipo</h2>
              <div className="text-sm text-gray-600">{subtitulo}</div>
            </div>
            <button
              type="button"
              className="rounded p-1 text-gray-500 hover:bg-gray-100 hover:text-gray-900 disabled:opacity-60"
              onClick={onClose}
              disabled={saving}
              aria-label="Cerrar"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </button>
          </div>

          <div className="space-y-4 px-4 py-4">
            {bloqueo ? (
              <div className="flex flex-wrap items-start gap-3 rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                {bloqueo === "derivacion_activa" ? (
                  <>
                    <div className="min-w-0 flex-1">
                      <span className="font-semibold">El equipo ya está derivado</span>
                      {derivacionVigente?.proveedor ? ` a ${derivacionVigente.proveedor}` : ""}
                      {derivacionVigente?.fecha_deriv ? ` desde el ${formatDateOnly(derivacionVigente.fecha_deriv)}` : ""}.
                      {" "}Marcá la derivación como devuelta antes de registrar una nueva.
                    </div>
                    {derivacionVigente?.id ? (
                      <button
                        type="button"
                        onClick={verRemitoActivo}
                        className="rounded border border-amber-300 bg-white px-3 py-1 font-medium hover:bg-amber-100"
                      >
                        Ver remito
                      </button>
                    ) : null}
                  </>
                ) : (
                  <div className="min-w-0 flex-1">No se puede derivar una OS liberada, entregada o cerrada.</div>
                )}
              </div>
            ) : (
              <p className="text-sm text-gray-600">
                Al confirmar se genera el remito de derivación y se abre en una pestaña nueva.
              </p>
            )}

            <fieldset
              disabled={saving || Boolean(bloqueo)}
              className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_11rem]"
            >
              <div className="min-w-0">
                <label htmlFor="derivar-proveedor" className={LABEL_CLASS}>Proveedor</label>
                <select
                  id="derivar-proveedor"
                  name="proveedor_id"
                  value={form.proveedor_id}
                  onChange={onChange}
                  className="input disabled:bg-gray-100"
                  autoFocus
                >
                  <option value="">
                    {proveedoresCargando ? "Cargando proveedores..." : "Seleccioná un proveedor"}
                  </option>
                  {proveedores.map((p) => (
                    <option key={p.id} value={p.id}>{p.nombre}</option>
                  ))}
                </select>
                {!proveedoresCargando && proveedores.length === 0 && (
                  <p className="mt-1 text-xs text-gray-500">
                    No hay proveedores externos cargados. Se dan de alta en Sistema › Proveedores externos.
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="derivar-fecha" className={LABEL_CLASS}>Fecha de derivación</label>
                <input
                  id="derivar-fecha"
                  type="date"
                  name="fecha_deriv"
                  value={form.fecha_deriv}
                  onChange={onChange}
                  className="input disabled:bg-gray-100"
                />
              </div>

              {proveedor && (
                <div className="rounded border bg-gray-50 px-3 py-2 sm:col-span-2">
                  {proveedorTieneContacto ? (
                    <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
                      <ContactoItem label="Contacto">{proveedor.contacto}</ContactoItem>
                      <ContactoItem label="Teléfono">{proveedor.telefono}</ContactoItem>
                      <ContactoItem label="Email">
                        {proveedor.email ? (
                          <a href={`mailto:${proveedor.email}`} className="text-blue-600 hover:text-blue-800">
                            {proveedor.email}
                          </a>
                        ) : null}
                      </ContactoItem>
                      <ContactoItem label="Dirección">{proveedor.direccion}</ContactoItem>
                      <ContactoItem label="Notas" className="sm:col-span-2">{proveedor.notas}</ContactoItem>
                    </dl>
                  ) : (
                    <p className="text-sm text-gray-500">{proveedor.nombre} no tiene datos de contacto cargados.</p>
                  )}
                </div>
              )}

              <div className="sm:col-span-2">
                <label htmlFor="derivar-comentarios" className={LABEL_CLASS}>Comentarios</label>
                <textarea
                  id="derivar-comentarios"
                  name="comentarios"
                  value={form.comentarios}
                  onChange={onChange}
                  className="input disabled:bg-gray-100"
                  rows={4}
                  placeholder="Falla a revisar, accesorios que viajan con el equipo, indicaciones para el proveedor..."
                />
                <p className="mt-1 text-xs text-gray-500">
                  Se imprimen como Observaciones en el remito de derivación.
                </p>
              </div>
            </fieldset>

            {error ? (
              <div role="alert" className="rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </div>
            ) : null}
          </div>

          <div className="flex flex-col gap-2 border-t px-4 py-3 sm:flex-row sm:items-center sm:justify-end">
            <button
              type="button"
              className="rounded border px-3 py-2 text-sm hover:bg-gray-50 disabled:opacity-60"
              onClick={onClose}
              disabled={saving}
            >
              Cancelar
            </button>
            <button
              type="submit"
              className="btn w-full disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto"
              disabled={saving || Boolean(bloqueo)}
              aria-busy={saving ? "true" : "false"}
            >
              {saving ? "Derivando..." : "Derivar y generar remito"}
            </button>
          </div>
        </form>
      </ResponsiveModalPanel>
    </ResponsiveModalOverlay>
  );
}
