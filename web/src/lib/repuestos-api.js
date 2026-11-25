import { api } from "./api";

export const REPUESTOS_DEPOSITOS = ["VAL", "SAR"];
export const cantidadRepuesto = (value) => value == null || value === "" ? "—" : Number(value).toLocaleString("es-AR", { maximumFractionDigits: 2 });

export { DEPOSITO_TALLER, stockRepuesto } from "./repuestos-inventario.js";

const queryString = (params = {}) => {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") query.set(key, String(value));
  });
  return query.toString();
};

export const getInventarioRepuestos = (params = {}) => api.get(`/api/repuestos/?${queryString(params)}`);
export const getMovimientosRepuestos = (params = {}) => api.get(`/api/repuestos/movimientos/?${queryString(params)}`);
export const getSincronizacionRepuestos = () => api.get("/api/repuestos/sincronizacion/");
export const solicitarSincronizacionRepuestos = () => api.post("/api/repuestos/sincronizacion/", {});
export const vincularRepuestoBejerman = (id, codigo) => api.post(`/api/repuestos/${id}/vinculo-bejerman/`, { codigo });
// Busca en el maestro de Bejerman por código o descripción; cada resultado dice si ya tiene ficha en NEXORA.
export const buscarArticulosBejerman = (q) => api.get(`/api/repuestos/bejerman/articulos/?${queryString({ q })}`);
export const getAltaBejermanRepuesto = (id, modelo = "") => api.get(`/api/repuestos/${id}/alta-bejerman/?${queryString({ modelo })}`);
export const crearAltaBejermanRepuesto = (id, payload) => api.post(`/api/repuestos/${id}/alta-bejerman/`, payload);
export const verificarAltaBejermanRepuesto = (id) => api.post(`/api/repuestos/${id}/alta-bejerman/verificar/`, {});
export const getRepuestosResponsables = () => api.get("/api/repuestos/stock-permisos/responsables/");
export const registrarConteoRepuesto = (id, payload) => api.post(`/api/repuestos/${id}/conteo/`, payload);
export const getOperacionesRepuestos = () => api.get("/api/repuestos/operaciones/?estado=pendientes");
export const resolverOperacionRepuestos = (id, items) => api.post(`/api/repuestos/operaciones/${id}/resolver/`, { items });
export const verificarOperacionRepuestos = (id) => api.post(`/api/repuestos/operaciones/${id}/verificar/`, {});
export const descartarOperacionRepuestos = (id) => api.post(`/api/repuestos/operaciones/${id}/descartar/`, {});

export const buscarProveedoresCompra = (search) => api.get(`/api/bejerman/purchase-providers/?${new URLSearchParams({ companyKey: "SEPID", search, origin: "repuestos" })}`);
export const crearCompraRepuestos = (payload) => api.post("/api/bejerman/purchase-entries/", payload);
export const actualizarCompraRepuestos = (id, payload) => api.patch(`/api/bejerman/purchase-entries/${id}/`, payload);
export const validarCompraRepuestos = (id) => api.post(`/api/bejerman/purchase-entries/${id}/validate/`, { checkRemote: true });
export const emitirCompraRepuestos = (id, payload) => api.post(`/api/bejerman/purchase-entries/${id}/emit/`, payload);
export const verificarCompraRepuestos = (id) => api.post(`/api/bejerman/purchase-entries/${id}/verify/`, {});
