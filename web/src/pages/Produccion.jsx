import { useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "../context/AuthContext";
import { can, PERMISSION_CODES } from "../lib/permissions";
import {
  getProduccionCatalogo,
  getProduccionOrdenes,
  getProduccionOrden,
  postProduccionPreflight,
  postProduccionOrden,
  postProduccionConfirmar,
  postProduccionAnular,
} from "../lib/api";

const EMPTY_FORM = {
  producto_id: "",
  version_id: "",
  valvula_id: "",
  fuente_id: "",
  cantidad: "1",
  empresa: "SEPID",
  deposito: "VAL",
  comentario: "",
};

const PRODUCTOS_CON_EQUIPO_TERMINADO = new Set(["1101003", "1101005"]);

function serieIdentidad(value) {
  return String(value || "").trim().replace(/[\s-]+/g, "").toUpperCase();
}

const ESTADOS = {
  reservada: { texto: "Reservada", estilo: "bg-blue-100 text-blue-800" },
  confirmando: { texto: "Confirmando consumo", estilo: "bg-amber-100 text-amber-800" },
  confirmada: { texto: "Confirmada", estilo: "bg-green-100 text-green-800" },
  anulada: { texto: "Anulada", estilo: "bg-gray-100 text-gray-700" },
  requiere_revision: { texto: "Requiere revisión", estilo: "bg-red-100 text-red-800" },
};

const inputClass = "w-full rounded border border-gray-300 bg-white px-3 py-2 text-sm";
const buttonClass = "rounded px-3 py-2 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50";

function textoAviso(aviso) {
  if (typeof aviso === "string") return aviso;
  return aviso?.mensaje || aviso?.detalle || String(aviso?.codigo || "Revisá la disponibilidad.");
}

function cantidad(value) {
  if (value == null || value === "") return "—";
  const n = Number(value);
  return Number.isFinite(n) ? n.toLocaleString("es-AR", { maximumFractionDigits: 3 }) : String(value);
}

function etiquetaOrden(orden) {
  return orden?.numero || orden?.codigo || `Orden #${orden?.id ?? "—"}`;
}

function Estado({ valor }) {
  const estado = ESTADOS[valor] || { texto: valor || "Sin estado", estilo: "bg-gray-100 text-gray-700" };
  return <span className={`inline-flex rounded-full px-2 py-1 text-xs font-medium ${estado.estilo}`}>{estado.texto}</span>;
}

function TablaComponentes({ componentes, mostrarStock = true }) {
  if (!componentes?.length) {
    return <p className="py-3 text-sm text-gray-500">No se informaron componentes para esta configuración.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className={`${mostrarStock ? "min-w-[1100px]" : "min-w-[420px]"} w-full border-collapse text-sm`}>
        <thead className="bg-gray-50 text-left">
          <tr>
            <th className="border-b px-3 py-2">Componente</th>
            <th className="border-b px-3 py-2 text-right">Por unidad</th>
            <th className="border-b px-3 py-2 text-right">Para la tanda</th>
            {mostrarStock && <>
              <th className="border-b px-3 py-2 text-right">Stock real VAL</th>
              <th className="border-b px-3 py-2 text-right">Disponible VAL</th>
              <th className="border-b px-3 py-2 text-right">Reservas de presupuestos</th>
              <th className="border-b px-3 py-2 text-right">Reservas de producción</th>
              <th className="border-b px-3 py-2 text-right">Operaciones pendientes</th>
              <th className="border-b px-3 py-2 text-right">Disponible final</th>
              <th className="border-b px-3 py-2">Resultado</th>
            </>}
          </tr>
        </thead>
        <tbody>
          {componentes.map((item, index) => (
            <tr key={item.codigo || index} className={item.suficiente === false ? "bg-red-50" : ""}>
              <td className="border-b px-3 py-2">
                <div className="font-medium">{item.nombre || item.codigo || "Componente"}</div>
                {item.codigo && <div className="text-xs text-gray-500">{item.codigo}</div>}
              </td>
              <td className="border-b px-3 py-2 text-right">{cantidad(item.por_unidad)}</td>
              <td className="border-b px-3 py-2 text-right font-medium">{cantidad(item.requerido)}</td>
              {mostrarStock && <>
                <td className="border-b px-3 py-2 text-right">{cantidad(item.stock_real_val)}</td>
                <td className="border-b px-3 py-2 text-right">{cantidad(item.stock_disponible_val)}</td>
                <td className="border-b px-3 py-2 text-right">{cantidad(item.reservado_presupuestos)}</td>
                <td className="border-b px-3 py-2 text-right">{cantidad(item.reservado_produccion)}</td>
                <td className="border-b px-3 py-2 text-right">{cantidad(item.operaciones_pendientes)}</td>
                <td className="border-b px-3 py-2 text-right">{cantidad(item.disponible_final)}</td>
                <td className="border-b px-3 py-2">
                  {item.sin_control_stock ? (
                    <span className="text-gray-600" title="Este componente figura en la receta, pero no se reserva ni se emite a stock.">Sin control de stock</span>
                  ) : item.suficiente === true ? (
                    <span className="text-green-700">Alcanza</span>
                  ) : item.suficiente === false ? (
                    <span className="font-medium text-red-700">No disponible</span>
                  ) : (
                    <span className="text-gray-500">Sin verificar</span>
                  )}
                </td>
              </>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Produccion() {
  const { user } = useAuth();
  const puedeCrear = can(user, PERMISSION_CODES.ACTION_PRODUCTION_CREATE);
  const puedeConfirmar = can(user, PERMISSION_CODES.ACTION_PRODUCTION_CONFIRM);
  const puedeAnular = can(user, PERMISSION_CODES.ACTION_PRODUCTION_CANCEL);
  const [catalogo, setCatalogo] = useState(null);
  const [ordenes, setOrdenes] = useState([]);
  const [form, setForm] = useState(EMPTY_FORM);

  const [preflight, setPreflight] = useState(null);
  const preflightRevision = useRef(0);
  const [orden, setOrden] = useState(null);
  const [seriesInputs, setSeriesInputs] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [procesando, setProcesando] = useState("");
  const [error, setError] = useState("");
  const [mensaje, setMensaje] = useState("");

  const productos = (catalogo?.productos || []).filter((item) =>
    PRODUCTOS_CON_EQUIPO_TERMINADO.has(String(item.id)),
  );
  const valvulas = catalogo?.variantes?.valvula || [];
  const fuentes = catalogo?.variantes?.fuente || [];
  const producto = useMemo(
    () => productos.find((item) => String(item.id) === String(form.producto_id)),
    [productos, form.producto_id],
  );
  const versiones = producto?.versiones || [];
  const requiereVariantes = Boolean(producto?.requiere_variantes);
  const cantidadValida = /^\d+$/.test(String(form.cantidad).trim()) && Number(form.cantidad) > 0 && Number(form.cantidad) <= 10000;
  const formValido = Boolean(
    form.producto_id &&
    form.version_id &&
    cantidadValida &&
    form.empresa.trim() &&
    form.deposito.trim() &&
    (!requiereVariantes || (form.valvula_id && form.fuente_id)),
  );
  const codigoProductoOrden = String(orden?.producto_id ?? orden?.product_code ?? "");
  const requiereEquipoTerminado = PRODUCTOS_CON_EQUIPO_TERMINADO.has(codigoProductoOrden);
  const cantidadSeries = Number(orden?.cantidad || 0);
  const clavesSeries = seriesInputs.map(serieIdentidad);
  const seriesValidas = requiereEquipoTerminado &&
    Number.isInteger(cantidadSeries) && cantidadSeries > 0 &&
    seriesInputs.length === cantidadSeries &&
    seriesInputs.every((serie) => {
      const value = String(serie || "").trim();
      return value.length > 0 && value.length <= 26 && !/[\u0000-\u001f\u007f]/.test(value);
    }) &&
    clavesSeries.every((key) => key.length > 0) &&
    new Set(clavesSeries).size === clavesSeries.length;

  useEffect(() => {
    if (!orden?.id) {
      setSeriesInputs([]);
      return;
    }
    const stored = Array.isArray(orden.series) ? orden.series : [];
    setSeriesInputs(Array.from({ length: Math.max(0, Number(orden.cantidad) || 0) }, (_, index) => stored[index] || ""));
  }, [orden?.id, orden?.cantidad]);

  async function cargarCatalogo() {
    const data = await getProduccionCatalogo();
    setCatalogo(data);

  }

  async function cargarOrdenes() {
    const data = await getProduccionOrdenes();
    setOrdenes(Array.isArray(data) ? data : data?.ordenes || []);
  }

  useEffect(() => {
    let activo = true;
    Promise.all([getProduccionCatalogo(), getProduccionOrdenes()])
      .then(([catalogoData, ordenesData]) => {
        if (!activo) return;
        setCatalogo(catalogoData);
        setOrdenes(Array.isArray(ordenesData) ? ordenesData : ordenesData?.ordenes || []);

      })
      .catch((e) => {
        if (activo) setError(e?.message || "No se pudo cargar producción.");
      })
      .finally(() => {
        if (activo) setCargando(false);
      });
    return () => { activo = false; };
  }, []);

  function cambiarCampo(campo, valor) {
    preflightRevision.current += 1;
    setForm((anterior) => {
      const siguiente = { ...anterior, [campo]: valor };
      if (campo === "producto_id") {
        siguiente.version_id = "";
        siguiente.valvula_id = "";
        siguiente.fuente_id = "";
      }
      return siguiente;
    });
    setPreflight(null);

    setError("");
    setMensaje("");
  }

  function payload() {
    return {
      producto_id: Number(form.producto_id),
      version_id: Number(form.version_id),
      valvula_id: requiereVariantes ? Number(form.valvula_id) : null,
      fuente_id: requiereVariantes ? Number(form.fuente_id) : null,
      cantidad: Number(form.cantidad),
      empresa: form.empresa.trim(),
      deposito: form.deposito.trim(),
      comentario: form.comentario.trim(),
      ack_inconsistencia: false,
    };
  }

  async function verificar() {
    if (!formValido || procesando) return;
    const revision = ++preflightRevision.current;
    const seleccion = payload();
    setProcesando("preflight");
    setPreflight(null);
    setError("");
    setMensaje("");
    try {
      const resultado = await postProduccionPreflight(seleccion);
      if (revision === preflightRevision.current) setPreflight(resultado);
    } catch (e) {
      if (revision === preflightRevision.current) setError(e?.message || "No se pudo verificar la disponibilidad.");
    } finally {
      setProcesando("");
    }
  }

  async function reservar() {
    if (!puedeCrear || !formValido || !preflight?.puede_reservar) return;
    setProcesando("reservar");
    setError("");
    setMensaje("");
    try {
      const creada = await postProduccionOrden(payload());
      setOrden(creada?.orden || creada);
      setPreflight(null);
      setMensaje("Orden creada. Los componentes quedaron reservados en NEXORA para esta tanda.");
      try {
        await cargarOrdenes();
      } catch {
        setError("La orden se creó, pero no se pudo actualizar el listado. Usá Actualizar para verla.");
      }
    } catch (e) {
      setPreflight(null);
      setError((e?.message || "No se pudo comprobar el resultado de la solicitud.") + " Revisá las órdenes antes de intentar nuevamente.");
      try {
        await cargarOrdenes();
      } catch {
        // La respuesta de creación puede ser incierta; evitamos repetirla automáticamente.
      }
    } finally {
      setProcesando("");
    }
  }

  async function abrirOrden(id) {
    setProcesando("detalle");
    setError("");
    try {
      const data = await getProduccionOrden(id);
      setOrden(data?.orden || data);
    } catch (e) {
      setError(e?.message || "No se pudo abrir la orden.");
    } finally {
      setProcesando("");
    }
  }

  async function cambiarEstado(accion) {
    if (!orden?.id) return;
    const confirmar = accion === "confirmar";
    if (confirmar && (!puedeConfirmar || orden.estado !== "reservada")) return;
    if (confirmar && !requiereEquipoTerminado) {
      setError("Esta receta no corresponde a un equipo terminado A-550 o A-220 habilitado para ingreso.");
      return;
    }
    if (confirmar && !seriesValidas) {
      setError("Ingresá un NS físico válido y distinto por cada equipo terminado.");
      return;
    }
    if (!confirmar && (!puedeAnular || orden.estado !== "reservada")) return;
    const pregunta = confirmar
      ? "¿Confirmar la salida de componentes y el ingreso en Bejerman de cada equipo con costo cero provisional?"
      : "¿Anular esta orden y liberar sus reservas de stock?";
    if (!window.confirm(pregunta)) return;
    setProcesando(accion);
    setError("");
    setMensaje("");
    try {
      const data = confirmar
        ? await postProduccionConfirmar(orden.id, { series: seriesInputs.map((serie) => String(serie).trim()) })
        : await postProduccionAnular(orden.id);
      const actualizada = data?.orden || data;
      setOrden(actualizada);
      const estadoActual = actualizada?.estado || actualizada?.status;
      setMensaje(
        !confirmar
          ? "Orden anulada. Se liberaron las reservas."
          : estadoActual === "confirmada"
            ? "Salida de componentes e ingreso de equipos conciliados en Bejerman; el stock de componentes se actualizó en NEXORA."
            : estadoActual === "requiere_revision"
              ? "La orden requiere conciliación. Revisá el detalle antes de otra acción de stock."
              : "El consumo está en curso. Actualizá para consultar el resultado.",
      );
      try {
        await cargarOrdenes();
      } catch {
        setError("La acción se registró, pero no se pudo actualizar el listado. Usá Actualizar para consultarlo.");
      }
    } catch (e) {
      setError((e?.message || "No se pudo comprobar el resultado de la solicitud.") + " Revisá el estado de la orden antes de intentar nuevamente.");
      try {
        const actual = await getProduccionOrden(orden.id);
        setOrden(actual?.orden || actual);
        await cargarOrdenes();
      } catch {
        // El estado puede haber cambiado en el servidor; conservamos el error original.
      }
    } finally {
      setProcesando("");
    }
  }

  async function actualizar() {
    setProcesando("actualizar");
    setError("");
    try {
      await Promise.all([
        cargarCatalogo(),
        cargarOrdenes(),
        ...(orden?.id ? [getProduccionOrden(orden.id).then((data) => setOrden(data?.orden || data))] : []),
      ]);
    } catch (e) {
      setError(e?.message || "No se pudo actualizar producción.");
    } finally {
      setProcesando("");
    }
  }

  if (cargando) return <div className="p-4 text-sm text-gray-500">Cargando producción...</div>;

  return (
    <div className="mx-auto max-w-7xl space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Órdenes de producción</h1>
          <p className="mt-1 text-sm text-gray-600">
            Verificá los componentes de la tanda, reservá el stock en NEXORA y confirmá el consumo cuando corresponda.
          </p>
        </div>
        <button type="button" className={`${buttonClass} border bg-white hover:bg-gray-50`} onClick={actualizar} disabled={Boolean(procesando)}>
          Actualizar
        </button>
      </div>

      {error && <div role="alert" className="rounded border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</div>}
      {mensaje && <div role="status" className="rounded border border-green-300 bg-green-50 px-4 py-3 text-sm text-green-800">{mensaje}</div>}

      {puedeCrear && (
        <section className="rounded-lg border bg-white p-4 shadow-sm">
          <h2 className="mb-4 text-lg font-semibold">Nueva orden</h2>
          <p className="mb-4 text-sm text-gray-600">El disponible parte del stock de Bejerman en VAL y descuenta las reservas y operaciones pendientes de NEXORA. Se vuelve a verificar al confirmar.</p>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <label className="block text-sm font-medium">Producto
              <select className={inputClass} value={form.producto_id} onChange={(e) => cambiarCampo("producto_id", e.target.value)} disabled={Boolean(procesando)}>
                <option value="">Seleccioná un producto</option>
                {productos.map((item) => <option key={item.id} value={item.id}>{item.nombre}</option>)}
              </select>
            </label>
            <label className="block text-sm font-medium">Versión
              <select className={inputClass} value={form.version_id} onChange={(e) => cambiarCampo("version_id", e.target.value)} disabled={!producto || Boolean(procesando)}>
                <option value="">Seleccioná una versión</option>
                {versiones.map((item) => (
                  <option key={item.id} value={item.id} disabled={item.activa === false}>
                    {item.nombre}{item.activa === false ? " (inactiva)" : ""}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-sm font-medium">Cantidad de unidades
              <input className={inputClass} type="number" min="1" max="10000" step="1" value={form.cantidad} onChange={(e) => cambiarCampo("cantidad", e.target.value)} disabled={Boolean(procesando)} />
            </label>
            {requiereVariantes && (
              <>
                <label className="block text-sm font-medium">Variante de válvula
                  <select className={inputClass} value={form.valvula_id} onChange={(e) => cambiarCampo("valvula_id", e.target.value)} disabled={Boolean(procesando)}>
                    <option value="">Seleccioná una válvula</option>
                    {valvulas.map((item) => <option key={item.id} value={item.id}>{item.nombre}</option>)}
                  </select>
                </label>
                <label className="block text-sm font-medium">Variante de fuente
                  <select className={inputClass} value={form.fuente_id} onChange={(e) => cambiarCampo("fuente_id", e.target.value)} disabled={Boolean(procesando)}>
                    <option value="">Seleccioná una fuente</option>
                    {fuentes.map((item) => <option key={item.id} value={item.id}>{item.nombre}</option>)}
                  </select>
                </label>
              </>
            )}
            <div className="rounded border border-gray-200 bg-gray-50 px-3 py-2 text-sm">
              <span className="block font-medium">Empresa Bejerman</span>
              <span>SEPID</span>
            </div>
            <div className="rounded border border-gray-200 bg-gray-50 px-3 py-2 text-sm">
              <span className="block font-medium">Depósito Bejerman</span>
              <span>VAL</span>
            </div>
          </div>
          <label className="mt-4 block text-sm font-medium">Comentario
            <textarea className={inputClass} rows="2" value={form.comentario} onChange={(e) => cambiarCampo("comentario", e.target.value)} disabled={Boolean(procesando)} />
          </label>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button type="button" className={`${buttonClass} bg-blue-600 text-white hover:bg-blue-700`} onClick={verificar} disabled={!formValido || Boolean(procesando)}>
              {procesando === "preflight" ? "Verificando..." : "Verificar disponibilidad"}
            </button>
            {!formValido && <span className="text-sm text-gray-500">Completá producto, versión, cantidad y variantes requeridas.</span>}
          </div>

          {preflight && (
            <div className="mt-5 space-y-4">
              <div className={`rounded px-4 py-3 text-sm font-medium ${preflight.puede_reservar ? "bg-green-50 text-green-800" : "bg-red-50 text-red-800"}`}>
                {preflight.puede_reservar
                  ? "La tanda puede reservarse con la disponibilidad verificada."
                  : "La tanda no se puede reservar con la disponibilidad actual."}
              </div>
              {!!preflight.avisos?.length && (
                <div className="rounded border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                  <div className="font-medium">Avisos de disponibilidad</div>
                  <ul className="mt-1 list-disc pl-5">
                    {preflight.avisos.map((aviso, index) => <li key={index}>{textoAviso(aviso)}</li>)}
                  </ul>

                </div>
              )}
              <TablaComponentes componentes={preflight.componentes} />
              <button type="button" className={`${buttonClass} bg-green-700 text-white hover:bg-green-800`} onClick={reservar} disabled={!preflight.puede_reservar || Boolean(procesando)}>
                {procesando === "reservar" ? "Reservando..." : "Crear orden y reservar stock"}
              </button>
            </div>
          )}
        </section>
      )}

      <section className="rounded-lg border bg-white p-4 shadow-sm">
        <h2 className="mb-3 text-lg font-semibold">Órdenes</h2>
        {!ordenes.length ? (
          <p className="text-sm text-gray-500">Todavía no hay órdenes de producción.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[620px] text-left text-sm">
              <thead className="bg-gray-50"><tr>
                <th className="px-3 py-2">Orden</th><th className="px-3 py-2">Producto</th>
                <th className="px-3 py-2">Versión</th><th className="px-3 py-2 text-right">Unidades</th>
                <th className="px-3 py-2">Estado</th><th className="px-3 py-2"></th>
              </tr></thead>
              <tbody>
                {ordenes.map((item) => (
                  <tr key={item.id} className="border-t">
                    <td className="px-3 py-2 font-medium">{etiquetaOrden(item)}</td>
                    <td className="px-3 py-2">{item.producto_nombre || item.producto?.nombre || "—"}</td>
                    <td className="px-3 py-2">{item.version_nombre || item.version?.nombre || "—"}</td>
                    <td className="px-3 py-2 text-right">{cantidad(item.cantidad)}</td>
                    <td className="px-3 py-2"><Estado valor={item.estado} /></td>
                    <td className="px-3 py-2 text-right">
                      <button type="button" className="text-blue-700 hover:underline" onClick={() => abrirOrden(item.id)} disabled={Boolean(procesando)}>Ver detalle</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {orden && (
        <section className="rounded-lg border bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">{etiquetaOrden(orden)}</h2>
            <Estado valor={orden.estado} />
          </div>
          <div className="mt-3 grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div><span className="text-gray-500">Producto: </span>{orden.producto_nombre || orden.producto?.nombre || "—"}</div>
            <div><span className="text-gray-500">Versión: </span>{orden.version_nombre || orden.version?.nombre || "—"}</div>
            <div><span className="text-gray-500">Cantidad: </span>{cantidad(orden.cantidad)}</div>
            <div><span className="text-gray-500">Empresa / depósito: </span>{orden.empresa || "—"} / {orden.deposito || "—"}</div>
          </div>
          {orden.comentario && <p className="mt-3 text-sm text-gray-700">{orden.comentario}</p>}
          {Array.isArray(orden.documentos) && orden.documentos.length > 0 ? (
            <div className="mt-3 rounded border bg-gray-50 p-3 text-sm">
              <h3 className="font-medium">Comprobantes Bejerman</h3>
              <ul className="mt-1 space-y-1">
                {orden.documentos.map((documento) => (
                  <li key={`${documento.tipo}-${documento.numero}`}>
                    <span className="font-medium">{documento.tipo} {documento.numero}</span>
                    <span className="ml-2 text-gray-600">{documento.estado}</span>
                    {documento.error && <span className="ml-2 text-red-700">{documento.error}</span>}
                  </li>
                ))}
              </ul>
            </div>
          ) : orden.bejerman_comprobante ? (
            <p className="mt-3 text-sm text-gray-700"><span className="font-medium">Comprobante Bejerman: </span>{String(orden.bejerman_comprobante)}</p>
          ) : null}
          {Array.isArray(orden.series) && orden.series.length > 0 && (
            <p className="mt-3 text-sm text-gray-700"><span className="font-medium">NS registrados como partida: </span>{orden.series.join(", ")}</p>
          )}
          {orden.error && <div role="alert" className="mt-4 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">{orden.error}</div>}
          {orden.estado === "confirmando" && <p className="mt-3 text-sm text-amber-800">La salida e ingreso de stock están en curso. Actualizá para consultar el resultado.</p>}
          {orden.estado === "requiere_revision" && <p className="mt-3 text-sm text-red-800">La orden requiere revisión antes de realizar otra acción de stock.</p>}
      {orden.estado === "reservada" && puedeConfirmar && requiereEquipoTerminado && (
        <div className="mt-4 rounded border border-amber-300 bg-amber-50 p-4">
          <h3 className="font-medium">NS reales de los equipos terminados</h3>
          <p className="mt-1 text-sm text-amber-900">Ingresá el número de serie físico de cada unidad. Se usará como partida en Bejerman VAL. El ingreso quedará con costo cero provisional hasta implementar el cálculo del costo real de los componentes; no se creará una ficha de equipo en NEXORA.</p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {Array.from({ length: cantidadSeries }, (_, index) => (
              <label key={`${orden.id}-${index}`} className="block text-sm font-medium">
                Unidad {index + 1} de {cantidadSeries}
                <input
                  className={inputClass}
                  type="text"
                  maxLength={26}
                  autoComplete="off"
                  value={seriesInputs[index] || ""}
                  onChange={(event) => setSeriesInputs((current) => current.map((value, row) => row === index ? event.target.value : value))}
                  disabled={Boolean(procesando)}
                  aria-label={`Número de serie físico de la unidad ${index + 1}`}
                />
              </label>
            ))}
          </div>
          {seriesInputs.some(Boolean) && !seriesValidas && <p role="alert" className="mt-2 text-sm text-red-700">Completá cada NS con hasta 26 caracteres y verificá que no haya duplicados.</p>}
        </div>
      )}
      {orden.estado === "reservada" && puedeConfirmar && !requiereEquipoTerminado && (
        <p className="mt-3 text-sm text-red-700">Esta receta no puede confirmarse como producto terminado: el ingreso automático está habilitado únicamente para MoviVac A-550 y A-220.</p>
      )}
          <div className="mt-4">
            <h3 className="mb-2 font-medium">Componentes de la orden</h3>
            <TablaComponentes componentes={orden.componentes || orden.items || []} mostrarStock={false} />
          </div>
          {orden.estado === "reservada" && (
            <div className="mt-4 flex flex-wrap gap-3">
              {puedeConfirmar && (
                <button type="button" className={`${buttonClass} bg-green-700 text-white hover:bg-green-800`} onClick={() => cambiarEstado("confirmar")} disabled={Boolean(procesando) || !seriesValidas}>
                  Confirmar salida e ingreso en Bejerman
                </button>
              )}
              {puedeAnular && (
                <button type="button" className={`${buttonClass} border border-red-300 bg-white text-red-700 hover:bg-red-50`} onClick={() => cambiarEstado("anular")} disabled={Boolean(procesando)}>
                  Anular y liberar reservas
                </button>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
