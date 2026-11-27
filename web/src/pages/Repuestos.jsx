import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import ComboInput from "../components/ComboInput";
import { useAuth } from "../context/AuthContext";
import { normalizeRole } from "../lib/authz";
import { can, PERMISSION_CODES } from "../lib/permissions";
import { formatMoney, norm } from "../lib/ui-helpers";
import { parseSort } from "../lib/table-sort.js";
import { downloadXlsx } from "../lib/spreadsheets.js";
import {
  getRepuestosConfig,
  getRepuestoDetalle,
  patchRepuesto,
  patchRepuestosConfig,
  getRepuestosCambios,
  getRepuestosSubrubros,
  postRepuestosSubrubro,
  patchRepuestosSubrubro,
  deleteRepuestosSubrubro,
  getRepuestosStockPermisos,
  postRepuestosStockPermiso,
  patchRepuestosStockPermiso,
  getMarcas,
  getModelos,
  getVariantesPorModelo,
  getTecnicos,
  getProveedoresExternos,
  deleteRepuesto,
} from "../lib/api";
import { DesktopTableWrap, MobileDataCard, MobileDataField, MobileDataList } from "../components/Responsive.jsx";
import { MobileSortControl, SortableTh } from "../components/TableSortControls.jsx";
import RepuestoCreateModal from "../components/RepuestoCreateModal.jsx";
import RepuestosCompraModal from "../components/RepuestosCompraModal.jsx";
import RepuestoGestionModal from "../components/RepuestoGestionModal.jsx";
import RepuestosOperaciones from "../components/RepuestosOperaciones.jsx";
import RepuestosMovimientosTabla from "../components/RepuestosMovimientosTabla.jsx";
import { RepuestosFiltros, RepuestosSincronizacion, RepuestoEstado, RepuestoStockResumen } from "../components/RepuestosInventario.jsx";
import { cantidadRepuesto, getInventarioRepuestos, getRepuestosResponsables, stockRepuesto } from "../lib/repuestos-api";
import { normalizarUnidad, UNIDADES } from "../lib/repuestos-unidades";
import { equiposSinCubrir, hayEquiposYaAgregados, motivoEquipoCubierto } from "../lib/repuestos-equipos";
import {
  codigoOficialRepuesto,
  cumpleDepositoRepuesto,
  cumpleDisponibilidadRepuesto,
  cumpleTipoRepuesto,
  esRepuestoUsado,
  etiquetaDeposito,
  fechaLote,
} from "../lib/repuestos-inventario.js";

const Input = (p) => <input {...p} className="border rounded p-2 w-full" />;

const Chip = ({ children, tone = "gray" }) => {
  const tones = {
    gray: "bg-gray-100 text-gray-700 border-gray-200",
    yellow: "bg-yellow-100 text-yellow-800 border-yellow-200",
    red: "bg-red-100 text-red-700 border-red-200",
    green: "bg-green-100 text-green-700 border-green-200",
    blue: "bg-blue-100 text-blue-700 border-blue-200",
  };
  const cls = tones[tone] || tones.gray;
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs border ${cls}`}>
      {children}
    </span>
  );
};

const Tabs = ({ value, onChange, items }) => (
  <div className="border-b mb-3 flex flex-wrap gap-2">
    {items.map((it) => (
      <button
        key={it.value}
        className={`px-3 py-1.5 rounded-t ${value === it.value ? "bg-white border border-b-0" : "text-gray-600 hover:text-black"}`}
        onClick={() => onChange(it.value)}
        type="button"
      >
        {it.label}
      </button>
    ))}
  </div>
);

const formatTs = (s) => (s ? new Date(s).toLocaleString("es-AR") : "-");
const normalizeEquipoToken = (value) =>
  norm(value).replace(/\s+/g, " ").trim();

const splitEquipoParts = (value) =>
  (value ?? "")
    .split("|")
    .map((part) => part.trim())
    .filter(Boolean);

const parseEquipoLines = (value) =>
  (value ?? "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

const isPrefixParts = (shortParts, longParts) => {
  if (shortParts.length > longParts.length) return false;
  for (let i = 0; i < shortParts.length; i += 1) {
    const shortPart = normalizeEquipoToken(shortParts[i]);
    const longPart = normalizeEquipoToken(longParts[i]);
    if (!longPart.startsWith(shortPart)) return false;
  }
  return true;
};

const matchEquipoEntry = (filterRaw, entryRaw) => {
  const filter = (filterRaw || "").trim();
  if (!filter) return true;
  const entryParts = splitEquipoParts(entryRaw);
  if (!entryParts.length) return false;
  if (!filter.includes("|")) {
    const needle = normalizeEquipoToken(filter);
    return entryParts.some((part) => normalizeEquipoToken(part).includes(needle));
  }
  const filterParts = splitEquipoParts(filter);
  if (!filterParts.length) return false;
  return isPrefixParts(filterParts, entryParts) || isPrefixParts(entryParts, filterParts);
};

const matchEquipoFilter = (filterRaw, estadoRaw) => {
  const filter = (filterRaw || "").trim();
  if (!filter) return true;
  const entries = parseEquipoLines(estadoRaw);
  if (!entries.length) return false;
  return entries.some((entry) => matchEquipoEntry(filter, entry));
};

// La fecha del último conteo la pone el conteo y el vencimiento sale de cada lote en
// Bejerman: no se editan a mano. Categoría y ubicación ya no se usan.
const DETAIL_FIELDS = [
  "nombre",
  "tipo_articulo",
  "unidad_medida",
  "marca_fabricante",
  "nro_parte",
  "estado",
  "notas",
  "fecha_ultima_compra",
];

const TIPO_ARTICULO_OPTIONS = [
  { value: "nuevo", label: "Nuevo · stock en Bejerman (VAL y SAR)" },
  { value: "usado", label: "Usado · stock sólo en NEXORA (Taller)" },
];

const REPUESTOS_SORT_OPTIONS = [
  { value: "codigo", label: "Código" },
  { value: "nombre", label: "Nombre" },
  { value: "multiplicador", label: "Multiplicador" },
  { value: "stock", label: "Stock" },
  { value: "stock_min", label: "Stock mínimo" },
];

const EMPTY_SUBRUBRO_FORM = {
  codigo: "",
  nombre: "",
};

const COST_CURRENCY_OPTIONS = [
  { value: "USD", label: "U$D" },
  { value: "ARS", label: "$" },
];

/**
 * Repuestos component - Manages spare parts inventory system
 * 
 * Provides comprehensive spare parts (repuestos) management including:
 * - Stock tracking with alert levels and negative stock detection
 * - Dynamic pricing based on USD exchange rate and multipliers
 * - Permission system for technicians to edit stock
 * - Supplier management with lead times and priorities
 * - Movement history and change tracking
 * - Export to CSV and Excel
 * - Configuration management for exchange rates and general multipliers
 * 
 * Role-based access control:
 * - Jefes (managers) and JefeVeedores: Full management access
 * - Tecnicos (technicians): Same access as Jefes while a 24h permission is active (costs aside)
 * - Admins: Cost visibility
 * 
 * Features:
 * - Search filtering by code or name
 * - Inline editing for stock, minimum stock, and multipliers
 * - Detailed view with tabs for specifications, suppliers, and movements
 * - Batch loading with pagination (500 items per page)
 * - Real-time validation and change tracking
 * - Temporary permission system (24-hour duration)
 * - Movement history per item
 * - Audit trail of name changes
 * 
 * @component
 * @returns {JSX.Element} The complete repuestos management interface
 * 
 * @requires useAuth - Authentication context hook
 * @requires useRef - React reference hook
 * @requires useState - React state management
 * @requires useEffect - React side effects
 * @requires useMemo - React memoization
 * @requires Fragment - React fragment for grouping
 * 
 * @example
 * import Repuestos from '@/pages/Repuestos';
 * 
 * export default function App() {
 *   return <Repuestos />;
 * }
 */
function numeroOpcional(value) {
  if (value == null || String(value).trim() === "") return null;
  const n = Number(String(value).replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

// Calcula costo en ARS, multiplicador y precio de venta con lo que se está editando,
// con la misma cuenta que el backend, para verlos sin tener que guardar.
function previsualizarPrecio({ draft, data, config, usarDraftCosto, usarDraftMult }) {
  const moneda = (usarDraftCosto ? draft?.costo_moneda : data?.costo_moneda) || "USD";
  const valor = numeroOpcional(usarDraftCosto ? draft?.costo_valor : data?.costo_valor);
  let costoArs = numeroOpcional(data?.costo_ars);
  if (usarDraftCosto) {
    if (valor == null) costoArs = null;
    else if (moneda === "ARS") costoArs = valor;
    else {
      const dolar = numeroOpcional(config?.dolar_ars);
      costoArs = dolar != null ? valor * dolar : null;
    }
    if (costoArs != null) costoArs = Math.round(costoArs * 100) / 100;
  }
  let mult = numeroOpcional(data?.multiplicador_aplicado);
  if (usarDraftMult) {
    mult = numeroOpcional(draft?.multiplicador) ?? numeroOpcional(config?.multiplicador_general);
  }
  const precio =
    costoArs != null && mult != null ? Math.round(costoArs * mult * 100) / 100 : null;
  return { costoArs, mult, precio };
}

export default function Repuestos() {
  const { user } = useAuth();
  const role = normalizeRole(user?.rol);
  const isTech = role === "tecnico";
  const permanentTech = isTech && can(user, PERMISSION_CODES.ACTION_SPARE_PARTS_MANAGE_PERMANENT);
  const hasManagePermission = can(user, PERMISSION_CODES.ACTION_SPARE_PARTS_MANAGE) || permanentTech;
  const canManage24hPermissions = can(
    user,
    PERMISSION_CODES.ACTION_SPARE_PARTS_MANAGE_24H_PERMISSIONS,
  );
  // El mismo permiso con el que el backend manda y acepta costos. Antes el front decidía
  // con otro criterio: el técnico veía la columna vacía y admin no la veía aunque le llegara.
  const canSeeCosts = can(user, PERMISSION_CODES.ACTION_SPARE_PARTS_VIEW_COSTS);

  const [items, setItems] = useState([]);
  const [q, setQ] = useState("");
  const [equipo, setEquipo] = useState("");
  const [subrubroFiltro, setSubrubroFiltro] = useState("");
  const [tipoFiltro, setTipoFiltro] = useState("");
  const [depositoFiltro, setDepositoFiltro] = useState("");
  const [operacionesKey, setOperacionesKey] = useState(0);
  const [disponibilidadFiltro, setDisponibilidadFiltro] = useState("");
  const [estadoFicha, setEstadoFicha] = useState("activo");
  const [gestion, setGestion] = useState(null);
  const [compraInitialItem, setCompraInitialItem] = useState(null);
  const [sort, setSort] = useState("");
  const parsedSort = parseSort(sort);
  const orderBy = parsedSort.field || "codigo";
  const orderDir = parsedSort.field ? parsedSort.direction : "desc";
  const [config, setConfig] = useState(null);
  const [history, setHistory] = useState([]);
  const [cfgForm, setCfgForm] = useState({ dolar_ars: "", multiplicador_general: "" });
  const [drafts, setDrafts] = useState({});
  const [detalles, setDetalles] = useState({});
  const [openId, setOpenId] = useState(null);
  const [movimientosOpen, setMovimientosOpen] = useState(false);
  const [cambios, setCambios] = useState([]);
  const [cambiosOpen, setCambiosOpen] = useState(false);
  const [cambiosLoading, setCambiosLoading] = useState(false);
  const [cambiosErr, setCambiosErr] = useState("");
  const [permisos, setPermisos] = useState([]);
  const [permisosLoading, setPermisosLoading] = useState(false);
  const [permisosErr, setPermisosErr] = useState("");
  const [permSaving, setPermSaving] = useState(false);
  const [permForm, setPermForm] = useState({ tecnico_id: "" });
  const [tecnicos, setTecnicos] = useState([]);
  const [responsables, setResponsables] = useState(null);
  const [altaBejermanHabilitada, setAltaBejermanHabilitada] = useState(false);
  const [proveedores, setProveedores] = useState([]);
  const [subrubros, setSubrubros] = useState([]);
  const [subrubrosLoading, setSubrubrosLoading] = useState(false);
  const [subrubrosErr, setSubrubrosErr] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [loading, setLoading] = useState(false);
  const [cfgLoading, setCfgLoading] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [compraOpen, setCompraOpen] = useState(false);
  const [subrubrosOpen, setSubrubrosOpen] = useState(false);
  const [subrubroForm, setSubrubroForm] = useState(() => ({ ...EMPTY_SUBRUBRO_FORM }));
  const [subrubroEditCodigo, setSubrubroEditCodigo] = useState("");
  const [subrubroSaving, setSubrubroSaving] = useState(false);
  const [subrubroDeletingCodigo, setSubrubroDeletingCodigo] = useState("");
  const menuRef = useRef(null);
  const menuButtonRef = useRef(null);
  const [equipOptionsAll, setEquipOptionsAll] = useState([]);
  const [equipOptionsLoading, setEquipOptionsLoading] = useState(false);
  const [equipOptionsErr, setEquipOptionsErr] = useState("");
  const [equipOpenId, setEquipOpenId] = useState(null);

  const filtered = useMemo(() => {
    const needle = norm(q);
    const equipoNeedle = (equipo || "").trim();
    return (items || []).filter((it) => {
      if (
        needle &&
        !norm(it?.codigo || "").includes(needle) &&
        !norm(it?.bejerman_codigo || "").includes(needle) &&
        !norm(it?.nombre || "").includes(needle) &&
        !norm(it?.nro_parte || "").includes(needle)
      ) {
        return false;
      }
      if (subrubroFiltro && it.subrubro_codigo !== subrubroFiltro) return false;
      if (!cumpleTipoRepuesto(it, tipoFiltro) || !cumpleDepositoRepuesto(it, depositoFiltro)) return false;
      if (equipoNeedle && !matchEquipoFilter(equipoNeedle, it?.estado || "")) return false;
      return cumpleDisponibilidadRepuesto(it, disponibilidadFiltro, depositoFiltro);
    });
  }, [q, equipo, items, subrubroFiltro, tipoFiltro, depositoFiltro, disponibilidadFiltro]);
  const equiposFiltro = useMemo(() => [...new Set(items.flatMap((item) => parseEquipoLines(item.estado)))].sort((a, b) => a.localeCompare(b, "es")), [items]);

  const equipOptionsIndex = useMemo(() => {
    return (equipOptionsAll || []).map((opt) => ({
      raw: opt,
      norm: normalizeEquipoToken(opt),
    }));
  }, [equipOptionsAll]);

  const equipOptionsMap = useMemo(() => {
    const map = new Map();
    equipOptionsIndex.forEach((opt) => {
      if (!opt.norm) return;
      if (!map.has(opt.norm)) {
        map.set(opt.norm, opt.raw);
      }
    });
    return map;
  }, [equipOptionsIndex]);

  const equipOptionsLoadingUi =
    equipOptionsLoading || (!equipOptionsAll.length && !equipOptionsErr);

  // Lo ya agregado a ese repuesto, y todo lo que cuelga de ello, deja de ofrecerse.
  function filterEquipOptions(input, lineas) {
    const needle = normalizeEquipoToken(input);
    const raws = equiposSinCubrir(equipOptionsIndex.map((opt) => opt.raw), lineas);
    if (!needle) return raws;
    return raws.filter((raw) => normalizeEquipoToken(raw).includes(needle));
  }

  const activePerm = useMemo(() => {
    if (!isTech) return null;
    const uid = Number(user?.id || 0);
    if (!uid) return null;
    return (permisos || []).find((p) => Number(p?.tecnico_id) === uid) || null;
  }, [permisos, isTech, user?.id]);

  // El técnico habilitado por 24 h, o sin vencimiento desde sus permisos, edita la sección igual
  // que jefatura. Los costos siguen atados a su propio permiso y habilitar o revocar permisos de
  // 24 h queda en jefatura.
  const canManage =
    permanentTech || (
      hasManagePermission &&
      (["jefe", "jefe_veedor", "jefe_suplente"].includes(role) || !!activePerm)
    );
  const canEditCost = canManage && canSeeCosts;
  const canManageSubrubros = canManage;
  const canViewCambios = canManage;
  const canEditStock = canManage;
  const canEditDetalle = canEditStock;
  const canDelete = canEditStock;
  const colCount = 5;
  async function loadConfig() {
    try {
      setErr("");
      const data = await getRepuestosConfig();
      const cfg = data?.config || null;
      setConfig(cfg);
      setHistory(data?.history || []);
      setCfgForm({
        dolar_ars: cfg?.dolar_ars != null ? String(cfg.dolar_ars) : "",
        multiplicador_general:
          cfg?.multiplicador_general != null
            ? String(cfg.multiplicador_general)
            : "",
      });
    } catch (e) {
      setErr(e?.message || "No se pudieron cargar los ajustes");
    }
  }

  async function loadRepuestos() {
    try {
      setErr("");
      setLoading(true);
      const pageSize = 500;
      const all = [];
      let offset = 0;
      for (let i = 0; i < 50; i++) {
        const rows = await getInventarioRepuestos({
          limit: pageSize,
          offset,
          order: orderBy,
          dir: orderDir,
          estado_ficha: estadoFicha,
        });
        const batch = Array.isArray(rows) ? rows : [];
        all.push(...batch);
        if (batch.length < pageSize) break;
        offset += batch.length;
      }
      setItems(all);
    } catch (e) {
      setErr(e?.message || "No se pudo cargar repuestos");
      setItems([]);
    } finally {
      setLoading(false);
    }
  }

  async function loadPermisos() {
    try {
      setPermisosErr("");
      setPermisosLoading(true);
      const rows = await getRepuestosStockPermisos();
      setPermisos(rows || []);
    } catch (e) {
      setPermisosErr(e?.message || "No se pudieron cargar permisos");
      setPermisos([]);
    } finally {
      setPermisosLoading(false);
    }
  }

  async function loadTecnicos() {
    if (!canManage24hPermissions) return;
    try {
      const rows = await getTecnicos();
      setTecnicos(rows || []);
    } catch {
      setTecnicos([]);
    }
    try {
      const rows = await getRepuestosResponsables();
      setResponsables(Array.isArray(rows) ? rows : []);
    } catch {
      setResponsables(null);
    }
  }

  async function loadProveedores() {
    if (!canEditStock) return;
    try {
      const rows = await getProveedoresExternos();
      setProveedores(rows || []);
    } catch {
      setProveedores([]);
    }
  }

  async function loadSubrubros() {
    try {
      setSubrubrosErr("");
      setSubrubrosLoading(true);
      const rows = await getRepuestosSubrubros();
      setSubrubros(rows || []);
    } catch (e) {
      setSubrubrosErr(e?.message || "No se pudieron cargar subrubros");
      setSubrubros([]);
    } finally {
      setSubrubrosLoading(false);
    }
  }

  async function loadEquipOptionsAll() {
    if (equipOptionsLoading) return;
    if ((equipOptionsAll || []).length) return;
    try {
      setEquipOptionsErr("");
      setEquipOptionsLoading(true);
      const marcas = await getMarcas();
      const allOptions = new Map();
      const addOption = (value) => {
        const cleaned = (value || "").trim();
        if (!cleaned) return;
        const key = normalizeEquipoToken(cleaned);
        if (!key || allOptions.has(key)) return;
        allOptions.set(key, cleaned);
      };

      for (const marca of marcas || []) {
        const marcaNombre = (marca?.nombre || marca?.name || "").trim();
        if (!marcaNombre) continue;
        addOption(marcaNombre);
        const modelos = await getModelos(marca.id);
        const modelosArr = Array.isArray(modelos) ? modelos : [];

        for (const modelo of modelosArr) {
          const modeloNombre = (modelo?.nombre || modelo?.name || "").trim();
          if (!modeloNombre) continue;
          addOption(`${marcaNombre} | ${modeloNombre}`);

          const variantes = await getVariantesPorModelo(modelo.id);
          variantes.forEach((variante) => {
            const varNombre = (variante?.name || variante?.nombre || "").trim();
            if (!varNombre) return;
            addOption(`${marcaNombre} | ${modeloNombre} | ${varNombre}`);
          });
        }
      }

      const sorted = Array.from(allOptions.values()).sort((a, b) =>
        a.localeCompare(b, "es", { sensitivity: "base" })
      );
      setEquipOptionsAll(sorted);
    } catch (e) {
      setEquipOptionsErr(e?.message || "No se pudieron cargar equipos");
    } finally {
      setEquipOptionsLoading(false);
    }
  }

  function applyItemUpdate(updated) {
    if (!updated?.id) return;
    setItems((prev) =>
      prev.map((row) => {
        if (row.id !== updated.id) return row;
        const next = { ...row, ...updated };
        const stockOnHand = Number(next.stock_bejerman ?? 0);
        const stockMin = Number(next.stock_min ?? 0);
        next.stock_alerta = next.disponible != null && Number(next.disponible) <= stockMin;
        next.stock_negativo = stockOnHand < 0;
        const multGeneral = Number(config?.multiplicador_general ?? 0);
        if (next.multiplicador != null && String(next.multiplicador) !== "") {
          next.multiplicador_aplicado = next.multiplicador;
        } else if (multGeneral) {
          next.multiplicador_aplicado = multGeneral;
        }
        return next;
      })
    );
  }

  function updateDetalleState(id, patch) {
    setDetalles((prev) => ({
      ...prev,
      [id]: {
        ...(prev[id] || {}),
        ...patch,
      },
    }));
  }

  function buildDetalleDraft(data) {
    const out = {};
    DETAIL_FIELDS.forEach((field) => {
      out[field] = data?.[field] ?? "";
    });
    out.costo_valor = data?.costo_valor != null ? String(data.costo_valor) : "";
    out.costo_moneda = data?.costo_moneda || "USD";
    out.multiplicador = data?.multiplicador != null ? String(data.multiplicador) : "";
    return out;
  }

  function buildProveedoresDraft(data) {
    return (data?.proveedores || []).map((p) => ({
      proveedor_id: p?.proveedor_id ?? "",
      proveedor_nombre: p?.proveedor_nombre ?? "",
      sku_proveedor: p?.sku_proveedor ?? "",
      lead_time_dias: p?.lead_time_dias ?? "",
      prioridad: p?.prioridad ?? "",
      ultima_compra: p?.ultima_compra ?? "",
    }));
  }

  async function loadDetalle(id) {
    updateDetalleState(id, { loading: true, error: "" });
    try {
      const data = await getRepuestoDetalle(id);
      updateDetalleState(id, {
        loading: false,
        data,
        draft: buildDetalleDraft(data),
        proveedoresDraft: buildProveedoresDraft(data),
        tab: "detalle",
        equipoInput: "",
        equipoErr: "",
      });
    } catch (e) {
      updateDetalleState(id, {
        loading: false,
        error: e?.message || "No se pudo cargar el detalle",
      });
    }
  }

  function toggleDetalle(id) {
    setEquipOpenId(null);
    setOpenId((prev) => (prev === id ? null : id));
    if (!detalles[id]?.data && !detalles[id]?.loading) {
      loadDetalle(id);
    }
  }

  async function saveDetalle(id) {
    if (!canEditDetalle && !canEditCost && !canManage) return;
    const st = detalles[id];
    if (!st?.data || !st?.draft) return;
    const payload = {};
    DETAIL_FIELDS.forEach((field) => {
      const prevVal = st.data?.[field] ?? "";
      const nextRaw = st.draft?.[field] ?? "";
      const nextVal = field === "nombre" ? String(nextRaw).trim() : nextRaw;
      if (String(prevVal ?? "") !== String(nextVal ?? "")) {
        payload[field] = nextVal === "" ? null : nextVal;
      }
    });
    if (canEditCost) {
      const prevCost = st.data?.costo_valor ?? "";
      const nextCost = st.draft?.costo_valor ?? "";
      const prevCurrency = st.data?.costo_moneda || "USD";
      const nextCurrency = st.draft?.costo_moneda || "USD";
      if (
        String(prevCost ?? "") !== String(nextCost ?? "") ||
        String(prevCurrency) !== String(nextCurrency)
      ) {
        payload.costo_valor = nextCost === "" ? null : nextCost;
        payload.costo_moneda = nextCurrency;
      }
    }
    if (canManage) {
      const prevMult = st.data?.multiplicador ?? "";
      const nextMult = st.draft?.multiplicador ?? "";
      if (String(prevMult ?? "") !== String(nextMult ?? "")) {
        payload.multiplicador = nextMult === "" ? null : nextMult;
      }
    }
    if (!Object.keys(payload).length) return;
    updateDetalleState(id, { savingDetalle: true });
    try {
      const updated = await patchRepuesto(id, payload);
      applyItemUpdate(updated);
      updateDetalleState(id, {
        savingDetalle: false,
        data: updated,
        draft: buildDetalleDraft(updated),
        proveedoresDraft: buildProveedoresDraft(updated),
      });
      setMsg("Repuesto actualizado");
    } catch (e) {
      updateDetalleState(id, { savingDetalle: false });
      setErr(e?.message || "No se pudo actualizar");
    }
  }

  async function saveProveedores(id) {
    if (!canManage) return;
    const st = detalles[id];
    const proveedoresDraft = st?.proveedoresDraft || [];
    const parseNum = (v) => (v === "" || v == null ? null : Number(v));
    const payload = {
      proveedores: proveedoresDraft
        .map((p) => ({
          proveedor_id: p.proveedor_id ? Number(p.proveedor_id) : undefined,
          proveedor_nombre: (p.proveedor_nombre || "").trim() || undefined,
          sku_proveedor: (p.sku_proveedor || "").trim() || undefined,
          lead_time_dias: parseNum(p.lead_time_dias),
          prioridad: parseNum(p.prioridad),
          ultima_compra: p.ultima_compra || undefined,
        }))
        .filter((p) => p.proveedor_id || p.proveedor_nombre),
    };
    updateDetalleState(id, { savingProveedores: true });
    try {
      const updated = await patchRepuesto(id, payload);
      applyItemUpdate(updated);
      updateDetalleState(id, {
        savingProveedores: false,
        data: updated,
        draft: buildDetalleDraft(updated),
        proveedoresDraft: buildProveedoresDraft(updated),
      });
      setMsg("Proveedores actualizados");
    } catch (e) {
      updateDetalleState(id, { savingProveedores: false });
      setErr(e?.message || "No se pudieron actualizar proveedores");
    }
  }

  async function enablePermiso() {
    if (!canManage24hPermissions) return;
    if (!permForm.tecnico_id) {
      setPermisosErr("Seleccione un técnico");
      return;
    }
    try {
      setPermSaving(true);
      setPermisosErr("");
      await postRepuestosStockPermiso({ tecnico_id: permForm.tecnico_id });
      setPermForm({ tecnico_id: "" });
      await loadPermisos();
      setMsg("Permiso habilitado por 24h");
    } catch (e) {
      setPermisosErr(e?.message || "No se pudo habilitar permiso");
    } finally {
      setPermSaving(false);
    }
  }

  async function revokePermiso(id) {
    if (!canManage24hPermissions) return;
    try {
      setPermSaving(true);
      await patchRepuestosStockPermiso(id, { revoked: true });
      await loadPermisos();
      setMsg("Permiso revocado");
    } catch (e) {
      setPermisosErr(e?.message || "No se pudo revocar permiso");
    } finally {
      setPermSaving(false);
    }
  }

  useEffect(() => {
    loadConfig();
  }, []);

  useEffect(() => {
    loadRepuestos();
  }, [orderBy, orderDir, estadoFicha]);

  useEffect(() => {
    loadPermisos();
    if (canManage24hPermissions) {
      loadTecnicos();
    }
    if (canEditStock) {
      loadProveedores();
    }
  }, [canManage24hPermissions, canEditStock, user?.id]);

  useEffect(() => {
    loadSubrubros();
  }, []);

  useEffect(() => {
    if (!menuOpen) return;
    const onClick = (event) => {
      if (!menuRef.current) return;
      if (!menuRef.current.contains(event.target)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [menuOpen]);

  useEffect(() => {
    if (!equipOpenId) return;
    loadEquipOptionsAll();
  }, [equipOpenId]);

  function resetSubrubroForm() {
    setSubrubroForm({ ...EMPTY_SUBRUBRO_FORM });
    setSubrubroEditCodigo("");
  }

  function normalizeSubrubroCodeInput(value) {
    return String(value ?? "").replace(/\D/g, "").slice(0, 4);
  }

  function downloadCSV(filename, rows) {
    const csv = rows
      .map((r) =>
        r
          .map((v) => {
            const s = String(v ?? "");
            if (s.includes('"') || s.includes(",") || s.includes("\n")) {
              return `"${s.replace(/"/g, '""')}"`;
            }
            return s;
          })
          .join(",")
      )
      .join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function downloadXLSX(filename, rows, sheetName) {
    await downloadXlsx(filename, rows, { sheetName });
  }

  function exportCambiosCSV() {
    const rows = [
      ["fecha", "accion", "codigo", "nombre_prev", "nombre_new", "usuario"],
      ...(cambios || []).map((c) => [
        formatTs(c.created_at),
        c.accion,
        c.codigo,
        c.nombre_prev,
        c.nombre_new,
        c.created_by_nombre || "",
      ]),
    ];
    downloadCSV("repuestos_cambios.csv", rows);
  }

  async function exportRepuestosXLSX() {
    const numOrBlank = (value) => {
      if (value == null || value === "") return "";
      const num = Number(value);
      return Number.isNaN(num) ? value : num;
    };
    const rows = [
      [
        "codigo",
        "codigo_local",
        "nombre",
        "tipo",
        "multiplicador",
        "deposito",
        "stock",
        "reservado",
        "consumo_pendiente",
        "disponible",
        "stock_min",
        ...(canSeeCosts ? ["costo_valor", "costo_moneda"] : []),
      ],
      ...(filtered || []).map((it) => [
        codigoOficialRepuesto(it),
        it.codigo || "",
        it.nombre || "",
        esRepuestoUsado(it) ? "Usado" : "Nuevo",
        numOrBlank(it.multiplicador_aplicado ?? it.multiplicador ?? ""),
        depositoFiltro ? etiquetaDeposito(depositoFiltro) : esRepuestoUsado(it) ? "Taller" : "VAL + SAR",
        numOrBlank(esRepuestoUsado(it) ? stockRepuesto(it, depositoFiltro).stock_local : stockRepuesto(it, depositoFiltro).stock_bejerman),
        numOrBlank(stockRepuesto(it, depositoFiltro).reservado_nexora),
        numOrBlank(stockRepuesto(it, depositoFiltro).consumo_pendiente),
        numOrBlank(stockRepuesto(it, depositoFiltro).disponible),
        numOrBlank(it.stock_min ?? ""),
        ...(canSeeCosts ? [numOrBlank(it.costo_valor ?? ""), it.costo_moneda || ""] : []),
      ]),
    ];
    try { await downloadXLSX("repuestos_filtrados.xlsx", rows, "Repuestos"); }
    catch (e) { setErr(e.message || "No se pudo exportar el inventario."); }
  }

  function addEquipoLine(repuestoId, value) {
    const nextValue = (value || "").trim();
    if (!nextValue) return;
    setDetalles((prev) => {
      const st = prev[repuestoId] || {};
      const draft = { ...(st.draft || {}) };
      const lines = parseEquipoLines(draft.estado);
      const normalizedNext = normalizeEquipoToken(nextValue);
      if (!lines.some((line) => normalizeEquipoToken(line) === normalizedNext)) {
        lines.push(nextValue);
      }
      draft.estado = lines.join("\n");
      return {
        ...prev,
        [repuestoId]: { ...st, draft, equipoInput: "", equipoErr: "" },
      };
    });
  }

  function removeEquipoLine(repuestoId, value) {
    const normalized = normalizeEquipoToken(value);
    setDetalles((prev) => {
      const st = prev[repuestoId] || {};
      const draft = { ...(st.draft || {}) };
      const lines = parseEquipoLines(draft.estado).filter(
        (line) => normalizeEquipoToken(line) !== normalized
      );
      draft.estado = lines.join("\n");
      return { ...prev, [repuestoId]: { ...st, draft } };
    });
  }

  function updateDraft(id, key, value) {
    setDrafts((prev) => ({
      ...prev,
      [id]: {
        ...(prev[id] || {}),
        [key]: value,
      },
    }));
  }



  function updateDetalleDraft(id, key, value) {
    setDetalles((prev) => {
      const st = prev[id] || {};
      const draft = { ...(st.draft || {}) };
      draft[key] = value;
      return { ...prev, [id]: { ...st, draft } };
    });
  }

  function updateProveedorDraft(id, index, key, value) {
    setDetalles((prev) => {
      const st = prev[id] || {};
      const list = [...(st.proveedoresDraft || [])];
      const cur = list[index] || {};
      if (key === "proveedor_nombre") {
        list[index] = { ...cur, proveedor_id: "", proveedor_nombre: value };
      } else {
        list[index] = { ...cur, [key]: value };
      }
      return { ...prev, [id]: { ...st, proveedoresDraft: list } };
    });
  }

  function addProveedorDraft(id) {
    setDetalles((prev) => {
      const st = prev[id] || {};
      const list = [...(st.proveedoresDraft || [])];
      list.push({
        proveedor_id: "",
        proveedor_nombre: "",
        sku_proveedor: "",
        lead_time_dias: "",
        prioridad: "",
        ultima_compra: "",
      });
      return { ...prev, [id]: { ...st, proveedoresDraft: list } };
    });
  }

  function removeProveedorDraft(id, index) {
    setDetalles((prev) => {
      const st = prev[id] || {};
      const list = [...(st.proveedoresDraft || [])];
      list.splice(index, 1);
      return { ...prev, [id]: { ...st, proveedoresDraft: list } };
    });
  }

  function hasChanges(it) {
    const d = drafts[it.id];
    if (!d) return false;
    const cmp = (a, b) => String(a ?? "") !== String(b ?? "");
    if (canManage && "stock_min" in d && cmp(d.stock_min, it.stock_min)) return true;
    if (canManage && "multiplicador" in d && cmp(d.multiplicador, it.multiplicador)) return true;
    return false;
  }

  async function saveConfig() {
    if (!canManage) return;
    try {
      setCfgLoading(true);
      setErr("");
      setMsg("");
      await patchRepuestosConfig({
        dolar_ars: cfgForm.dolar_ars,
        multiplicador_general: cfgForm.multiplicador_general,
      });
      await loadConfig();
      await loadRepuestos();
      setMsg("Ajustes actualizados");
    } catch (e) {
      setErr(e?.message || "No se pudieron actualizar los ajustes");
    } finally {
      setCfgLoading(false);
    }
  }

  async function saveRow(it) {
    if (!canEditStock && !canManage) return;
    const d = drafts[it.id] || {};
    const payload = {};
    if (canManage && "stock_min" in d) payload.stock_min = d.stock_min;
    if (canManage && "multiplicador" in d) {
      payload.multiplicador = d.multiplicador === "" ? null : d.multiplicador;
    }
    if (!Object.keys(payload).length) return;

    try {
      setErr("");
      setMsg("");
      const updated = await patchRepuesto(it.id, payload);
      applyItemUpdate(updated);
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[it.id];
        return next;
      });
      if (detalles[it.id]?.data) {
        updateDetalleState(it.id, {
          data: updated,
          draft: buildDetalleDraft(updated),
          proveedoresDraft: buildProveedoresDraft(updated),
        });
      }
      setMsg("Repuesto actualizado");
    } catch (e) {
      setErr(e?.message || "No se pudo actualizar");
    }
  }

  async function handleRepuestoCreated(created) {
    setErr("");
    setMenuOpen(false);
    await loadRepuestos();
    if (created?.id) {
      setOpenId(created.id);
      updateDetalleState(created.id, {
        data: created,
        draft: buildDetalleDraft(created),
        proveedoresDraft: buildProveedoresDraft(created),
        tab: "detalle",
        equipoInput: "",
        equipoErr: "",
      });
    }
    setMsg("Repuesto creado");
  }

  function startEditSubrubro(subrubro) {
    if (subrubro.fuente === "bejerman") return;
    setSubrubroEditCodigo(subrubro.codigo || "");
    setSubrubroForm({
      codigo: subrubro.codigo || "",
      nombre: subrubro.nombre || "",
    });
    setSubrubrosErr("");
  }

  async function saveSubrubro() {
    if (!canManageSubrubros) return;
    const code = normalizeSubrubroCodeInput(subrubroForm.codigo);
    const nombre = (subrubroForm.nombre || "").trim();
    if (!nombre) {
      setSubrubrosErr("Nombre de subrubro requerido");
      return;
    }
    if (!subrubroEditCodigo && code.length !== 4) {
      setSubrubrosErr("El codigo del subrubro debe tener 4 digitos");
      return;
    }
    try {
      setSubrubroSaving(true);
      setSubrubrosErr("");
      if (subrubroEditCodigo) {
        await patchRepuestosSubrubro(subrubroEditCodigo, { nombre });
        setMsg("Subrubro actualizado");
      } else {
        await postRepuestosSubrubro({ codigo: code, nombre });
        setMsg("Subrubro creado");
      }
      await loadSubrubros();
      resetSubrubroForm();
    } catch (e) {
      setSubrubrosErr(e?.message || "No se pudo guardar subrubro");
    } finally {
      setSubrubroSaving(false);
    }
  }

  async function handleDeleteSubrubro(codigo) {
    if (!canManageSubrubros) return;
    const row = (subrubros || []).find((s) => s.codigo === codigo);
    if (row?.fuente === "bejerman") return;
    const ok = window.confirm(
      `¿Eliminar subrubro ${codigo}${row?.nombre ? ` - ${row.nombre}` : ""}?`
    );
    if (!ok) return;
    try {
      setSubrubroDeletingCodigo(codigo);
      setSubrubrosErr("");
      await deleteRepuestosSubrubro(codigo);
      await loadSubrubros();
      if (subrubroEditCodigo === codigo) {
        resetSubrubroForm();
      }
      setMsg("Subrubro eliminado");
    } catch (e) {
      setSubrubrosErr(e?.message || "No se pudo eliminar subrubro");
    } finally {
      setSubrubroDeletingCodigo("");
    }
  }

  function loadMovimientos() {
    setErr("");
    setMovimientosOpen(true);
  }

  async function loadCambios() {
    if (!canViewCambios) return;
    try {
      setCambiosErr("");
      setCambiosLoading(true);
      setCambiosOpen(true);
      const rows = await getRepuestosCambios({ limit: 500 });
      setCambios(rows || []);
    } catch (e) {
      setCambiosErr(e?.message || "No se pudieron cargar cambios");
      setCambios([]);
    } finally {
      setCambiosLoading(false);
    }
  }

  async function handleReactivarRepuesto(id) {
    if (!canManage) return;
    try {
      setErr(""); setMsg("");
      await patchRepuesto(id, { activo: true });
      await loadRepuestos();
      setMsg("Repuesto habilitado en NEXORA");
    } catch (e) { setErr(e?.message || "No se pudo habilitar el repuesto"); }
  }

  async function handleDeleteRepuesto(id) {
    if (!canDelete) return;
    const ficha = items.find((item) => item.id === id);
    if (ficha?.bejerman_vinculado) return;
    const ok = window.confirm(
      esRepuestoUsado(ficha)
        ? "¿Desactivar esta ficha de usado? Se ocultará del catálogo y se conservarán sus movimientos. El taller tiene que estar en 0."
        : "¿Desactivar esta ficha provisional? Se ocultará del catálogo y se conservarán sus referencias históricas."
    );
    if (!ok) return;
    try {
      setErr("");
      setMsg("");
      await deleteRepuesto(id);
      setOpenId(null);
      await loadRepuestos();
      setMsg("Ficha provisional desactivada");
    } catch (e) {
      setErr(e?.message || "No se pudo eliminar repuesto");
    }
  }

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">Repuestos</h1>
        <div className="ml-auto flex flex-wrap gap-2">
          {canManage && <button type="button" className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-blue-700" onClick={() => { setCompraInitialItem(null); setCompraOpen(true); }}>Registrar compra</button>}
          {canManage && <button type="button" className="rounded-lg border bg-white px-3 py-2 text-sm" onClick={() => setAddOpen(true)}>Agregar repuesto</button>}
        </div>
        <div className="relative" ref={menuRef}>
          <button
            ref={menuButtonRef}
            className="px-3 py-2 border rounded text-sm"
            type="button"
            onClick={() => setMenuOpen((prev) => !prev)}
          >
            Menú
          </button>
          {menuOpen && (
            <div className="absolute right-0 mt-2 w-56 bg-white border rounded shadow z-10">
              <button
                className="w-full text-left px-3 py-2 text-sm hover:bg-gray-50"
                type="button"
                onClick={() => {
                  setMenuOpen(false);
                  loadMovimientos();
                }}
              >
                Movimientos
              </button>
              {canManage && (
                <button
                  className="w-full text-left px-3 py-2 text-sm hover:bg-gray-50"
                  type="button"
                  onClick={() => {
                    setCompraInitialItem(null);
                    setCompraOpen(true);
                    setAddOpen(false);
                    setSubrubrosOpen(false);
                    setMenuOpen(false);
                  }}
                >
                  Registrar compra
                </button>
              )}
              {canManage && (
                <button
                  className="w-full text-left px-3 py-2 text-sm hover:bg-gray-50"
                  type="button"
                  onClick={() => {
                    setAddOpen(true);
                    setCompraOpen(false);
                    setSubrubrosOpen(false);
                    setMenuOpen(false);
                  }}
                >
                  Agregar repuesto
                </button>
              )}
              {canManageSubrubros && (
                <button
                  className="w-full text-left px-3 py-2 text-sm hover:bg-gray-50"
                  type="button"
                  onClick={() => {
                    setSubrubrosOpen(true);
                    resetSubrubroForm();
                    setAddOpen(false);
                    setCompraOpen(false);
                    setSubrubrosErr("");
                    setMenuOpen(false);
                    loadSubrubros();
                  }}
                >
                  Administrar subrubros
                </button>
              )}
              {canViewCambios && (
                <button
                  className="w-full text-left px-3 py-2 text-sm hover:bg-gray-50"
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    loadCambios();
                  }}
                >
                  Cambios
                </button>
              )}
            </div>
          )}
        </div>
      </div>
      <p className="text-sm text-gray-600 mb-4">
        Inventario de repuestos, compras y disponibilidad por depósito. Los códigos de artículo vinculan NEXORA con Bejerman.
      </p>

      {err && <div className="bg-red-100 text-red-700 p-2 rounded mb-2">{err}</div>}
      {msg && <div className="bg-green-100 text-green-700 p-2 rounded mb-2">{msg}</div>}

      <RepuestosSincronizacion canManage={canManage} onUpdated={loadRepuestos} onEstado={(value) => setAltaBejermanHabilitada(!!value?.alta_enabled)} />
      <RepuestosOperaciones canManage={canManage} items={items} onUpdated={loadRepuestos} refreshKey={operacionesKey} />
      <details className="mb-4 rounded-xl border border-slate-200 bg-white px-4 pt-3">
        <summary className="mb-3 cursor-pointer text-sm font-medium text-slate-600">Configuración comercial y permisos de edición</summary>
      <div className="border rounded p-3 mb-4">
        <div className="flex flex-col md:flex-row md:items-end gap-3">
          <div className="flex-1">
            <label className="text-sm block mb-1">Dólar (ARS)</label>
            <Input
              type="number"
              step="1"
              value={cfgForm.dolar_ars}
              onChange={(e) =>
                setCfgForm((s) => ({ ...s, dolar_ars: e.target.value }))
              }
              disabled={!canManage}
            />
          </div>
          <div className="flex-1">
            <label className="text-sm block mb-1">Multiplicador general</label>
            <Input
              type="number"
              step="0.01"
              value={cfgForm.multiplicador_general}
              onChange={(e) =>
                setCfgForm((s) => ({
                  ...s,
                  multiplicador_general: e.target.value,
                }))
              }
              disabled={!canManage}
            />
          </div>
          {canManage && (
            <button
              className="px-4 py-2 rounded bg-blue-600 text-white disabled:opacity-60"
              onClick={saveConfig}
              disabled={cfgLoading}
            >
              {cfgLoading ? "Guardando..." : "Guardar"}
            </button>
          )}
        </div>
        <div className="text-xs text-gray-500 mt-2">
          Última actualización: {formatTs(config?.updated_at)}
          {config?.updated_by_nombre ? ` por ${config.updated_by_nombre}` : ""}
        </div>
        {history?.length ? (
          <div className="mt-2 text-xs text-gray-500">
            Cambios recientes: {history.slice(0, 3).map((h) => (
              <span key={h.id} className="mr-3">
                {formatTs(h.changed_at)} - {h.changed_by_nombre || "-"}
              </span>
            ))}
          </div>
        ) : null}
      </div>

      <div className="border rounded p-3 mb-4">
        <div className="flex items-start justify-between gap-3 mb-2">
          <div className="font-medium">Permisos de edición por 24 h</div>
          {isTech && activePerm && (
            <Chip tone="green">Edición habilitada hasta {formatTs(activePerm.expires_at)}</Chip>
          )}
        </div>
        <p className="text-xs text-gray-500 mb-2">
          El técnico habilitado edita Repuestos igual que un jefe: compras, vínculo con Bejerman,
          mínimos, multiplicadores, proveedores, subrubros y configuración comercial. Los costos
          dependen de su permiso propio.
        </p>
        {canManage24hPermissions && (
          <p className="text-xs text-gray-600 mb-3">
            Para asignar un responsable sin vencimiento, abrí Usuarios, elegí al técnico y entrá en
            «Editar permisos». En Repuestos, permití «Gestionar repuestos y stock sin vencimiento
            (técnicos)» y guardá los cambios. El permiso de costos se asigna por separado.
          </p>
        )}
        {canManage24hPermissions && Array.isArray(responsables) && (
          <p className="text-xs text-gray-700 mb-3">
            {responsables.length
              ? `Responsables sin vencimiento: ${responsables.map((row) => row.nombre || row.email).join(", ")}.`
              : "Todavía no hay técnicos con el permiso sin vencimiento."}
          </p>
        )}
        {permisosErr && (
          <div className="bg-red-100 text-red-700 p-2 rounded mb-2">
            {permisosErr}
          </div>
        )}
        {canManage24hPermissions ? (
          <div className="space-y-3">
            <div className="flex flex-col md:flex-row md:items-end gap-3">
              <div className="flex-1">
                <label className="text-sm block mb-1">Técnico</label>
                <select
                  className="border rounded p-2 w-full"
                  value={permForm.tecnico_id}
                  onChange={(e) =>
                    setPermForm((s) => ({ ...s, tecnico_id: e.target.value }))
                  }
                >
                  <option value="">Seleccionar técnico</option>
                  {tecnicos.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.nombre || t.email || t.id}
                    </option>
                  ))}
                </select>
              </div>
              <button
                className="px-4 py-2 rounded bg-blue-600 text-white disabled:opacity-60"
                onClick={enablePermiso}
                disabled={permSaving || !permForm.tecnico_id}
                type="button"
              >
                {permSaving ? "Guardando..." : "Habilitar 24h"}
              </button>
            </div>
            <div className="text-xs text-gray-500">
              {permisosLoading
                ? "Cargando permisos..."
                : `${permisos.length} permiso(s) activos`}
            </div>
            <div className="overflow-auto">
              <table className="min-w-full text-xs">
                <thead>
                  <tr className="text-left">
                    <th className="p-2">Técnico</th>
                    <th className="p-2">Habilitado por</th>
                    <th className="p-2">Desde</th>
                    <th className="p-2">Vence</th>
                    <th className="p-2"></th>
                  </tr>
                </thead>
                <tbody>
                  {permisos.map((p) => (
                    <tr key={p.id} className="border-t">
                      <td className="p-2">{p.tecnico_nombre || "-"}</td>
                      <td className="p-2">{p.enabled_by_nombre || "-"}</td>
                      <td className="p-2">{formatTs(p.created_at)}</td>
                      <td className="p-2">{formatTs(p.expires_at)}</td>
                      <td className="p-2 text-right">
                        <button
                          className="px-2 py-1 border rounded text-xs disabled:opacity-60"
                          type="button"
                          onClick={() => revokePermiso(p.id)}
                          disabled={permSaving}
                        >
                          Revocar
                        </button>
                      </td>
                    </tr>
                  ))}
                  {!permisosLoading && !permisos.length && (
                    <tr>
                      <td className="p-2 text-gray-500" colSpan={5}>
                        Sin permisos activos
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <div className="text-sm text-gray-700">
            {permanentTech && canManage ? (
              <div className="flex items-center gap-2">
                <Chip tone="green">Edición habilitada sin vencimiento</Chip>
              </div>
            ) : activePerm && canManage ? (
              <div className="flex items-center gap-2">
                <Chip tone="green">Edición habilitada</Chip>
                <span>Vence {formatTs(activePerm.expires_at)}</span>
              </div>
            ) : (
              <div className="flex items-center gap-2">
                <Chip>Edición no habilitada</Chip>
                <span>Pedile a un jefe que te habilite la edición.</span>
              </div>
            )}
          </div>
        )}
      </div>

      </details>

      <div className="border rounded p-3">
        <label className="mb-3 block text-sm font-medium text-slate-700">Estado de ficha
          <select className="ml-2 rounded-lg border px-3 py-2" value={estadoFicha} onChange={(event) => setEstadoFicha(event.target.value)}>
            <option value="activo">Habilitados</option><option value="inactivo">Inhabilitados</option>
          </select>
        </label>
        <RepuestosFiltros q={q} setQ={setQ} tipo={tipoFiltro} setTipo={setTipoFiltro} equipo={equipo} setEquipo={setEquipo} subrubro={subrubroFiltro} setSubrubro={setSubrubroFiltro} deposito={depositoFiltro} setDeposito={setDepositoFiltro} disponibilidad={disponibilidadFiltro} setDisponibilidad={setDisponibilidadFiltro} subrubros={subrubros} equipos={equiposFiltro} count={filtered.length} total={items.length} loading={loading} onReload={loadRepuestos} onExport={exportRepuestosXLSX} />
        <p className="mb-4 text-xs text-slate-500">Nuevos: el stock legal es el de Bejerman (VAL y SAR); el disponible descuenta las reservas de NEXORA y las salidas pendientes, y suma los ajustes por conteo que todavía no se registraron. Un conteo con diferencia genera una entrada o salida en Bejerman por conteo físico. Usados: el stock está sólo en NEXORA, en el taller, y el conteo lo actualiza.</p>

        {canManageSubrubros && subrubrosOpen && (
          <div className="border rounded p-3 bg-gray-50 mb-3">
            <div className="flex items-center justify-between mb-3">
              <div className="font-medium text-sm">Administrar subrubros</div>
              <button
                className="text-xs text-gray-500 underline"
                type="button"
                onClick={() => {
                  setSubrubrosOpen(false);
                  resetSubrubroForm();
                }}
              >
                Cerrar
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mb-3">
              <div>
                <label className="text-xs text-gray-500">Código *</label>
                <Input
                  placeholder="4 digitos"
                  value={subrubroForm.codigo}
                  onChange={(e) =>
                    setSubrubroForm((prev) => ({
                      ...prev,
                      codigo: normalizeSubrubroCodeInput(e.target.value),
                    }))
                  }
                  disabled={!!subrubroEditCodigo}
                />
              </div>
              <div className="md:col-span-2">
                <label className="text-xs text-gray-500">Nombre *</label>
                <Input
                  value={subrubroForm.nombre}
                  onChange={(e) =>
                    setSubrubroForm((prev) => ({ ...prev, nombre: e.target.value }))
                  }
                />
              </div>
            </div>

            {subrubrosErr && (
              <div className="bg-red-100 text-red-700 p-2 rounded mb-2">{subrubrosErr}</div>
            )}

            <div className="flex justify-end gap-2 mb-3">
              {subrubroEditCodigo && (
                <button
                  className="px-3 py-2 border rounded text-sm"
                  type="button"
                  onClick={resetSubrubroForm}
                  disabled={subrubroSaving}
                >
                  Cancelar edición
                </button>
              )}
              <button
                className="px-3 py-2 rounded bg-blue-600 text-white text-sm disabled:opacity-60"
                type="button"
                onClick={saveSubrubro}
                disabled={subrubroSaving}
              >
                {subrubroSaving
                  ? "Guardando..."
                  : subrubroEditCodigo
                  ? "Guardar cambios"
                  : "Agregar subrubro"}
              </button>
            </div>

            <div className="overflow-auto">
              <table className="min-w-full text-xs">
                <thead>
                  <tr className="text-left">
                    <th className="p-2">Código</th>
                    <th className="p-2">Nombre</th>
                    <th className="p-2 text-right">Acciones</th>
                  </tr>
                </thead>
                <tbody>
                  {subrubros.map((s) => (
                    <tr key={s.codigo} className="border-t bg-white">
                      <td className="p-2">{s.codigo}</td>
                      <td className="p-2">{s.nombre}{s.fuente === "bejerman" && <span className="ml-2 rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700">Bejerman</span>}</td>
                      <td className="p-2">
                        {s.fuente === "bejerman" ? <div className="text-right text-xs text-slate-500">Se actualiza desde Bejerman</div> : <div className="flex items-center justify-end gap-3">
                          <button
                            className="text-blue-700 underline disabled:opacity-60"
                            type="button"
                            onClick={() => startEditSubrubro(s)}
                            disabled={subrubroSaving || subrubroDeletingCodigo === s.codigo}
                          >
                            Editar
                          </button>
                          <button
                            className="text-red-600 underline disabled:opacity-60"
                            type="button"
                            onClick={() => handleDeleteSubrubro(s.codigo)}
                            disabled={subrubroSaving || subrubroDeletingCodigo === s.codigo}
                          >
                            {subrubroDeletingCodigo === s.codigo ? "Eliminando..." : "Borrar"}
                          </button>
                        </div>}
                      </td>
                    </tr>
                  ))}
                  {!subrubrosLoading && !subrubros.length && (
                    <tr>
                      <td className="p-2 text-gray-500" colSpan={3}>
                        Sin subrubros
                      </td>
                    </tr>
                  )}
                  {subrubrosLoading && (
                    <tr>
                      <td className="p-2 text-gray-500" colSpan={3}>
                        Cargando subrubros...
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {canManage && addOpen && (
          <RepuestoCreateModal
            canManage={canManage}
            canEditCost={canEditCost}
            onCreated={handleRepuestoCreated}
            onClose={() => {
              setAddOpen(false);
              requestAnimationFrame(() => menuButtonRef.current?.focus());
            }}
          />
        )}

        <div>
          <MobileSortControl
            sort={sort}
            onSortChange={setSort}
            options={REPUESTOS_SORT_OPTIONS}
            className="mb-3"
          />
          <MobileDataList>
            {filtered.map((it) => it.activo === false ? <MobileDataCard key={it.id} className="space-y-3"><div className="font-semibold">{it.nombre}</div><div className="font-mono text-xs">{codigoOficialRepuesto(it)}</div><RepuestoEstado item={it} />{it.bejerman_codigo ? <p className="text-xs text-amber-800">Ficha vinculada: revisá su estado en Bejerman.</p> : canManage && <button type="button" className="rounded-lg border px-3 py-2 text-sm text-blue-700" onClick={() => handleReactivarRepuesto(it.id)}>Habilitar en NEXORA</button>}</MobileDataCard> : <MobileDataCard key={it.id} className="space-y-3">
              <div><div className="font-mono text-xs text-slate-500">{codigoOficialRepuesto(it)}{it.bejerman_codigo && it.bejerman_codigo !== it.codigo && <div className="mt-1 text-[11px] text-slate-400">Ficha: {it.codigo}</div>}</div><div className="font-semibold text-slate-900">{it.nombre}</div><div className="mt-1 text-xs text-slate-500">{it.subrubro_nombre || "Sin subrubro"}</div><div className="mt-2"><RepuestoEstado item={it} /></div></div>
              <RepuestoStockResumen item={it} deposito={depositoFiltro} />
              {parseEquipoLines(it.estado).length > 0 && <p className="text-xs text-slate-500">Compatible: {parseEquipoLines(it.estado).join(" · ")}</p>}
              <div className="flex flex-wrap gap-2">
                {canManage && !esRepuestoUsado(it) && it.bejerman_vinculado && <button type="button" className="rounded-lg border border-blue-200 px-3 py-2 text-sm text-blue-700" onClick={() => { setCompraInitialItem(it); setCompraOpen(true); }}>Registrar compra</button>}
                {canEditStock && (esRepuestoUsado(it) || it.bejerman_vinculado) && <button type="button" className="rounded-lg border px-3 py-2 text-sm" onClick={() => setGestion({ item: it, mode: "conteo" })}>Registrar conteo</button>}
                {canManage && !esRepuestoUsado(it) && !it.bejerman_vinculado && <button type="button" className="rounded-lg border border-amber-200 px-3 py-2 text-sm text-amber-800" onClick={() => setGestion({ item: it, mode: "vinculo" })}>{altaBejermanHabilitada ? "Vincular o crear en Bejerman" : "Vincular código"}</button>}
              </div>
              <details className="border-t pt-2 text-sm"><summary className="cursor-pointer text-blue-700">Datos del repuesto</summary><dl className="mt-2 grid grid-cols-2 gap-2"><MobileDataField label="Número de parte" value={it.nro_parte || "—"} /><MobileDataField label="Mínimo" value={cantidadRepuesto(it.stock_min)} /><MobileDataField label={esRepuestoUsado(it) ? "Actualizado" : "Sincronizado"} value={formatTs(it.sincronizado_at)} />{it.lote_mas_antiguo && <MobileDataField label="Lote más antiguo" value={`${it.lote_mas_antiguo.partida} · ${fechaLote(it.lote_mas_antiguo.fecha_vto_ingreso) || "sin fecha"}`} />}</dl>{(it.stock_depositos || []).map((row) => <div key={row.deposito} className="mt-3 rounded-lg bg-slate-50 p-2"><div className="mb-1 text-xs font-semibold">{etiquetaDeposito(row.deposito)}</div><RepuestoStockResumen item={it} deposito={row.deposito} compact /></div>)}</details>
            </MobileDataCard>)}
            {!filtered.length && <MobileDataCard className="text-slate-500">No hay repuestos para estos filtros.</MobileDataCard>}
          </MobileDataList>
          <DesktopTableWrap className="overflow-auto">
          <table className="min-w-full text-sm">
            <thead>
              <tr className="text-left">
                <SortableTh field="codigo" sort={sort} onSortChange={setSort} className="p-2 w-20 whitespace-nowrap">Código</SortableTh>
                <SortableTh field="nombre" sort={sort} onSortChange={setSort} className="p-2">Nombre</SortableTh>
                <th className="p-3 min-w-[280px]">Stock {depositoFiltro ? etiquetaDeposito(depositoFiltro) : "por depósito"}</th>
                <SortableTh field="stock_min" sort={sort} onSortChange={setSort} className="p-3">Mínimo</SortableTh>
                <th className="p-2 text-right">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((it) => {
                if (it.activo === false) return <tr key={it.id} className="border-t"><td className="p-3 font-mono text-xs">{codigoOficialRepuesto(it)}</td><td className="p-3 font-semibold">{it.nombre}</td><td className="p-3"><RepuestoEstado item={it} /></td><td></td><td className="p-3 text-right">{it.bejerman_codigo ? <span className="text-xs text-amber-800">Revisá su estado en Bejerman</span> : canManage && <button type="button" className="text-blue-700 underline" onClick={() => handleReactivarRepuesto(it.id)}>Habilitar en NEXORA</button>}</td></tr>;
                const draft = drafts[it.id] || {};
                const isOpen = openId === it.id;
                const detail = detalles[it.id] || {};
                const detailTab = detail.tab || "detalle";
                const detailDraft = detail.draft || {};
                const precioPreview = previsualizarPrecio({
                  draft: detailDraft,
                  data: detail.data,
                  config,
                  usarDraftCosto: canEditCost,
                  usarDraftMult: canManage,
                });
                const proveedoresDraft = detail.proveedoresDraft || [];
                const equipoInput = detail.equipoInput || "";
                const equipDropdownOpen = equipOpenId === it.id;
                const equipoLines = parseEquipoLines(detailDraft.estado);
                const equipoSuggestions = equipDropdownOpen
                  ? filterEquipOptions(equipoInput, equipoLines)
                  : [];
                const equipoSuggestionsTop = equipoSuggestions.slice(0, 200);
                const equipoEscrito = equipoInput
                  ? equipOptionsMap.get(normalizeEquipoToken(equipoInput))
                  : null;
                const equipoYaAgregado = equipoEscrito ? motivoEquipoCubierto(equipoEscrito, equipoLines) : "";
                const equipoMatch = equipoYaAgregado ? null : equipoEscrito;
                const equipoSoloAgregados = equipDropdownOpen && !equipoSuggestionsTop.length
                  && hayEquiposYaAgregados(equipOptionsAll, equipoLines, equipoInput);
                const detailFieldsToCheck = canEditDetalle ? DETAIL_FIELDS : [];
                const detailHasChanges =
                  (canEditDetalle &&
                    detailFieldsToCheck.some((field) => {
                      const prevVal = String(detail.data?.[field] ?? "");
                      const nextRaw = String(detailDraft?.[field] ?? "");
                      const nextVal = field === "nombre" ? nextRaw.trim() : nextRaw;
                      return prevVal !== nextVal;
                    })) ||
                  (canEditCost &&
                    (
                      String(detail.data?.costo_valor ?? "") !== String(detailDraft?.costo_valor ?? "") ||
                      String(detail.data?.costo_moneda || "USD") !== String(detailDraft?.costo_moneda || "USD")
                    )) ||
                  (canManage &&
                    String(detail.data?.multiplicador ?? "") !== String(detailDraft?.multiplicador ?? ""));
                const setTab = (tab) => updateDetalleState(it.id, { tab });
                return (
                  <Fragment key={it.id}>
                    <tr className="border-t border-slate-100 hover:bg-slate-50">
                      <td className="p-3 align-top font-mono text-xs text-slate-600 whitespace-nowrap">{codigoOficialRepuesto(it)}{it.bejerman_codigo && it.bejerman_codigo !== it.codigo && <div className="mt-1 text-[11px] text-slate-400">Ficha: {it.codigo}</div>}</td>
                      <td className="p-3 align-top"><button type="button" className="text-left font-semibold text-slate-900 hover:text-blue-700" onClick={() => toggleDetalle(it.id)} aria-expanded={isOpen}>{it.nombre}</button><div className="mt-1 text-xs text-slate-500">{it.subrubro_nombre || "Sin subrubro"}{it.nro_parte ? ` · N.º de parte: ${it.nro_parte}` : ""}</div>{it.lote_mas_antiguo && <div className="mt-1 text-xs text-slate-500">Lote más antiguo: {it.lote_mas_antiguo.partida} · {fechaLote(it.lote_mas_antiguo.fecha_vto_ingreso) || "sin fecha"} ({it.lote_mas_antiguo.deposito})</div>}<div className="mt-2"><RepuestoEstado item={it} /></div></td>
                      <td className="p-3 align-top"><RepuestoStockResumen item={it} deposito={depositoFiltro} /><div className="mt-2 text-[11px] text-slate-400">{it.bejerman_vinculado || esRepuestoUsado(it) ? formatTs(stockRepuesto(it, depositoFiltro).sincronizado_at || it.sincronizado_at) : ""}</div></td>
                      <td className="p-3 align-top">{canManage ? <><input aria-label={`Stock mínimo de ${it.nombre}`} type="number" min="0" step="1" className="w-20 rounded-lg border px-2 py-1 text-right" value={draft.stock_min ?? it.stock_min ?? ""} onChange={(e) => updateDraft(it.id, "stock_min", e.target.value)} />{hasChanges(it) && <button className="mt-1 block text-xs text-blue-700 underline" type="button" onClick={() => saveRow(it)}>Guardar mínimo</button>}</> : cantidadRepuesto(it.stock_min)}</td>
                      <td className="p-3 align-top"><div className="flex flex-col items-end gap-2"><button type="button" className="text-xs text-blue-700 hover:underline" onClick={() => toggleDetalle(it.id)}>{isOpen ? "Cerrar detalle" : "Ver detalle"}</button>{canManage && !esRepuestoUsado(it) && it.bejerman_vinculado && <button className="rounded-lg border border-blue-200 px-3 py-1.5 text-xs font-medium text-blue-700" type="button" onClick={() => { setCompraInitialItem(it); setCompraOpen(true); }}>Registrar compra</button>}{canEditStock && (esRepuestoUsado(it) || it.bejerman_vinculado) && <button className="text-xs text-slate-600 hover:underline" type="button" onClick={() => setGestion({ item: it, mode: "conteo" })}>Registrar conteo</button>}{canManage && !esRepuestoUsado(it) && !it.bejerman_vinculado && <button className="rounded-lg border border-amber-200 px-3 py-1.5 text-xs text-amber-800" type="button" onClick={() => setGestion({ item: it, mode: "vinculo" })}>{altaBejermanHabilitada ? "Vincular o crear en Bejerman" : "Vincular código"}</button>}</div></td>
                    </tr>
                    {isOpen && (
                      <tr className="border-t">
                        <td className="p-3 bg-gray-50" colSpan={colCount}>
                          {detail.loading ? (
                            <div className="text-sm text-gray-500">Cargando detalle...</div>
                          ) : detail.error ? (
                            <div className="bg-red-100 text-red-700 p-2 rounded">{detail.error}</div>
                          ) : detail.data ? (
                            <div>
                              <div className="flex items-start justify-between gap-3 mb-3">
                                <div>
                                  <div className="text-xs text-gray-500">
                                    Código:{" "}
                                    <span className="font-medium text-gray-800">
                                      {codigoOficialRepuesto(detail.data) || codigoOficialRepuesto(it)}
                                    </span>
                                  </div>
                                  <div className="text-lg font-semibold">
                                    {detail.data.nombre || it.nombre}
                                  </div>
                                  <div className="flex flex-wrap gap-1 mt-2">
                                    {(it.stock_bejerman != null && Number(it.stock_bejerman) < 0) && (
                                      <Chip tone="red">Stock negativo</Chip>
                                    )}
                                    {!(it.stock_bejerman != null && Number(it.stock_bejerman) < 0) &&
                                      cumpleDisponibilidadRepuesto(it, "bajo", depositoFiltro) && (
                                        <Chip tone="yellow">Stock bajo</Chip>
                                      )}
                                    {detail.data.stock_permiso?.activo && (
                                      <Chip tone="green">Edición habilitada</Chip>
                                    )}
                                  </div>
                                </div>
                                <div className="flex items-center gap-3">
                                  {canDelete && !it.bejerman_vinculado && (
                                    <button
                                      className="text-xs text-red-600 underline"
                                      type="button"
                                      onClick={() => handleDeleteRepuesto(it.id)}
                                    >
                                      Desactivar ficha
                                    </button>
                                  )}
                                  <button
                                    className="text-xs text-gray-500 underline"
                                    type="button"
                                    onClick={() => toggleDetalle(it.id)}
                                  >
                                    Cerrar
                                  </button>
                                </div>
                              </div>
                              <div className="mb-3 grid gap-3 md:grid-cols-2">{(it.stock_depositos || []).map((stock) => <div key={stock.deposito} className="rounded-lg border bg-white p-3"><div className="mb-2 text-sm font-semibold text-slate-700">{stock.deposito === "TALLER" ? "Taller (usados, sólo NEXORA)" : `Depósito ${stock.deposito}`}</div><RepuestoStockResumen item={it} deposito={stock.deposito} />{stock.partidas?.length > 0 && <details className="mt-2 text-xs text-slate-600"><summary className="cursor-pointer">Partidas ({stock.partidas.length}) · de la más antigua a la más nueva</summary><p className="mt-1 text-[11px] text-slate-500">Fecha del lote en Bejerman: vencimiento o, si no se cargó, ingreso. Conviene usar primero la más antigua.</p><div className="mt-2 max-h-48 overflow-auto">{stock.partidas.map((partida) => <div key={partida.partida} className="flex justify-between gap-3 border-t py-1"><span className="font-mono">{partida.partida}{partida.usar_primero && <span className="ml-2 rounded-full bg-emerald-50 px-2 py-0.5 font-sans text-[10px] font-medium text-emerald-800">Usar primero</span>}</span><span>{fechaLote(partida.fecha_vto_ingreso) || "Sin fecha"} · Disponible: {cantidadRepuesto(partida.disponible)}{Number(partida.ajuste_pendiente || 0) !== 0 ? ` · ajuste pendiente ${Number(partida.ajuste_pendiente) > 0 ? "+" : ""}${cantidadRepuesto(partida.ajuste_pendiente)}` : ""}</span></div>)}</div></details>}</div>)}</div>
                              <Tabs
                                value={detailTab}
                                onChange={setTab}
                                items={[
                                  { value: "detalle", label: "Detalle" },
                                  { value: "proveedores", label: "Proveedores" },
                                  { value: "movimientos", label: "Movimientos" },
                                ]}
                              />
                              {detailTab === "detalle" && (
                                <div className="space-y-3">
                                  {canEditDetalle && (
                                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                                      <div className="md:col-span-2">
                                        <label className="text-xs text-gray-500">Nombre</label>
                                        <Input
                                          value={detailDraft.nombre || ""}
                                          onChange={(e) =>
                                            updateDetalleDraft(it.id, "nombre", e.target.value)
                                          }
                                          disabled={!canEditDetalle}
                                        />
                                      </div>
                                    </div>
                                  )}
                                  {canSeeCosts && (
                                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                                      <div className="border rounded p-2 bg-white">
                                        <div className="text-xs text-gray-500">Costo</div>
                                        {canEditCost ? (
                                          <div className="space-y-2">
                                            <div className="flex gap-2">
                                              <select
                                                className="border rounded p-1"
                                                value={detailDraft.costo_moneda || "USD"}
                                                onChange={(e) =>
                                                  updateDetalleDraft(it.id, "costo_moneda", e.target.value)
                                                }
                                              >
                                                {COST_CURRENCY_OPTIONS.map((opt) => (
                                                  <option key={opt.value} value={opt.value}>
                                                    {opt.label}
                                                  </option>
                                                ))}
                                              </select>
                                              <input
                                                type="number"
                                                step="0.01"
                                                className="border rounded p-1 w-full text-right"
                                                value={detailDraft.costo_valor || ""}
                                                onChange={(e) =>
                                                  updateDetalleDraft(it.id, "costo_valor", e.target.value)
                                                }
                                              />
                                            </div>
                                            <div className="text-xs text-gray-400">
                                              Equiv. ARS: {formatMoney(precioPreview.costoArs)}
                                            </div>
                                          </div>
                                        ) : (
                                          <div className="space-y-1">
                                            <div className="font-medium">
                                              {formatMoney(detail.data?.costo_valor, detail.data?.costo_moneda || "USD")}
                                            </div>
                                            <div className="text-xs text-gray-400">
                                              Equiv. ARS: {formatMoney(detail.data?.costo_ars)}
                                            </div>
                                          </div>
                                        )}
                                      </div>
                                      <div className="border rounded p-2 bg-white">
                                        <div className="text-xs text-gray-500">Multiplicador</div>
                                        {canManage ? (
                                          <div className="space-y-2">
                                            <input
                                              type="number"
                                              step="0.0001"
                                              className="border rounded p-1 w-full text-right"
                                              value={detailDraft.multiplicador || ""}
                                              placeholder={
                                                config?.multiplicador_general != null
                                                  ? String(config.multiplicador_general)
                                                  : ""
                                              }
                                              onChange={(e) =>
                                                updateDetalleDraft(it.id, "multiplicador", e.target.value)
                                              }
                                            />
                                            <div className="text-xs text-gray-400">
                                              Aplicado: {precioPreview.mult ?? "-"}
                                            </div>
                                          </div>
                                        ) : (
                                          <div className="font-medium">
                                            {detail.data?.multiplicador_aplicado ?? "-"}
                                          </div>
                                        )}
                                      </div>
                                      <div className="border rounded p-2 bg-white">
                                        <div className="text-xs text-gray-500">Precio venta</div>
                                        <div className="font-medium">
                                          {formatMoney(precioPreview.precio ?? detail.data?.precio_venta)}
                                        </div>
                                      </div>
                                    </div>
                                  )}
                                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                                    <div className="md:col-span-2">
                                      <label className="text-xs text-gray-500">Tipo de artículo</label>
                                      <select
                                        className="border rounded p-2 w-full"
                                        value={detailDraft.tipo_articulo || "nuevo"}
                                        onChange={(e) =>
                                          updateDetalleDraft(it.id, "tipo_articulo", e.target.value)
                                        }
                                        disabled={!canEditDetalle}
                                      >
                                        {TIPO_ARTICULO_OPTIONS.map((opt) => (
                                          <option
                                            key={opt.value}
                                            value={opt.value}
                                            disabled={opt.value === "usado" && !!it.bejerman_vinculado}
                                          >
                                            {opt.label}
                                          </option>
                                        ))}
                                      </select>
                                      <p className="mt-1 text-xs text-gray-500">
                                        {it.bejerman_vinculado
                                          ? "Vinculado con Bejerman: es un repuesto nuevo. Para el usado, creá una ficha aparte."
                                          : (detailDraft.tipo_articulo || "nuevo") === "usado"
                                            ? "Stock sólo en NEXORA, en el taller. Se carga y se corrige con Registrar conteo."
                                            : "Stock legal en Bejerman: vinculá el artículo para consultarlo."}
                                      </p>
                                    </div>
                                    <div>
                                      <label className="text-xs text-gray-500">
                                        Equipo (Marca | Modelo | Variante)
                                      </label>
                                      <div className="relative">
                                        <div className="flex flex-wrap gap-2 items-center">
                                          <input
                                            className="border rounded p-2 flex-1 min-w-[220px]"
                                            placeholder="Escribir para buscar..."
                                            value={equipoInput}
                                            onFocus={() => {
                                              setEquipOpenId(it.id);
                                            }}
                                            onBlur={() => {
                                              setTimeout(() => {
                                                setEquipOpenId((prev) => (prev === it.id ? null : prev));
                                              }, 150);
                                            }}
                                            onChange={(e) => {
                                              const value = e.target.value;
                                              updateDetalleState(it.id, {
                                                equipoInput: value,
                                                equipoErr: "",
                                              });
                                            }}
                                            onKeyDown={(e) => {
                                              if (e.key !== "Enter") return;
                                              e.preventDefault();
                                              if (!equipoInput.trim()) return;
                                              if (!equipoMatch) {
                                                updateDetalleState(it.id, {
                                                  equipoErr: equipoYaAgregado || "Seleccione un equipo de la lista.",
                                                });
                                                return;
                                              }
                                              addEquipoLine(it.id, equipoMatch);
                                              setEquipOpenId(null);
                                            }}
                                            disabled={!canEditDetalle}
                                          />
                                          <button
                                            className="px-3 py-2 border rounded text-xs disabled:opacity-60"
                                            type="button"
                                            onClick={() => {
                                              if (!equipoInput.trim()) return;
                                              if (!equipoMatch) {
                                                updateDetalleState(it.id, {
                                                  equipoErr: equipoYaAgregado || "Seleccione un equipo de la lista.",
                                                });
                                                return;
                                              }
                                              addEquipoLine(it.id, equipoMatch);
                                              setEquipOpenId(null);
                                            }}
                                            disabled={!canEditDetalle}
                                          >
                                            Agregar
                                          </button>
                                        </div>
                                        {equipDropdownOpen && (
                                          <div
                                            className="absolute left-0 right-0 mt-1 bg-white border rounded shadow-lg z-20 max-h-56 overflow-auto"
                                            onMouseDown={(e) => e.preventDefault()}
                                          >
                                            {equipOptionsLoadingUi && (
                                              <div className="p-2 text-xs text-gray-500">
                                                Cargando equipos...
                                              </div>
                                            )}
                                            {!equipOptionsLoadingUi && equipOptionsErr && (
                                              <div className="p-2 text-xs text-red-600">
                                                {equipOptionsErr}
                                              </div>
                                            )}
                                            {!equipOptionsLoadingUi &&
                                              !equipOptionsErr &&
                                              !equipoSuggestionsTop.length && (
                                                <div className="p-2 text-xs text-gray-500">
                                                  {equipoSoloAgregados
                                                    ? "Los equipos que coinciden ya están agregados."
                                                    : "Sin resultados"}
                                                </div>
                                              )}
                                            {!equipOptionsLoadingUi &&
                                              !equipOptionsErr &&
                                              equipoSuggestionsTop.map((opt) => (
                                                <button
                                                  key={opt}
                                                  type="button"
                                                  className="w-full text-left px-3 py-2 text-sm hover:bg-gray-100"
                                                  onClick={() => {
                                                    addEquipoLine(it.id, opt);
                                                    setEquipOpenId(null);
                                                  }}
                                                >
                                                  {opt}
                                                </button>
                                              ))}
                                          </div>
                                        )}
                                      </div>
                                      {detail.equipoErr && (
                                        <div className="text-xs text-red-600 mt-1">
                                          {detail.equipoErr}
                                        </div>
                                      )}
                                      <div className="flex flex-wrap gap-2 mt-2">
                                        {equipoLines.map((line) => (
                                          <div
                                            key={line}
                                            className="flex items-center gap-2 border rounded px-2 py-1 text-xs bg-white"
                                          >
                                            <span>{line}</span>
                                            {canEditDetalle && (
                                              <button
                                                type="button"
                                                className="text-red-600 underline"
                                                onClick={() => removeEquipoLine(it.id, line)}
                                              >
                                                Quitar
                                              </button>
                                            )}
                                          </div>
                                        ))}
                                        {!equipoLines.length && (
                                          <span className="text-xs text-gray-500">
                                            Sin equipos asignados
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                    <div>
                                      <label className="text-xs text-gray-500">Unidad de medida</label>
                                      {it.bejerman_codigo ? (
                                        <p className="p-2 text-sm">
                                          {UNIDADES[normalizarUnidad(detailDraft.unidad_medida)].etiqueta}
                                          <span className="block text-xs text-gray-500">La define la clase del artículo en Bejerman.</span>
                                        </p>
                                      ) : (
                                        <select
                                          className="border rounded p-2 w-full"
                                          value={normalizarUnidad(detailDraft.unidad_medida)}
                                          onChange={(e) =>
                                            updateDetalleDraft(it.id, "unidad_medida", e.target.value)
                                          }
                                          disabled={!canEditDetalle}
                                        >
                                          {Object.entries(UNIDADES).map(([value, unidad]) => <option key={value} value={value}>{unidad.etiqueta}</option>)}
                                        </select>
                                      )}
                                    </div>
                                    <div>
                                      <label className="text-xs text-gray-500">Marca / fabricante</label>
                                      <Input
                                        value={detailDraft.marca_fabricante || ""}
                                        onChange={(e) =>
                                          updateDetalleDraft(it.id, "marca_fabricante", e.target.value)
                                        }
                                        disabled={!canEditDetalle}
                                      />
                                    </div>
                                    <div>
                                      <label className="text-xs text-gray-500">Nro parte</label>
                                      <Input
                                        value={detailDraft.nro_parte || ""}
                                        onChange={(e) =>
                                          updateDetalleDraft(it.id, "nro_parte", e.target.value)
                                        }
                                        disabled={!canEditDetalle}
                                      />
                                    </div>
                                    <div>
                                      <label className="text-xs text-gray-500">Fecha última compra</label>
                                      <input
                                        type="date"
                                        className="border rounded p-2 w-full"
                                        value={detailDraft.fecha_ultima_compra || ""}
                                        onChange={(e) =>
                                          updateDetalleDraft(it.id, "fecha_ultima_compra", e.target.value)
                                        }
                                        disabled={!canEditDetalle}
                                      />
                                    </div>
                                    <div>
                                      <div className="text-xs text-gray-500">Último conteo</div>
                                      <div className="mt-1 rounded border bg-white p-2 text-sm text-slate-700">
                                        {detail.data?.ultimo_conteo
                                          ? `${formatTs(detail.data.ultimo_conteo.fecha)} · ${detail.data.ultimo_conteo.usuario || "sin usuario"} · ${etiquetaDeposito(detail.data.ultimo_conteo.deposito)}`
                                          : "Sin conteos registrados"}
                                      </div>
                                      <p className="mt-1 text-xs text-gray-500">Se completa solo al registrar un conteo.</p>
                                    </div>
                                    <div className="md:col-span-2">
                                      <label className="text-xs text-gray-500">Notas</label>
                                      <textarea
                                        className="border rounded p-2 w-full min-h-[80px]"
                                        value={detailDraft.notas || ""}
                                        onChange={(e) =>
                                          updateDetalleDraft(it.id, "notas", e.target.value)
                                        }
                                        disabled={!canEditDetalle}
                                      />
                                    </div>
                                  </div>
                                  {(canEditDetalle || canEditCost) && (
                                    <div className="flex justify-end">
                                      <button
                                        className="px-3 py-2 border rounded text-sm disabled:opacity-60"
                                        onClick={() => saveDetalle(it.id)}
                                        disabled={!detailHasChanges || detail.savingDetalle}
                                        type="button"
                                      >
                                        {detail.savingDetalle ? "Guardando..." : "Guardar detalle"}
                                      </button>
                                    </div>
                                  )}
                                </div>
                              )}
                              {detailTab === "proveedores" && (
                                <div className="space-y-3">
                                  {!canManage && (
                                    <div className="flex flex-wrap gap-2">
                                      {(detail.data?.proveedores || []).map((p) => (
                                        <Chip key={p.id} tone="blue">{p.proveedor_nombre}</Chip>
                                      ))}
                                      {!detail.data?.proveedores?.length && (
                                        <span className="text-xs text-gray-500">Sin proveedores</span>
                                      )}
                                    </div>
                                  )}
                                  {canManage && (
                                    <>
                                      <div className="space-y-2">
                                        {proveedoresDraft.map((p, idx) => (
                                          <div key={`${p.proveedor_id || "n"}-${idx}`} className="grid grid-cols-1 md:grid-cols-6 gap-2 items-end">
                                            <div className="md:col-span-2">
                                              <label className="text-xs text-gray-500">Proveedor</label>
                                              <ComboInput
                                                value={p.proveedor_nombre || ""}
                                                options={proveedores.map((prov) => prov.nombre)}
                                                onChange={(value) =>
                                                  updateProveedorDraft(it.id, idx, "proveedor_nombre", value)
                                                }
                                                toggleLabel="Ver los proveedores"
                                                emptyText="Ningún proveedor coincide con lo escrito."
                                              />
                                            </div>
                                            <div>
                                              <label className="text-xs text-gray-500">SKU</label>
                                              <input
                                                className="border rounded p-2 w-full"
                                                value={p.sku_proveedor || ""}
                                                onChange={(e) =>
                                                  updateProveedorDraft(it.id, idx, "sku_proveedor", e.target.value)
                                                }
                                              />
                                            </div>
                                            <div>
                                              <label className="text-xs text-gray-500">Lead time</label>
                                              <input
                                                type="number"
                                                className="border rounded p-2 w-full"
                                                value={p.lead_time_dias || ""}
                                                onChange={(e) =>
                                                  updateProveedorDraft(it.id, idx, "lead_time_dias", e.target.value)
                                                }
                                              />
                                            </div>
                                            <div>
                                              <label className="text-xs text-gray-500">Prioridad</label>
                                              <input
                                                type="number"
                                                className="border rounded p-2 w-full"
                                                value={p.prioridad || ""}
                                                onChange={(e) =>
                                                  updateProveedorDraft(it.id, idx, "prioridad", e.target.value)
                                                }
                                              />
                                            </div>
                                            <div>
                                              <label className="text-xs text-gray-500">Última compra</label>
                                              <input
                                                type="date"
                                                className="border rounded p-2 w-full"
                                                value={p.ultima_compra || ""}
                                                onChange={(e) =>
                                                  updateProveedorDraft(it.id, idx, "ultima_compra", e.target.value)
                                                }
                                              />
                                            </div>
                                            <div className="md:col-span-6 flex justify-end">
                                              <button
                                                className="text-xs text-red-600 underline"
                                                type="button"
                                                onClick={() => removeProveedorDraft(it.id, idx)}
                                              >
                                                Quitar
                                              </button>
                                            </div>
                                          </div>
                                        ))}
                                        {!proveedoresDraft.length && (
                                          <div className="text-xs text-gray-500">Sin proveedores</div>
                                        )}
                                      </div>
                                      <div className="flex flex-wrap justify-between gap-2">
                                        <button
                                          className="px-3 py-2 border rounded text-sm"
                                          type="button"
                                          onClick={() => addProveedorDraft(it.id)}
                                        >
                                          Agregar proveedor
                                        </button>
                                        <button
                                          className="px-3 py-2 border rounded text-sm disabled:opacity-60"
                                          type="button"
                                          onClick={() => saveProveedores(it.id)}
                                          disabled={detail.savingProveedores}
                                        >
                                          {detail.savingProveedores ? "Guardando..." : "Guardar proveedores"}
                                        </button>
                                      </div>
                                    </>
                                  )}
                                </div>
                              )}
                              {detailTab === "movimientos" && (
                                <RepuestosMovimientosTabla repuestoId={it.id} limit={50} />
                              )}
                            </div>
                          ) : (
                            <div className="text-sm text-gray-500">Sin detalle</div>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
              {!filtered.length && (
                <tr>
                  <td className="p-3 text-gray-500" colSpan={colCount}>
                    Sin repuestos
                  </td>
                </tr>
              )}
            </tbody>
          </table>
          </DesktopTableWrap>
        </div>
      </div>

      <RepuestosCompraModal open={compraOpen} items={items} initialItem={compraInitialItem} onClose={() => { setCompraOpen(false); setCompraInitialItem(null); }} onRegistered={loadRepuestos} />
      {gestion && <RepuestoGestionModal item={gestion.item} mode={gestion.mode} altaBejermanHabilitada={altaBejermanHabilitada} onClose={() => setGestion(null)} onUpdated={async (item) => { if (item?.id) applyItemUpdate(item); setOperacionesKey((value) => value + 1); setDetalles((prev) => { const next = { ...prev }; delete next[gestion.item.id]; return next; }); if (openId === gestion.item.id) setOpenId(null); await loadRepuestos(); }} />}

      {movimientosOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Movimientos de repuestos"
          onClick={() => setMovimientosOpen(false)}
        >
          <div
            className="bg-white rounded shadow-xl w-full max-w-7xl max-h-[85vh] overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b p-3">
              <div className="font-medium">Movimientos de repuestos</div>
              <button className="text-xs text-gray-500 underline" onClick={() => setMovimientosOpen(false)} type="button">
                Cerrar
              </button>
            </div>
            <div className="overflow-auto max-h-[75vh] p-3">
              <RepuestosMovimientosTabla limit={200} conFiltros />
            </div>
          </div>
        </div>
      )}

      {cambiosOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          onClick={() => {
            setCambiosOpen(false);
            setCambios([]);
          }}
        >
          <div
            className="bg-white rounded shadow-xl w-full max-w-4xl max-h-[85vh] overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b p-3">
              <div className="font-medium">Cambios de nombres</div>
              <div className="flex items-center gap-3">
                <button
                  className="text-xs text-gray-500 underline"
                  type="button"
                  onClick={exportCambiosCSV}
                  disabled={!cambios.length}
                >
                  Exportar CSV
                </button>
                <button
                  className="text-xs text-gray-500 underline"
                  onClick={() => {
                    setCambiosOpen(false);
                    setCambios([]);
                  }}
                  type="button"
                >
                  Cerrar
                </button>
              </div>
            </div>
            <div className="p-3 overflow-auto max-h-[75vh]">
              {cambiosErr && (
                <div className="bg-red-100 text-red-700 p-2 rounded mb-2">{cambiosErr}</div>
              )}
              <table className="min-w-full text-xs">
                <thead>
                  <tr className="text-left">
                    <th className="p-2">Fecha</th>
                    <th className="p-2">Usuario</th>
                    <th className="p-2">Acción</th>
                    <th className="p-2">Código</th>
                    <th className="p-2">Nombre anterior</th>
                    <th className="p-2">Nombre nuevo</th>
                  </tr>
                </thead>
                <tbody>
                  {cambios.map((c) => (
                    <tr key={c.id} className="border-t">
                      <td className="p-2">{formatTs(c.created_at)}</td>
                      <td className="p-2">{c.created_by_nombre || "-"}</td>
                      <td className="p-2">{c.accion}</td>
                      <td className="p-2">{c.codigo || "-"}</td>
                      <td className="p-2">{c.nombre_prev || "-"}</td>
                      <td className="p-2">{c.nombre_new || "-"}</td>
                    </tr>
                  ))}
                  {cambiosLoading && (
                    <tr>
                      <td className="p-3 text-gray-500" colSpan={6}>
                        Cargando...
                      </td>
                    </tr>
                  )}
                  {!cambiosLoading && !cambios.length && (
                    <tr>
                      <td className="p-3 text-gray-500" colSpan={6}>
                        Sin cambios
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}


