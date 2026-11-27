import TechnicalQuoteReview from "../../../components/TechnicalQuoteReview";
import TechnicalCatalogAdmin from "../../../components/TechnicalCatalogAdmin";
import { useEffect, useRef, useState } from "react";
import { getQuotePdfInfo, resolveApiUrl } from "../../../lib/api";
import RejectedBudgetChargeModal from "../../../components/RejectedBudgetChargeModal";
import AnularPresupuestoModal from "../../../components/AnularPresupuestoModal";
import RepuestoCreateModal from "../../../components/RepuestoCreateModal";
import ComboInput from "../../../components/ComboInput";
import GarantiaNotice from "../GarantiaNotice";
import { useAuth } from "../../../context/AuthContext";
import { normalizeRole } from "../../../lib/authz";
import { can, PERMISSION_CODES } from "../../../lib/permissions";
import { formatDateTime as formatDateTimeHelper, isDemoReturn, isMgOwned } from "../../../lib/ui-helpers";
import { etiquetaTipoArticulo } from "../../../lib/repuestos-inventario";
import { aCarga, aStock, esPorLargo, simboloStock } from "../../../lib/repuestos-unidades";
import {
  getQuote,
  postQuoteItem,
  patchQuoteItem,
  deleteQuoteItem,
  patchQuoteResumen,
  postQuoteEmitir,
  postQuoteAprobar,
  postQuoteRechazar,
  postQuoteRevertirRechazo,
  postQuoteAnular,
  postQuoteNuevaVersion,
  postQuoteNoAplica,
  postQuoteQuitarNoAplica,
  getRepuestosCatalogo,
  getRepuestosStockPermisos,
} from "../../../lib/api";

import {
  RELEASE_AFTER_APPROVAL_STATES,
  offersReleaseOrderOnApproval,
} from "../../../lib/release-flow";

const DEFAULT_FORMA_PAGO = "30 F.F.";
const DEFAULT_PLAZO_ENTREGA_TXT = "< 5 D\u00cdAS H\u00c1BILES";
const DEFAULT_GARANTIA_TXT = "90 D\u00cdAS";
const DEFAULT_MANT_OFERTA_TXT = "7 D\u00cdAS";

function normalizeQuoteEstado(estado) {
  const value = String(estado || "").trim();
  return value === "emitido" ? "presupuestado" : value;
}

function buildEquipoHints(data) {
  const marca = String(data?.marca || "").trim();
  const modelo = String(data?.modelo || "").trim();
  const variante = String(data?.equipo_variante || "").trim();
  const seen = new Set();
  const hints = [
    [marca, modelo, variante],
    [marca, modelo],
    [modelo, variante],
    [modelo],
  ]
    .map((parts) => parts.filter(Boolean).join(" | ").trim())
    .filter(Boolean)
    .filter((value) => {
      const key = value.toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  return hints;
}

function quoteStatusLabel(estado, tituloDocCap) {
  const normalizedEstado = normalizeQuoteEstado(estado);
  const ending = tituloDocCap === 'Cotización' ? 'a' : 'o';
  const labels = {
    pendiente: `${tituloDocCap} pendiente`,
    presupuestado: `${tituloDocCap} emitid${ending}`,
    aprobado: `${tituloDocCap} aprobad${ending}`,
    rechazado: `${tituloDocCap} rechazad${ending}`,
    anulado: `${tituloDocCap} anulad${ending}`,
    sustituido: `${tituloDocCap} sustituid${ending}`,
    no_aplica: "No aplica",
  };
  return labels[normalizedEstado] || normalizedEstado || "-";
}

function quoteDateLabel(version) {
  const anulada = version?.fecha_anulado ? ` · Anulada: ${formatDateTimeHelper(version.fecha_anulado)}` : "";
  if (version?.fecha_rechazado) return `Rechazada: ${formatDateTimeHelper(version.fecha_rechazado)}${anulada}`;
  if (version?.fecha_aprobado) return `Aprobada: ${formatDateTimeHelper(version.fecha_aprobado)}${anulada}`;
  if (version?.fecha_emitido) return `Emitida: ${formatDateTimeHelper(version.fecha_emitido)}${anulada}`;
  return "Sin emitir";
}

// Lo que pasó con el aviso a Cobranzas al anular una versión aprobada.
function avisoCobranzasMessage(aviso) {
  if (!aviso) return null;
  if (aviso.notified) {
    return {
      tone: "ok",
      text: "Se anuló la versión aprobada y se avisó a Cobranzas (mail y campana) para que no la facture o emita la nota de crédito.",
    };
  }
  if (aviso.skipped === "sin_facturacion") {
    return {
      tone: "ok",
      text: "Se anuló la versión aprobada. No hizo falta avisar a Cobranzas: la OS todavía no estaba para facturar.",
    };
  }
  if (aviso.skipped === "sin_destinatarios") {
    return {
      tone: "warning",
      text: "Se anuló la versión aprobada, pero nadie de Cobranzas tiene activo el aviso: avisales a mano para que no la facturen o emitan la nota de crédito.",
    };
  }
  return {
    tone: "warning",
    text: "Se anuló la versión aprobada, pero no se pudo avisar a Cobranzas: avisales a mano para que no la facturen o emitan la nota de crédito.",
  };
}

function Section({ title, actions, children }) {
  return (
    <section className="mb-4 rounded-lg border border-slate-200 bg-white p-4">
      {(title || actions) ? (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          {title ? <h3 className="font-semibold text-slate-800">{title}</h3> : null}
          {actions}
        </div>
      ) : null}
      {children}
    </section>
  );
}

// Cantidad del renglón: un repuesto que se mide por largo se escribe en cm y se guarda en metros.
function QuantityInput({ value, unidad, onChange, onBlur, onKeyDown, disabled }) {
  if (!esPorLargo(unidad)) {
    return <input type="number" step="0.01" className="border rounded p-1 w-24 text-right" value={value} onChange={(e) => onChange(e.target.value)} onBlur={onBlur} onKeyDown={onKeyDown} disabled={disabled} />;
  }
  return (
    <span className="inline-flex items-center gap-1">
      <input type="number" step="1" min="1" aria-label="Largo en cm" placeholder="cm" className="border rounded p-1 w-20 text-right"
        value={aCarga(value, unidad)} onChange={(e) => onChange(aStock(e.target.value, unidad))} onBlur={onBlur} onKeyDown={onKeyDown} disabled={disabled} />
      <span className="text-xs text-slate-600">cm</span>
    </span>
  );
}

function StockAssignment({ item, deposito, partida, disabled, onDepositChange, onPartidaChange, onBlur }) {
  const stock = item.stock;
  // Los usados no existen en Bejerman: su único depósito es el taller de NEXORA.
  const usado = stock?.tipo_articulo === "usado";
  const depositoEfectivo = usado ? "TALLER" : (deposito || "VAL");
  const depositStock = stock?.stock_depositos?.find((row) => row.deposito === depositoEfectivo);
  const available = depositStock?.disponible;
  const shortage = available != null && Number(item.qty) > Number(available) && Number(item.qty) > 0;
  // Bejerman devuelve los lotes ordenados del más viejo al más nuevo (vencimiento o ingreso).
  const lotes = (depositStock?.partidas || []).filter((lot) => Number(lot.disponible ?? 0) > 0);
  const fechaLote = (value) => (value ? String(value).slice(0, 10).split("-").reverse().join("/") : "sin fecha");
  return (
    <div className="w-40 max-w-full space-y-1">
      <select className="w-full min-w-0 rounded border p-1" aria-label={`Depósito de ${item.descripcion || "repuesto"}`} value={depositoEfectivo} onChange={onDepositChange} disabled={disabled || usado}>
        {usado ? <option value="TALLER">Taller · Usados</option> : (
          <>
            <option value="VAL">VAL · Venta / compras</option>
            <option value="SAR">SAR · Repuestos</option>
          </>
        )}
      </select>
      {!usado && (stock?.controla_partida || partida) ? (
        <>
          <ComboInput
            inputClassName="rounded border p-1"
            aria-label={`Partida de ${item.descripcion || "repuesto"}`}
            placeholder="Seleccionar o ingresar partida"
            value={partida || ""}
            onChange={(value) => onPartidaChange({ target: { value } })}
            onBlur={onBlur}
            disabled={disabled}
            toggleLabel="Ver las partidas disponibles"
            emptyText="Ninguna partida coincide con lo escrito."
            options={lotes.map((lot, index) => ({
              value: lot.partida,
              detail: `${index === 0 ? "Más antigua · " : ""}Vto./ingreso ${fechaLote(lot.fecha_vto_ingreso)} · Disponible: ${lot.disponible ?? "sin datos"}`,
            }))}
          />
          {lotes[0] && !partida ? <div className="text-xs text-slate-500">Usar primero: {lotes[0].partida}</div> : null}
        </>
      ) : null}
      {stock?.controla_stock === false ? <div className="text-xs text-slate-500">Artículo sin control de stock</div> : (
        <div className={`text-xs ${shortage ? "text-amber-800" : "text-slate-600"}`}>
          {available == null ? "Stock pendiente de confirmar" : `Disponible: ${available}`}
          {stock?.reservado_nexora > 0 ? <span className="block">Otras reservas: {stock.reservado_nexora}</span> : null}
          {stock?.estado_sync === "desactualizado" ? <span className="block text-amber-800">La lectura necesita actualizarse.</span> : null}
          {shortage ? <span className="block">Faltante; podés continuar.</span> : null}
        </div>
      )}
    </div>
  );
}

export default function PresupuestoTab({ id, data, canManagePresupuesto, canSeeCosts, money, isCotizacion, refreshIngreso, setErr, onOpenReleaseModal }) {
  const { user } = useAuth();
  const role = normalizeRole(user?.rol);
  const hasRepuestosManagePermission = can(user, PERMISSION_CODES.ACTION_SPARE_PARTS_MANAGE);
  const canManageRepuestos = hasRepuestosManagePermission && ["jefe", "jefe_veedor", "jefe_suplente"].includes(role);
  const canEditRepuestoCost = canManageRepuestos && can(user, PERMISSION_CODES.ACTION_SPARE_PARTS_VIEW_COSTS);
  const isTech = role === "tecnico";
  const [repuestoCreatePermission, setRepuestoCreatePermission] = useState(null);
  const [repuestoCreateContext, setRepuestoCreateContext] = useState(null);
  const newRepDescriptionRef = useRef(null);
  const tituloDoc = isCotizacion ? "cotización" : "presupuesto";
  const tituloDocCap = isCotizacion ? "Cotización" : "Presupuesto";

  const [qErr, setQErr] = useState("");
  const [qLoading, setQLoading] = useState(false);
  const [quote, setQuote] = useState(null);
  const [itemDrafts, setItemDrafts] = useState({});
  const itemDraftsRef = useRef({});
  const quoteWriteQueue = useRef(Promise.resolve());
  const [savingItems, setSavingItems] = useState(0);
  const [repOptions, setRepOptions] = useState([]);
  const [repQuery, setRepQuery] = useState("");
  const [repListOpen, setRepListOpen] = useState(false);
  const [repActiveKey, setRepActiveKey] = useState(null);
  const [repHighlight, setRepHighlight] = useState(0);
  const repListRef = useRef(null);
  const repAnchorRef = useRef(null);
  const repItemRefs = useRef([]);

  const [autorizadoPor, setAutorizadoPor] = useState("Cliente");
  const [formaPago, setFormaPago] = useState(DEFAULT_FORMA_PAGO);
  const [plazoEntregaTxt, setPlazoEntregaTxt] = useState(DEFAULT_PLAZO_ENTREGA_TXT);
  const [garantiaTxt, setGarantiaTxt] = useState(DEFAULT_GARANTIA_TXT);
  const [mantOfertaTxt, setMantOfertaTxt] = useState(DEFAULT_MANT_OFERTA_TXT);
  const [emitiendo, setEmitiendo] = useState(false);
  const [aprobando, setAprobando] = useState(false);
  const [anulando, setAnulando] = useState(false);
  const [anularModalOpen, setAnularModalOpen] = useState(false);
  const [anularModalError, setAnularModalError] = useState("");
  const [rechazando, setRechazando] = useState(false);
  const [rejectModalOpen, setRejectModalOpen] = useState(false);
  const [rejectModalError, setRejectModalError] = useState("");
  const [creandoVersion, setCreandoVersion] = useState(false);
  const [selectedQuoteId, setSelectedQuoteId] = useState(null);
  const [quoteNotice, setQuoteNotice] = useState("");
  const [quoteWarning, setQuoteWarning] = useState("");

  const [nuevoRep, setNuevoRep] = useState({ repuesto_id: "", repuesto_codigo: "", descripcion: "", qty: "1", unidad_medida: "unidad", stock_deposito: "VAL", stock_partida: "", costo_u_neto: "", multiplicador: null, precio_u: "" });
  const [manoObraStr, setManoObraStr] = useState("");
  const equipoHints = buildEquipoHints(data);
  const currentQuoteId = Number(quote?.current_quote_id ?? quote?.quote_id ?? 0) || null;
  const activeQuoteId = Number(quote?.quote_id ?? currentQuoteId ?? 0) || null;
  const quoteEstado = normalizeQuoteEstado(quote?.estado || data?.presupuesto_estado || "pendiente");
  const repairBonusActive = Boolean(quote?.technical?.labor_snapshot?.bonificar_reparacion);
  const isAprobado = quoteEstado === "aprobado";
  const isEditableQuote = Boolean(quote?.is_editable) || (Boolean(quote?.is_current) && ["pendiente", "presupuestado"].includes(quoteEstado));
  const isReadOnlyQuote = !canManagePresupuesto || !isEditableQuote || emitiendo || aprobando || anulando || rechazando || creandoVersion;
  const canCreateRepuesto = hasRepuestosManagePermission && (canManageRepuestos || (
    isTech && Number(repuestoCreatePermission?.tecnico_id) === Number(user?.id) &&
    !repuestoCreatePermission?.revoked_at && Date.parse(repuestoCreatePermission?.expires_at) > Date.now()
  ));
  const canCreateFromRepList = canCreateRepuesto && !isReadOnlyQuote && ["code-new", "desc-new"].includes(repActiveKey);
  const repOptionCount = repOptions.length + (canCreateFromRepList ? 1 : 0);
  const canOpenPdf = Boolean(activeQuoteId) && (Boolean(quote?.pdf_url) || ["presupuestado", "aprobado", "rechazado"].includes(quoteEstado));
  const canRejectQuote = Boolean(quote?.can_reject) || quoteEstado === "presupuestado";
  const currentRejectReference = quote ? {
    quoteId: quote.quote_id,
    versionNum: quote.version_num,
    subtotal: quote.subtotal,
    iva_21: quote.iva_21,
    total: quote.total,
  } : null;

  async function loadQuote() {
    try {
      setQErr("");
      setQLoading(true);
      const quoteIdParam = Number(selectedQuoteId);
      const q = await getQuote(
        id,
        Number.isFinite(quoteIdParam) && quoteIdParam > 0 ? { quote_id: quoteIdParam } : {}
      );
      setQuote(q);
      setManoObraStr(String(q?.mano_obra ?? "0"));
      setAutorizadoPor(q?.autorizado_por ?? "Cliente");
      setFormaPago(q?.forma_pago ?? DEFAULT_FORMA_PAGO);
      setPlazoEntregaTxt(q?.plazo_entrega_txt ?? DEFAULT_PLAZO_ENTREGA_TXT);
      setGarantiaTxt(q?.garantia_txt ?? DEFAULT_GARANTIA_TXT);
      setMantOfertaTxt(q?.mant_oferta_txt ?? DEFAULT_MANT_OFERTA_TXT);
    } catch (e) {
      setQErr(e?.message || `No se pudo cargar la ${tituloDoc}`);
      setQuote(null);
    } finally {
      setQLoading(false);
    }
  }

  useEffect(() => { setSelectedQuoteId(null); }, [id]);
  useEffect(() => { loadQuote(); }, [id, selectedQuoteId]);

  useEffect(() => {
    setRepuestoCreatePermission(null);
    if (!hasRepuestosManagePermission || !isTech || !user?.id) return;
    let alive = true;
    getRepuestosStockPermisos()
      .then((rows) => {
        if (!alive) return;
        setRepuestoCreatePermission((rows || []).find((row) => Number(row.tecnico_id) === Number(user.id)) || null);
      })
      .catch(() => { if (alive) setRepuestoCreatePermission(null); });
    return () => { alive = false; };
  }, [hasRepuestosManagePermission, isTech, user?.id]);

  useEffect(() => { setRepuestoCreateContext(null); }, [id]);

  useEffect(() => {
    const validIds = new Set((quote?.items || []).map((it) => String(it?.id)));
    setItemDrafts((prev) => {
      let changed = false;
      const next = {};
      Object.entries(prev || {}).forEach(([key, value]) => {
        if (validIds.has(String(key))) {
          next[key] = value;
        } else {
          changed = true;
        }
      });
      return changed ? next : prev;
    });
  }, [quote]);

  useEffect(() => {
    let alive = true;
    const handle = setTimeout(() => {
      getRepuestosCatalogo({ q: repQuery, limit: 50, equipo_hint: equipoHints })
        .then((rows) => { if (alive) setRepOptions(rows || []); })
        .catch(() => {});
    }, 200);
    return () => { alive = false; clearTimeout(handle); };
  }, [repQuery, equipoHints.join("||")]);

  async function abrirPdf(targetQuoteId = quote?.quote_id) {
    let targetWindow = null;
    try {
      setQErr("");
      const requestedQuoteId =
        targetQuoteId && typeof targetQuoteId === "object" && "currentTarget" in targetQuoteId
          ? null
          : targetQuoteId;
      const resolvedQuoteId = Number(requestedQuoteId ?? activeQuoteId ?? currentQuoteId ?? 0) || null;
      if (!resolvedQuoteId) throw new Error(`No hay ${tituloDoc} para imprimir.`);
      targetWindow = window.open("about:blank", "_blank");
      if (!targetWindow) throw new Error("El navegador bloqueó la pestaña del PDF. Permití las ventanas emergentes y volvé a abrirlo.");
      targetWindow.opener = null;
      targetWindow.document.title = `Preparando ${tituloDoc}...`;
      const documentInfo = await getQuotePdfInfo(id, resolvedQuoteId);
      // Acrobat puede ignorar Content-Disposition: el título también debe
      // ser el último tramo de la dirección, con su extensión .pdf.
      if (!targetWindow.closed) targetWindow.location.replace(resolveApiUrl(documentInfo.url));
    } catch (e) {
      if (targetWindow && !targetWindow.closed) targetWindow.close();
      setQErr(e?.message || `No se pudo abrir el PDF de la ${tituloDoc}`);
    }
  }

  function normalizeRepuestoCodigo(value) {
    const raw = String(value || "").trim();
    if (!raw) return "";
    const sep = " - ";
    if (raw.includes(sep)) return raw.split(sep)[0].trim();
    return raw;
  }

  function parseOptionalNumber(value) {
    if (value == null || value === "") return null;
    const normalized = typeof value === "string"
      ? value.trim().replace(",", ".")
      : value;
    const out = Number(normalized);
    return Number.isFinite(out) ? out : Number.NaN;
  }

  function roundTo(value, decimals) {
    const factor = 10 ** decimals;
    return Math.round((value + Number.EPSILON) * factor) / factor;
  }

  function formatDecimalInput(value, decimals = 4) {
    if (value == null || !Number.isFinite(value)) return "";
    return value.toFixed(decimals).replace(/\.?0+$/, "");
  }

  function calcMultiplicador(costo, precio) {
    if (!Number.isFinite(costo) || !Number.isFinite(precio) || costo <= 0) return null;
    return roundTo(precio / costo, 4);
  }

  function calcPrecioDesdeCosto(costo, multiplicador) {
    if (!Number.isFinite(costo) || !Number.isFinite(multiplicador)) return null;
    return roundTo(costo * multiplicador, 2);
  }

  function getDerivedMultiplicadorValue(costoRaw, precioRaw) {
    const costo = parseOptionalNumber(costoRaw);
    const precio = parseOptionalNumber(precioRaw);
    const multiplicador = calcMultiplicador(costo, precio);
    return formatDecimalInput(multiplicador, 4);
  }

  function getItemMultiplicadorValue(it) {
    const draft = itemDrafts[it.id] || {};
    if (Object.prototype.hasOwnProperty.call(draft, "multiplicador") && draft.multiplicador != null) {
      return draft.multiplicador;
    }
    const costo = Object.prototype.hasOwnProperty.call(draft, "costo_u_neto") ? draft.costo_u_neto : it.costo_u_neto;
    const precio = Object.prototype.hasOwnProperty.call(draft, "precio_u") ? draft.precio_u : it.precio_u;
    return getDerivedMultiplicadorValue(costo, precio);
  }

  function getNuevoRepMultiplicadorValue() {
    if (nuevoRep.multiplicador != null) return nuevoRep.multiplicador;
    return getDerivedMultiplicadorValue(nuevoRep.costo_u_neto, nuevoRep.precio_u);
  }

  function getEffectiveItemMultiplicador(it) {
    const draft = itemDrafts[it.id] || {};
    const explicit = parseOptionalNumber(draft.multiplicador);
    if (explicit != null && !Number.isNaN(explicit)) return explicit;
    const costo = parseOptionalNumber(Object.prototype.hasOwnProperty.call(draft, "costo_u_neto") ? draft.costo_u_neto : it.costo_u_neto);
    const precio = parseOptionalNumber(Object.prototype.hasOwnProperty.call(draft, "precio_u") ? draft.precio_u : it.precio_u);
    return calcMultiplicador(costo, precio);
  }

  function findRepuestoByCode(code) {
    if (!code) return null;
    const target = String(code).trim().toUpperCase();
    return repOptions.find((r) => String(r.codigo || "").trim().toUpperCase() === target) || null;
  }

  function openRepList(key, raw, anchorEl) {
    setRepActiveKey(key);
    setRepListOpen(true);
    setRepHighlight(0);
    if (anchorEl) repAnchorRef.current = anchorEl;
    if (typeof raw === "string") setRepQuery(raw);
  }

  function closeRepList() {
    setRepListOpen(false);
    setRepActiveKey(null);
    repAnchorRef.current = null;
  }

  function updateItemDraft(id, patch) {
    const next = { ...itemDraftsRef.current, [id]: { ...(itemDraftsRef.current[id] || {}), ...patch } };
    itemDraftsRef.current = next;
    setItemDrafts(next);
  }

  function clearItemDraft(id, savedDraft = null) {
    const current = itemDraftsRef.current[id];
    if (!current) return;
    const remaining = savedDraft ? Object.fromEntries(Object.entries(current).filter(([key, value]) => value !== savedDraft[key])) : {};
    const next = { ...itemDraftsRef.current };
    if (Object.keys(remaining).length) next[id] = remaining;
    else delete next[id];
    itemDraftsRef.current = next;
    setItemDrafts(next);
  }

  function queueQuoteWrite(save) {
    setSavingItems((value) => value + 1);
    const pending = quoteWriteQueue.current.catch(() => {}).then(save);
    quoteWriteQueue.current = pending;
    return pending.finally(() => setSavingItems((value) => value - 1));
  }

  async function flushItemDrafts() {
    const saved = await Promise.all((quote?.items || []).map((item) => commitItemDraft(item)));
    await quoteWriteQueue.current;
    if (saved.some((ok) => ok === false) || Object.keys(itemDraftsRef.current).length) {
      throw new Error("Revisá los renglones: hay cambios que todavía no pudieron guardarse.");
    }
  }

  function getItemValue(it, field) {
    const draft = itemDrafts[it.id];
    if (draft && Object.prototype.hasOwnProperty.call(draft, field)) {
      return draft[field];
    }
    return it?.[field] ?? "";
  }

  function handleItemCostoChange(it, raw) {
    const next = { costo_u_neto: raw };
    const costo = parseOptionalNumber(raw);
    const multiplicador = getEffectiveItemMultiplicador(it);
    const precio = calcPrecioDesdeCosto(costo, multiplicador);
    if (precio != null) {
      next.precio_u = formatDecimalInput(precio, 2);
    }
    updateItemDraft(it.id, next);
  }

  function handleItemMultiplicadorChange(it, raw) {
    const next = { multiplicador: raw };
    const costo = parseOptionalNumber(getItemValue(it, "costo_u_neto"));
    const multiplicador = parseOptionalNumber(raw);
    const precio = calcPrecioDesdeCosto(costo, multiplicador);
    if (precio != null) {
      next.precio_u = formatDecimalInput(precio, 2);
    }
    updateItemDraft(it.id, next);
  }

  function handleItemPrecioChange(it, raw) {
    updateItemDraft(it.id, { precio_u: raw, multiplicador: null });
  }

  function handleNuevoRepCostoChange(raw) {
    setNuevoRep((prev) => {
      const multiplicador = prev.multiplicador != null
        ? parseOptionalNumber(prev.multiplicador)
        : calcMultiplicador(parseOptionalNumber(prev.costo_u_neto), parseOptionalNumber(prev.precio_u));
      const costo = parseOptionalNumber(raw);
      const precio = calcPrecioDesdeCosto(costo, multiplicador);
      return {
        ...prev,
        costo_u_neto: raw,
        precio_u: precio != null ? formatDecimalInput(precio, 2) : prev.precio_u,
      };
    });
  }

  function handleNuevoRepMultiplicadorChange(raw) {
    setNuevoRep((prev) => {
      const costo = parseOptionalNumber(prev.costo_u_neto);
      const multiplicador = parseOptionalNumber(raw);
      const precio = calcPrecioDesdeCosto(costo, multiplicador);
      return {
        ...prev,
        multiplicador: raw,
        precio_u: precio != null ? formatDecimalInput(precio, 2) : prev.precio_u,
      };
    });
  }

  function handleNuevoRepPrecioChange(raw) {
    setNuevoRep((prev) => ({ ...prev, precio_u: raw, multiplicador: null }));
  }

  async function commitItemDraft(it) {
    const draft = itemDraftsRef.current[it.id];
    if (!draft) return true;

    const payload = {};

    if (Object.prototype.hasOwnProperty.call(draft, "repuesto_codigo")) {
      const code = normalizeRepuestoCodigo(draft.repuesto_codigo || "");
      if (String(it.repuesto_codigo || "") !== code) {
        payload.repuesto_codigo = code || null;
      }
    }
    if (Object.prototype.hasOwnProperty.call(draft, "descripcion")) {
      const descripcion = String(draft.descripcion || "");
      if (String(it.descripcion || "") !== descripcion) {
        payload.descripcion = descripcion;
      }
    }
    if (Object.prototype.hasOwnProperty.call(draft, "qty")) {
      const qty = parseOptionalNumber(draft.qty);
      if (qty == null || Number.isNaN(qty)) {
        setQErr("Cantidad inválida");
        return false;
      }
      if (parseOptionalNumber(it.qty) !== qty) {
        payload.qty = qty;
      }
    }
    if (Object.prototype.hasOwnProperty.call(draft, "stock_deposito")) payload.stock_deposito = draft.stock_deposito;
    if (Object.prototype.hasOwnProperty.call(draft, "stock_partida")) payload.stock_partida = draft.stock_partida || null;
    if (Object.prototype.hasOwnProperty.call(draft, "costo_u_neto")) {
      const costo = draft.costo_u_neto === "" ? null : parseOptionalNumber(draft.costo_u_neto);
      if (costo != null && (Number.isNaN(costo) || costo < 0)) {
        setQErr("Costo inv\u00e1lido");
        return;
      }
      const currentCosto = it.costo_u_neto == null ? null : parseOptionalNumber(it.costo_u_neto);
      if (currentCosto !== costo) {
        payload.costo_u_neto = costo;
      }
    }
    if (Object.prototype.hasOwnProperty.call(draft, "multiplicador") && draft.multiplicador !== "") {
      const multiplicador = parseOptionalNumber(draft.multiplicador);
      if (Number.isNaN(multiplicador) || multiplicador < 0) {
        setQErr("Multiplicador inv\u00e1lido");
        return;
      }
    }
    if (Object.prototype.hasOwnProperty.call(draft, "precio_u")) {
      const precio = parseOptionalNumber(draft.precio_u);
      if (precio == null || Number.isNaN(precio) || precio < 0) {
        setQErr("Precio inválido");
        return;
      }
      if (parseOptionalNumber(it.precio_u) !== precio) {
        payload.precio_u = precio;
      }
    }

    if (!Object.keys(payload).length) {
      clearItemDraft(it.id, draft);
      return true;
    }

    try {
      setQErr("");
      await queueQuoteWrite(async () => {
        const updated = await patchQuoteItem(id, it.id, payload);
        setQuote(updated);
      });
      clearItemDraft(it.id, draft);
      return true;
    } catch (e) {
      setQErr(e?.message || "No se pudo actualizar el ítem");
      return false;
    }
  }

  async function refreshItemCostFromCatalog(it) {
    try {
      setQErr("");
      await queueQuoteWrite(async () => {
        // Sin costo propio, el servidor vuelve a tomar el costo actual del repuesto y recalcula el precio.
        const updated = await patchQuoteItem(id, it.id, { costo_u_neto: null });
        setQuote(updated);
      });
      clearItemDraft(it.id, itemDraftsRef.current[it.id] || {});
    } catch (e) {
      setQErr(e?.message || "No se pudo actualizar el costo");
    }
  }

  async function selectRepuestoForItem(it, rep) {
    const draft = itemDraftsRef.current[it.id] || {};
    const selectedFields = Object.fromEntries(Object.entries(draft).filter(([key]) => ["repuesto_codigo", "descripcion", "precio_u", "costo_u_neto", "multiplicador"].includes(key)));
    const patch = { repuesto_codigo: rep?.codigo || "" };
    if (rep?.id) patch.repuesto_id = rep.id;
    if (rep?.precio_venta != null) patch.precio_u = Number(rep.precio_venta);
    try {
      setQErr("");
      await queueQuoteWrite(async () => setQuote(await patchQuoteItem(id, it.id, patch)));
      clearItemDraft(it.id, selectedFields);
    } catch (e) {
      setQErr(e?.message || "No se pudo actualizar el repuesto");
    }
    setRepQuery(rep?.codigo || "");
    closeRepList();
  }

  function selectRepuestoForNew(rep) {
    setNuevoRep((s) => ({
      ...s,
      repuesto_codigo: rep?.codigo || "",
      repuesto_id: rep?.id ? String(rep.id) : "",
      descripcion: rep?.nombre ? rep.nombre : s.descripcion,
      // Un repuesto que se mide por largo entra sin cantidad: se indican los cm.
      unidad_medida: rep?.unidad_medida || "unidad",
      qty: esPorLargo(rep?.unidad_medida) ? "" : (s.qty === "" ? "1" : s.qty),
      stock: rep?.stock || (rep?.stock_depositos ? rep : null),
      stock_partida: "",
      costo_u_neto: rep?.costo_ars != null ? String(rep.costo_ars) : s.costo_u_neto,
      multiplicador: null,
      precio_u: rep?.precio_venta != null ? String(rep.precio_venta) : s.precio_u,
    }));
    setRepQuery(rep?.codigo || "");
    closeRepList();
  }

  function openRepuestoCreate() {
    if (!canCreateRepuesto || isReadOnlyQuote) return;
    closeRepList();
    setRepuestoCreateContext({ ingresoId: id, initialName: nuevoRep.descripcion.trim() });
  }

  function handleRepuestoCreated(rep) {
    setRepOptions((prev) => [rep, ...prev.filter((row) => row.id !== rep.id)]);
    selectRepuestoForNew(rep);
    setQuoteNotice("Repuesto creado y seleccionado. Revisá la cantidad y el precio y presioná agregar.");
  }

  function closeRepuestoCreate() {
    setRepuestoCreateContext(null);
    requestAnimationFrame(() => newRepDescriptionRef.current?.focus());
  }

  function handleRepKeyDown(e, key, pick, raw) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!repListOpen || repActiveKey !== key) {
        openRepList(key, typeof raw === "string" ? raw : "", e.currentTarget);
        return;
      }
      if (!repOptionCount) return;
      const delta = e.key === "ArrowDown" ? 1 : -1;
      const next = (repHighlight + delta + repOptionCount) % repOptionCount;
      setRepHighlight(next);
      return;
    }
    if (e.key === "Enter") {
      if (repListOpen && repActiveKey === key && repOptionCount) {
        e.preventDefault();
        if (canCreateFromRepList && repHighlight === repOptions.length) {
          openRepuestoCreate();
          return;
        }
        const idx = Math.max(0, Math.min(repHighlight, repOptions.length - 1));
        pick(repOptions[idx]);
      }
      return;
    }
    if (e.key === "Escape") {
      if (repListOpen) {
        e.preventDefault();
        closeRepList();
      }
    }
  }

  function RepuestosList({ onPick }) {
    return (
      <div
        ref={repListRef}
        role="listbox"
        className="absolute z-30 mt-1 w-full min-w-[18rem] max-h-56 overflow-auto rounded border bg-white shadow"
        style={{ overscrollBehavior: "contain" }}
      >
        {(repOptions || []).length ? (
          repOptions.map((r, idx) => (
            <button
              key={r.id || r.codigo}
              type="button"
              role="option"
              aria-selected={idx === repHighlight}
              className={`w-full text-left px-2 py-1 hover:bg-gray-100 ${idx === repHighlight ? "bg-gray-100" : ""}`}
              ref={(el) => { repItemRefs.current[idx] = el; }}
              tabIndex={-1}
              onMouseDown={(e) => {
                e.preventDefault();
                onPick(r);
              }}
            >
              <div className="text-xs text-gray-500">{r.codigo}</div>
              {/* Nuevo o usado en gris: dos repuestos pueden llamarse igual. */}
              <div className="text-sm">{r.nombre}{etiquetaTipoArticulo(r) ? <span className="text-gray-500"> {etiquetaTipoArticulo(r)}</span> : null}</div>
              {r.precio_venta != null ? (
                <div className="text-xs text-gray-400">Precio sugerido: {money(r.precio_venta)}</div>
              ) : null}
            </button>
          ))
        ) : (
          <div className="px-2 py-1 text-xs text-gray-400">Sin resultados</div>
        )}
        {canCreateFromRepList ? (
          <button
            type="button"
            role="option"
            aria-selected={repHighlight === repOptions.length}
            className={`sticky bottom-0 w-full border-t bg-white px-2 py-2 text-left text-sm font-medium text-blue-700 hover:bg-blue-50 ${repHighlight === repOptions.length ? "bg-blue-50" : ""}`}
            ref={(el) => { repItemRefs.current[repOptions.length] = el; }}
            tabIndex={-1}
            onMouseDown={(e) => e.preventDefault()}
            onClick={openRepuestoCreate}
          >
            + Crear repuesto
          </button>
        ) : null}
      </div>
    );
  }

  useEffect(() => {
    if (!repListOpen) return;
    if (!repOptionCount) {
      setRepHighlight(0);
      return;
    }
    if (repHighlight < 0 || repHighlight >= repOptionCount) {
      setRepHighlight(0);
    }
  }, [repListOpen, repOptionCount, repHighlight]);

  useEffect(() => {
    if (!repListOpen || !repOptionCount) return;
    const listEl = repListRef.current;
    const el = repItemRefs.current[repHighlight];
    if (!listEl || !el) return;
    const itemTop = el.offsetTop;
    const itemBottom = itemTop + el.offsetHeight;
    const viewTop = listEl.scrollTop;
    const viewBottom = viewTop + listEl.clientHeight;
    if (itemTop < viewTop) {
      listEl.scrollTop = itemTop;
      return;
    }
    if (itemBottom > viewBottom) {
      listEl.scrollTop = itemBottom - listEl.clientHeight;
    }
  }, [repListOpen, repHighlight, repOptionCount]);

  useEffect(() => {
    if (!repListOpen) return;
    const handlePointerDown = (ev) => {
      const listEl = repListRef.current;
      const anchorEl = repAnchorRef.current;
      const target = ev.target;
      if (listEl && listEl.contains(target)) return;
      if (anchorEl && anchorEl.contains(target)) return;
      closeRepList();
    };
    const handleFocusIn = (ev) => {
      const listEl = repListRef.current;
      const anchorEl = repAnchorRef.current;
      const target = ev.target;
      if (listEl && listEl.contains(target)) return;
      if (anchorEl && anchorEl.contains(target)) return;
      closeRepList();
    };
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("touchstart", handlePointerDown);
    document.addEventListener("focusin", handleFocusIn);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("touchstart", handlePointerDown);
      document.removeEventListener("focusin", handleFocusIn);
    };
  }, [repListOpen]);

  async function emitirPresupuesto() {
    try {
      setEmitiendo(true);
      await flushItemDrafts();
      const r = await postQuoteEmitir(id, {
        technical_revision: quote?.technical?.technical_revision,
        autorizado_por: autorizadoPor,
        forma_pago: formaPago,
        plazo_entrega_txt: plazoEntregaTxt,
        garantia_txt: garantiaTxt,
        mant_oferta_txt: mantOfertaTxt,
      });
      setSelectedQuoteId(null);
      setQuote(r);
      if (typeof refreshIngreso === "function") await refreshIngreso();
      if (r?.pdf_url) await abrirPdf(r.quote_id);
    } catch (e) {
      setQErr(e?.message || `No se pudo emitir la ${tituloDoc}`);
    } finally {
      setEmitiendo(false);
    }
  }

  async function confirmarAnulacion(payload) {
    try {
      setAnulando(true);
      setAnularModalError("");
      setQErr("");
      setQuoteNotice("");
      setQuoteWarning("");
      await flushItemDrafts();
      const r = await postQuoteAnular(id, payload);
      setSelectedQuoteId(null);
      setQuote(r);
      setAnularModalOpen(false);
      const aviso = avisoCobranzasMessage(r?.aviso_cobranzas);
      if (aviso?.tone === "warning") setQuoteWarning(aviso.text);
      else if (aviso) setQuoteNotice(aviso.text);
      if (typeof refreshIngreso === "function") await refreshIngreso();
    } catch (e) {
      setAnularModalError(e?.message || `No se pudo anular la ${tituloDoc}`);
    } finally {
      setAnulando(false);
    }
  }

  async function confirmarRechazoPresupuesto(payload) {
    try {
      setRechazando(true);
      setRejectModalError("");
      setQErr("");
      await flushItemDrafts();
      const r = await postQuoteRechazar(id, payload);
      setSelectedQuoteId(null);
      setQuote(r);
      setRejectModalOpen(false);
      if (typeof refreshIngreso === "function") await refreshIngreso();
    } catch (e) {
      setRejectModalError(e?.message || `No se pudo rechazar la ${tituloDoc}`);
    } finally {
      setRechazando(false);
    }
  }

  async function revertirRechazo() {
    const vuelve = isCotizacion ? "La cotización vuelve a quedar emitida para aprobarla" : "El presupuesto vuelve a quedar emitido para aprobarlo";
    if (!confirm(`¿Revertir el rechazo? ${vuelve} y se quita el cobro de la revisión.`)) return;
    try {
      setCreandoVersion(true);
      setQErr("");
      const r = await postQuoteRevertirRechazo(id);
      setSelectedQuoteId(null);
      setQuote(r);
      if (typeof refreshIngreso === "function") await refreshIngreso();
    } catch (e) {
      setQErr(e?.message || "No se pudo revertir el rechazo");
    } finally {
      setCreandoVersion(false);
    }
  }

  async function crearNuevaVersion() {
    try {
      setCreandoVersion(true);
      setQErr("");
      await flushItemDrafts();
      const r = await postQuoteNuevaVersion(id);
      setSelectedQuoteId(null);
      setQuote(r);
      if (typeof refreshIngreso === "function") await refreshIngreso();
    } catch (e) {
      setQErr(e?.message || `No se pudo crear una nueva versión de la ${tituloDoc}`);
    } finally {
      setCreandoVersion(false);
    }
  }

  async function aprobarPresupuesto() {
    try {
      setAprobando(true);
      setQErr("");
      setQuoteNotice("");
      setQuoteWarning("");
      await flushItemDrafts();
      const r = await postQuoteAprobar(id);
      setSelectedQuoteId(null);
      setQuote(r);
      const ing = typeof refreshIngreso === "function" ? await refreshIngreso({ strong: 1 }) : null;
      const currentData = ing || data;
      const estadoNow = (currentData?.estado || "").toLowerCase();
      if (RELEASE_AFTER_APPROVAL_STATES.has(estadoNow)) {
        // Mismo corte que "No aplica": el equipo propio no se libera, vuelve a la
        // estantería de alquiler (o a VAL, si es la devolución de una demo).
        if (!offersReleaseOrderOnApproval(currentData)) {
          setQuoteNotice(
            isDemoReturn(currentData) && !isMgOwned(currentData)
              ? "Devolución de demo: se aprobó el presupuesto. El equipo es de MG BIO y no se libera: vuelve al depósito VAL para una demo nueva o para la venta."
              : "Equipo propio: se aprobó el presupuesto. Los equipos de MG BIO no se liberan: vuelven a la Estantería de Alquiler."
          );
        } else {
          onOpenReleaseModal?.({ ...currentData, presupuesto_estado: "aprobado" });
        }
      }
    } catch (e) {
      setQErr(e?.message || `No se pudo aprobar la ${tituloDoc}`);
    } finally {
      setAprobando(false);
    }
  }

  async function marcarNoAplica() {
    try {
      setQErr("");
      setQuoteNotice("");
      setQuoteWarning("");
      setEmitiendo(true);
      await flushItemDrafts();
      const r = await postQuoteNoAplica(id);
      setSelectedQuoteId(null);
      setQuote(r);
      const ing = typeof refreshIngreso === "function" ? await refreshIngreso({ strong: 1 }) : null;
      const currentData = ing || data;
      const estadoNow = (currentData?.estado || "").toLowerCase();
      if (RELEASE_AFTER_APPROVAL_STATES.has(estadoNow)) {
        if (!offersReleaseOrderOnApproval(currentData)) {
          const estadoTxt = estadoNow === "controlado_sin_defecto" ? "controlado sin defecto" : "reparado";
          setQuoteNotice(
            isDemoReturn(currentData) && !isMgOwned(currentData)
              ? `Devolución de demo ${estadoTxt}: se marcó presupuesto 'No aplica'. El equipo es de MG BIO y no se libera: vuelve al depósito VAL para una demo nueva o para la venta.`
              : `Equipo propio ${estadoTxt}: se marcó presupuesto 'No aplica' y el equipo pasó a Estantería de Alquiler disponible para alquiler.`
          );
        } else {
          onOpenReleaseModal?.({ ...currentData, presupuesto_estado: "no_aplica" });
        }
      }
    } catch (e) {
      setQErr(e?.message || "No se pudo marcar 'No aplica'");
    } finally {
      setEmitiendo(false);
    }
  }

  async function quitarNoAplica() {
    try {
      setQErr("");
      setEmitiendo(true);
      const r = await postQuoteQuitarNoAplica(id);
      setSelectedQuoteId(null);
      setQuote(r);
      if (typeof refreshIngreso === "function") await refreshIngreso();
    } catch (e) {
      setQErr(e?.message || "No se pudo quitar 'No aplica'");
    } finally {
      setEmitiendo(false);
    }
  }

  async function addRepuesto() {
    const qty = parseOptionalNumber(nuevoRep.qty);
    const costoRaw = nuevoRep.costo_u_neto;
    const costo = (costoRaw == null || costoRaw === "") ? null : parseOptionalNumber(costoRaw);
    const multiplicadorRaw = getNuevoRepMultiplicadorValue();
    const multiplicador = multiplicadorRaw === "" ? null : parseOptionalNumber(multiplicadorRaw);
    const puRaw = nuevoRep.precio_u;
    const puAuto = calcPrecioDesdeCosto(costo, multiplicador);
    const pu = (puRaw == null || puRaw === "") ? puAuto : parseOptionalNumber(puRaw);
    if (!nuevoRep.descripcion.trim()) { setQErr("Descripción requerida"); return; }
    if (esPorLargo(nuevoRep.unidad_medida) && !(qty > 0)) { setQErr("Indicá el largo en cm."); return; }
    if (qty == null || Number.isNaN(qty)) { setQErr("Cantidad inválida"); return; }
    if (pu != null && (Number.isNaN(pu) || pu < 0)) { setQErr("Precio inválido"); return; }
    if (multiplicador != null && (Number.isNaN(multiplicador) || multiplicador < 0)) { setQErr("Multiplicador inv\u00e1lido"); return; }
    if (costo != null && (Number.isNaN(costo) || costo < 0)) { setQErr("Costo inv\u00e1lido"); return; }
    const repCodigo = normalizeRepuestoCodigo(nuevoRep.repuesto_codigo || "");
    const payload = {
      tipo: "repuesto",
      repuesto_id: nuevoRep.repuesto_id ? Number(nuevoRep.repuesto_id) : null,
      repuesto_codigo: repCodigo || null,
      descripcion: nuevoRep.descripcion.trim(),
      qty, precio_u: pu,
      stock_deposito: nuevoRep.stock_deposito || "VAL",
      stock_partida: nuevoRep.stock_partida || null,
    };
    if (costo != null) payload.costo_u_neto = costo;
    try {
      setQErr("");
      await queueQuoteWrite(async () => setQuote(await postQuoteItem(id, payload)));
      setNuevoRep({ repuesto_id: "", repuesto_codigo: "", descripcion: "", qty: "1", unidad_medida: "unidad", stock_deposito: "VAL", stock_partida: "", costo_u_neto: "", multiplicador: null, precio_u: "" });
    } catch (e) {
      setQErr(e?.message || "No se pudo agregar el artículo");
    }
  }

  async function handleRemoveItem(it) {
    if (!confirm("Eliminar renglón?")) return;
    try {
      await queueQuoteWrite(async () => setQuote(await deleteQuoteItem(id, it.id)));
      clearItemDraft(it.id);
    } catch (e) {
      setQErr(e?.message || "No se pudo eliminar el renglón");
    }
  }
  async function saveManoObra() {
    const mo = parseOptionalNumber(manoObraStr);
    if (mo == null || Number.isNaN(mo) || mo < 0) { setQErr("Mano de obra inválida"); return; }
    await queueQuoteWrite(async () => {
      const updated = await patchQuoteResumen(id, { mano_obra: mo });
      setQuote(updated);
      setManoObraStr(String(updated?.mano_obra ?? mo));
    });
  }

  const versions = quote?.versions || [];
  const activeVersion = versions.find((version) => Number(version.quote_id) === Number(activeQuoteId)) || null;
  const porTrabajos = quote?.technical?.labor_snapshot?.modo_cobro === "trabajos";
  const technicalProps = {
    ingresoId: id, quote, editable: !isReadOnlyQuote, money, onUpdated: setQuote, onError: setQErr,
    onVersion: crearNuevaVersion, canCreateVersion: canManagePresupuesto && Boolean(quote?.is_current),
  };

  return (
    <div className="rounded border bg-slate-50 p-4">
      {quote ? (
        <>
          {/* Estado de la versión que se está mirando y selector de versiones. */}
          <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">{quoteStatusLabel(quoteEstado, tituloDocCap)}</h2>
              <p className="text-sm text-slate-600">
                {[`Versión ${quote.version_num || 1}`, quote.is_current ? "vigente" : "histórica", quoteDateLabel(activeVersion || quote)].join(" · ")}
              </p>
            </div>
            {versions.length > 1 ? (
              <div className="flex flex-wrap gap-1" role="group" aria-label="Versiones">
                {versions.map((version) => {
                  const versionQuoteId = Number(version.quote_id) || null;
                  const selected = Number(activeQuoteId) === Number(versionQuoteId);
                  return (
                    <button
                      key={versionQuoteId ?? version.version_num}
                      type="button"
                      aria-pressed={selected}
                      title={`${quoteDateLabel(version)} · ${money(version.total || 0)}`}
                      onClick={() => setSelectedQuoteId(versionQuoteId && versionQuoteId === Number(currentQuoteId) ? null : versionQuoteId)}
                      className={`rounded-full border px-3 py-1 text-sm ${selected ? "border-blue-600 bg-blue-600 text-white" : "border-slate-300 bg-white text-slate-700 hover:border-slate-400"}`}
                    >
                      {`V${version.version_num} · ${quoteStatusLabel(version.estado, tituloDocCap).replace(`${tituloDocCap} `, "")}${version.is_current ? " · vigente" : ""}`}
                    </button>
                  );
                })}
              </div>
            ) : null}
          </div>

          {!quote.is_current && (
            <div className="mb-3 text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded p-2">
              Estás viendo una versión histórica en solo lectura.
            </div>
          )}
          {quote.estado === "rechazado" && quote.rechazo_comentario && (
            <div className="mb-3 text-sm text-amber-900 bg-amber-50 border border-amber-200 rounded p-2 whitespace-pre-wrap">
              <span className="font-medium">Motivo del rechazo:</span> {quote.rechazo_comentario}
            </div>
          )}
          {quote.estado === "anulado" && quote.anulacion_motivo && (
            <div className="mb-3 text-sm text-red-900 bg-red-50 border border-red-200 rounded p-2 whitespace-pre-wrap">
              <span className="font-medium">Motivo de la anulación:</span> {quote.anulacion_motivo}
              {quote.anulado_por_nombre || quote.fecha_anulado ? (
                <div className="text-xs text-red-700 mt-1">
                  {[quote.anulado_por_nombre, quote.fecha_anulado ? formatDateTimeHelper(quote.fecha_anulado) : ""].filter(Boolean).join(" - ")}
                </div>
              ) : null}
            </div>
          )}
          {isAprobado && (
            <div className="mb-3 text-sm text-emerald-700">{`${tituloDocCap} aprobada - los ítems y valores ya no son editables.`}</div>
          )}

          <GarantiaNotice data={data} />

          <Section title={quote.technical ? "Diagnóstico y avance del técnico" : "Diagnóstico y trabajos"}>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div>
                <div className="text-sm text-gray-600">Diagnóstico</div>
                <div className="whitespace-pre-wrap">{(quote.technical?.technical_snapshot?.diagnostico ?? data?.descripcion_problema) || "-"}</div>
                {quote.technical && data?.trabajos_realizados?.trim() && (
                  <details className="mt-3 text-sm">
                    <summary className="cursor-pointer text-gray-600">Trabajos registrados anteriormente</summary>
                    <div className="mt-2 whitespace-pre-wrap">{data.trabajos_realizados}</div>
                  </details>
                )}
              </div>
              {quote.technical && <div className="min-w-0"><TechnicalQuoteReview part="avance" {...technicalProps} /></div>}
              {!quote.technical && <div>
                <div className="text-sm text-gray-600">Trabajos realizados</div>
                <div className="whitespace-pre-wrap">{(data?.trabajos_realizados || "-")}</div>
              </div>}
            </div>
          </Section>

          <Section
            title="Repuestos"
            actions={canCreateRepuesto && !isReadOnlyQuote ? (
              <button type="button" className="rounded border border-blue-600 px-3 py-1 text-sm text-blue-700 hover:bg-blue-50" onClick={openRepuestoCreate}>
                + Crear repuesto
              </button>
            ) : null}
          >
            <p className="mb-3 text-xs text-slate-600" role="status">
              {savingItems > 0 ? "Guardando cambios y actualizando reservas…" : "Reservan stock hasta que se aprueba, y al aprobar se registra el consumo. El disponible no cuenta la reserva de esta versión."}
            </p>
            {quote.stock_advertencias?.length > 0 ? (
              <div className="mb-3 rounded border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" role="status">
                <p className="mb-1 font-medium">Revisar stock de repuestos</p>
                <ul className="list-disc space-y-1 pl-5">{quote.stock_advertencias.map((warning) => <li key={warning}>{warning}</li>)}</ul>
              </div>
            ) : null}
            {quote.technical && <p className="text-sm text-slate-600 mb-2">{repairBonusActive
              ? "Reparación bonificada: el precio para el cliente es $0 y los costos de los repuestos se conservan para el análisis financiero."
              : "Los artículos y sus cantidades se cambian desde Diagnóstico y Reparación. Acá se revisan costos y precios."}</p>}
            {qLoading ? <div className="py-2">Cargando...</div> : (
              <table className="min-w-full text-sm mb-3">
                <thead>
                  <tr className="text-left">
                    <th className="p-2 w-32">Código</th>
                    <th className="p-2">Descripción</th>
                    <th className="p-2 w-24">Cantidad</th>
                    <th className="p-2 w-44">Stock y depósito</th>
                    {canSeeCosts ? <th className="p-2 w-32">Costo unit.</th> : null}
                    {canSeeCosts ? <th className="p-2 w-28">Multip.</th> : null}
                    <th className="p-2 w-36">Precio unit.</th>
                    <th className="p-2 w-36 text-right">Precio total</th>
                    <th className="p-2 w-20"></th>
                  </tr>
                </thead>
                <tbody>
                  {quote.items
                    .filter((it) => it.tipo === "repuesto")
                    .map((it) => (
                      <tr key={it.id} className="border-t">
                        <td className="p-2">
                          <div className="relative">
                            <input
                              className="border rounded p-1 w-28"
                              value={getItemValue(it, "repuesto_codigo")}
                              onFocus={(e) => openRepList(`code-${it.id}`, getItemValue(it, "repuesto_codigo"), e.currentTarget)}
                              onKeyDown={(e) => {
                                handleRepKeyDown(e, `code-${it.id}`, (rep) => selectRepuestoForItem(it, rep), e.currentTarget.value);
                                if (e.key === "Enter" && (!repListOpen || repActiveKey !== `code-${it.id}` || !repOptions.length)) {
                                  e.preventDefault();
                                  void commitItemDraft(it);
                                }
                              }}
                              onChange={(e) => {
                                const raw = e.target.value;
                                openRepList(`code-${it.id}`, raw, e.currentTarget);
                                updateItemDraft(it.id, { repuesto_codigo: raw });
                              }}
                              onBlur={() => { void commitItemDraft(it); }}
                              disabled={isReadOnlyQuote || Boolean(quote.technical)}
                            />
                            {repListOpen && repActiveKey === `code-${it.id}` ? (
                              <RepuestosList onPick={(rep) => selectRepuestoForItem(it, rep)} />
                            ) : null}
                          </div>
                        </td>
                        <td className="p-2">
                          <div className="relative">
                            <input
                              className="border rounded p-1 w-full"
                              value={getItemValue(it, "descripcion")}
                              onFocus={(e) => openRepList(`desc-${it.id}`, getItemValue(it, "descripcion"), e.currentTarget)}
                              onKeyDown={(e) => {
                                handleRepKeyDown(e, `desc-${it.id}`, (rep) => selectRepuestoForItem(it, rep), e.currentTarget.value);
                                if (e.key === "Enter" && (!repListOpen || repActiveKey !== `desc-${it.id}` || !repOptions.length)) {
                                  e.preventDefault();
                                  void commitItemDraft(it);
                                }
                              }}
                              onChange={(e) => {
                                const raw = e.target.value;
                                openRepList(`desc-${it.id}`, raw, e.currentTarget);
                                updateItemDraft(it.id, { descripcion: raw });
                              }}
                              onBlur={() => { void commitItemDraft(it); }}
                              disabled={isReadOnlyQuote || Boolean(quote.technical)}
                            />
                            {repListOpen && repActiveKey === `desc-${it.id}` ? (
                              <RepuestosList onPick={(rep) => selectRepuestoForItem(it, rep)} />
                            ) : null}
                          </div>
                        </td>
                        <td className="p-2">
                          <QuantityInput
                            unidad={it.unidad_medida}
                            value={getItemValue(it, "qty")}
                            onChange={(value) => updateItemDraft(it.id, { qty: value })}
                            onBlur={() => { void commitItemDraft(it); }}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                void commitItemDraft(it);
                              }
                            }}
                            disabled={isReadOnlyQuote || Boolean(quote.technical)}
                          />
                        </td>
                        <td className="p-2 w-44 align-top">
                          <StockAssignment item={it} deposito={getItemValue(it, "stock_deposito") || "VAL"} partida={getItemValue(it, "stock_partida")} disabled={isReadOnlyQuote}
                            onDepositChange={(event) => { updateItemDraft(it.id, { stock_deposito: event.target.value, stock_partida: "" }); void commitItemDraft(it); }}
                            onPartidaChange={(event) => updateItemDraft(it.id, { stock_partida: event.target.value })}
                            onBlur={() => { void commitItemDraft(it); }} />
                        </td>
                        {canSeeCosts ? (
                          <td className="p-2">
                            <input
                              type="number"
                              step="0.01"
                              className="border rounded p-1 w-32 text-right"
                              placeholder="0.00"
                              value={getItemValue(it, "costo_u_neto")}
                              onChange={(e) => handleItemCostoChange(it, e.target.value)}
                              onBlur={() => { void commitItemDraft(it); }}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") {
                                  e.preventDefault();
                                  void commitItemDraft(it);
                                }
                              }}
                              disabled={isReadOnlyQuote}
                            />
                            {!isReadOnlyQuote && (it.repuesto_id || it.repuesto_codigo) ? (
                              <button
                                type="button"
                                className="block mt-1 text-xs text-blue-600 hover:underline"
                                title="Vuelve a tomar el costo que tiene hoy el repuesto en el catálogo y recalcula el precio."
                                onClick={() => { void refreshItemCostFromCatalog(it); }}
                              >
                                Usar costo actual
                              </button>
                            ) : null}
                          </td>
                        ) : null}
                        {canSeeCosts ? (
                          <td className="p-2">
                            <input
                              type="number"
                              step="0.0001"
                              className="border rounded p-1 w-24 text-right"
                              placeholder="1.0000"
                              value={getItemMultiplicadorValue(it)}
                              onChange={(e) => handleItemMultiplicadorChange(it, e.target.value)}
                              onBlur={() => { void commitItemDraft(it); }}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") {
                                  e.preventDefault();
                                  void commitItemDraft(it);
                                }
                              }}
                              disabled={isReadOnlyQuote}
                            />
                          </td>
                        ) : null}
                        <td className="p-2">
                          <input
                            type="number"
                            step="0.01"
                            className="border rounded p-1 w-32 text-right"
                            value={repairBonusActive ? "0" : getItemValue(it, "precio_u")}
                            onChange={(e) => handleItemPrecioChange(it, e.target.value)}
                            onBlur={() => { void commitItemDraft(it); }}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                void commitItemDraft(it);
                              }
                            }}
                            disabled={isReadOnlyQuote || repairBonusActive}
                          />
                          {simboloStock(it.unidad_medida) ? <div className="text-xs text-slate-500">por {simboloStock(it.unidad_medida)}</div> : null}
                        </td>
                        <td className="p-2 text-right">{money(it.subtotal)}</td>
                        <td className="p-2">
                          {!quote.technical && <button className="text-red-600 hover:underline disabled:opacity-50" onClick={() => handleRemoveItem(it)} type="button" disabled={isReadOnlyQuote}>
                            borrar
                          </button>}
                        </td>
                      </tr>
                    ))}

                  {!quote.technical && <tr className="border-t bg-gray-50">
                    <td className="p-2">
                      <div className="relative">
                        <input
                          className="border rounded p-1 w-28"
                          placeholder="Código"
                          value={nuevoRep.repuesto_codigo}
                          onFocus={(e) => openRepList("code-new", nuevoRep.repuesto_codigo || "", e.currentTarget)}
                          onKeyDown={(e) => handleRepKeyDown(e, "code-new", selectRepuestoForNew, e.currentTarget.value)}
                          onChange={(e) => {
                            const raw = e.target.value;
                            const code = normalizeRepuestoCodigo(raw);
                            openRepList("code-new", raw, e.currentTarget);
                            const found = findRepuestoByCode(code);
                            setNuevoRep((s) => ({
                              ...s,
                              repuesto_codigo: code,
                              repuesto_id: found?.id ? String(found.id) : "",
                              descripcion: found?.nombre ? found.nombre : s.descripcion,
                              unidad_medida: found ? found.unidad_medida || "unidad" : s.unidad_medida,
                              qty: found && esPorLargo(found.unidad_medida) ? "" : (s.qty === "" ? "1" : s.qty),
                              costo_u_neto: found?.costo_ars != null ? String(found.costo_ars) : s.costo_u_neto,
                              multiplicador: null,
                              precio_u: found?.precio_venta != null ? String(found.precio_venta) : s.precio_u,
                            }));
                          }}
                          disabled={isReadOnlyQuote}
                        />
                        {repListOpen && repActiveKey === "code-new" ? (
                          <RepuestosList onPick={selectRepuestoForNew} />
                        ) : null}
                      </div>
                    </td>
                    <td className="p-2">
                      <div className="relative">
                        <input
                          className="border rounded p-1 w-full"
                          placeholder="Descripción del repuesto"
                          ref={newRepDescriptionRef}
                          value={nuevoRep.descripcion}
                          onFocus={(e) => openRepList("desc-new", nuevoRep.descripcion || "", e.currentTarget)}
                          onKeyDown={(e) => handleRepKeyDown(e, "desc-new", selectRepuestoForNew, e.currentTarget.value)}
                          onChange={(e) => {
                            const raw = e.target.value;
                            openRepList("desc-new", raw, e.currentTarget);
                            setNuevoRep((s) => ({ ...s, descripcion: raw }));
                          }}
                          disabled={isReadOnlyQuote}
                        />
                        {repListOpen && repActiveKey === "desc-new" ? (
                          <RepuestosList onPick={selectRepuestoForNew} />
                        ) : null}
                      </div>
                    </td>
                    <td className="p-2">
                      <QuantityInput unidad={nuevoRep.unidad_medida} value={nuevoRep.qty} onChange={(value) => setNuevoRep((s) => ({ ...s, qty: value }))} disabled={isReadOnlyQuote} />
                    </td>
                    <td className="p-2 w-44 align-top">
                      <StockAssignment item={nuevoRep} deposito={nuevoRep.stock_deposito || "VAL"} partida={nuevoRep.stock_partida} disabled={isReadOnlyQuote}
                        onDepositChange={(event) => setNuevoRep((value) => ({ ...value, stock_deposito: event.target.value, stock_partida: "" }))}
                        onPartidaChange={(event) => setNuevoRep((value) => ({ ...value, stock_partida: event.target.value }))} />
                    </td>
                    {canSeeCosts ? (
                      <td className="p-2">
                        <input
                          type="number"
                          step="0.01"
                          className="border rounded p-1 w-32 text-right"
                          placeholder="0.00"
                          value={nuevoRep.costo_u_neto}
                          onChange={(e) => handleNuevoRepCostoChange(e.target.value)}
                          disabled={isReadOnlyQuote}
                        />
                      </td>
                    ) : null}
                    {canSeeCosts ? (
                      <td className="p-2">
                        <input
                          type="number"
                          step="0.0001"
                          className="border rounded p-1 w-24 text-right"
                          placeholder="1.0000"
                          value={getNuevoRepMultiplicadorValue()}
                          onChange={(e) => handleNuevoRepMultiplicadorChange(e.target.value)}
                          disabled={isReadOnlyQuote}
                        />
                      </td>
                    ) : null}
                    <td className="p-2">
                      <input type="number" step="0.01" className="border rounded p-1 w-32 text-right" placeholder="0.00" value={nuevoRep.precio_u} onChange={(e) => handleNuevoRepPrecioChange(e.target.value)} disabled={isReadOnlyQuote} />
                    </td>
                    <td className="p-2 text-right"></td>
                    <td className="p-2">
                      <button className="bg-blue-600 text-white px-2 py-1 rounded" onClick={addRepuesto} type="button" disabled={isReadOnlyQuote}>
                        agregar
                      </button>
                    </td>
                  </tr>}
                </tbody>
              </table>
            )}
            {canSeeCosts ? (
              <div className="text-xs text-gray-500">
                {"Al cambiar el costo o el multiplicador se recalcula el precio; al editar el precio se ajusta el multiplicador, que debe quedar positivo."}
                {!quote.technical && " Para descuentos, cantidad negativa."}
              </div>
            ) : null}
          </Section>

          {quote.technical ? (quote.technical.labor_snapshot ? (
            <Section title="Mano de obra">
              <TechnicalQuoteReview part="cobro" {...technicalProps} />
            </Section>
          ) : null) : (
            <Section title="Mano de obra">
              <div className="flex items-end gap-3">
                <div>
                  <label className="block text-sm text-gray-600 mb-1">Importe sin IVA</label>
                  <input type="number" step="0.01" min="0" className="border rounded p-2 w-48 text-right" value={manoObraStr} onChange={(e) => setManoObraStr(e.target.value)} disabled={isReadOnlyQuote} />
                </div>
                <button className="bg-blue-600 text-white px-3 py-2 rounded" onClick={saveManoObra} type="button" disabled={isReadOnlyQuote}>
                  Guardar
                </button>
              </div>
            </Section>
          )}

          <Section title="Resumen">
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
              {[
                ["Repuestos", quote.tot_repuestos],
                // Por trabajos, el diagnóstico y limpieza de una orden sin falla viaja como mano de obra.
                [porTrabajos ? "Trabajos" : "Mano de obra", porTrabajos ? Number(quote.tot_trabajos || 0) + Number(quote.mano_obra || 0) : quote.mano_obra],
                ["Subtotal sin IVA", quote.subtotal],
                ["IVA 21%", quote.iva_21],
              ].map(([label, value]) => (
                <div key={label} className="rounded border border-slate-200 p-3">
                  <dt className="text-sm text-slate-600">{label}</dt>
                  <dd className="text-lg font-semibold">{money(value)}</dd>
                </div>
              ))}
              <div className="col-span-2 rounded border border-blue-200 bg-blue-50 p-3 sm:col-span-1">
                <dt className="text-sm text-blue-900">Total con IVA</dt>
                <dd className="text-xl font-bold text-blue-950">{money(quote.total)}</dd>
              </div>
            </dl>
          </Section>
        </>
      ) : qLoading ? (
        <div className="mb-4">Cargando...</div>
      ) : null}

      {/* Configuración general (tarifas, precios, catálogo y solicitudes de alta): al final y cerrada.
          El aviso de una solicitud abre la orden con ?solicitud_catalogo= y el panel se despliega solo. */}
      {canManagePresupuesto && <TechnicalCatalogAdmin onUpdated={async () => { await loadQuote(); await refreshIngreso?.(); }} />}

      {/* Barra de condiciones y acciones: queda flotando al pie de la pantalla mientras se recorre el presupuesto. */}
      <div className="z-20 -mx-4 -mb-4 mt-4 rounded-b border-t bg-white/95 px-4 py-3 shadow-[0_-4px_12px_rgba(15,23,42,0.08)] backdrop-blur md:sticky md:bottom-0">
        {qErr && (
          <div className="mb-3 flex items-start justify-between gap-3 rounded border p-2 border-red-300 bg-red-100 text-red-700">
            <span className="whitespace-pre-wrap">{qErr}</span>
            <button type="button" className="shrink-0 px-1 leading-none opacity-70 hover:opacity-100" onClick={() => setQErr("")} aria-label="Cerrar aviso">×</button>
          </div>
        )}
        {quoteNotice && (
          <div className="mb-3 flex items-start justify-between gap-3 rounded border p-2 border-emerald-300 bg-emerald-50 text-sm text-emerald-900">
            <span className="whitespace-pre-wrap">{quoteNotice}</span>
            <button type="button" className="shrink-0 px-1 leading-none opacity-70 hover:opacity-100" onClick={() => setQuoteNotice("")} aria-label="Cerrar aviso">×</button>
          </div>
        )}
        {quoteWarning && (
          <div className="mb-3 flex items-start justify-between gap-3 rounded border p-2 border-amber-300 bg-amber-50 text-sm text-amber-900" role="alert">
            <span className="whitespace-pre-wrap">{quoteWarning}</span>
            <button type="button" className="shrink-0 px-1 leading-none opacity-70 hover:opacity-100" onClick={() => setQuoteWarning("")} aria-label="Cerrar aviso">×</button>
          </div>
        )}
        {!isReadOnlyQuote && quote?.technical?.motivo_bloqueo && (
          <p role="alert" className="mb-2 text-sm text-red-800">{`Para emitir: ${quote.technical.motivo_bloqueo}`}</p>
        )}
        <div className="flex flex-wrap items-end gap-3">
          <label className="block">
            <div className="text-sm text-gray-600">Autorizado por</div>
            <input className="border rounded p-2" value={autorizadoPor} onChange={(e) => setAutorizadoPor(e.target.value)} disabled={isReadOnlyQuote} />
          </label>
          <label className="block">
            <div className="text-sm text-gray-600">Forma de pago</div>
            <input className="border rounded p-2" value={formaPago} onChange={(e) => setFormaPago(e.target.value)} disabled={isReadOnlyQuote} />
          </label>
          <label className="block">
            <div className="text-sm text-gray-600">Plazo de entrega</div>
            <input className="border rounded p-2" value={plazoEntregaTxt} onChange={(e) => setPlazoEntregaTxt(e.target.value)} disabled={isReadOnlyQuote} />
          </label>
          <label className="block">
            <div className="text-sm text-gray-600">Garantía</div>
            <input className="border rounded p-2" value={garantiaTxt} onChange={(e) => setGarantiaTxt(e.target.value)} disabled={isReadOnlyQuote} />
          </label>
          <label className="block">
            <div className="text-sm text-gray-600">Mant. de oferta</div>
            <input className="border rounded p-2" value={mantOfertaTxt} onChange={(e) => setMantOfertaTxt(e.target.value)} disabled={isReadOnlyQuote} />
          </label>
          {canManagePresupuesto && quote?.is_current && quoteEstado === "pendiente" && (
            <button className="bg-blue-600 text-white px-3 py-2 rounded disabled:opacity-60" onClick={emitirPresupuesto} disabled={emitiendo || Boolean(quote?.technical && (quote.technical.motivo_bloqueo || quote.technical.requiere_actualizacion || quote.technical.submitted_revision !== quote.technical.scope_revision))}>
              {emitiendo ? "Emitiendo..." : "Emitir presupuesto"}
            </button>
          )}
          {canOpenPdf && (
            <button className="underline text-blue-700" onClick={() => abrirPdf()} type="button">
              Ver/Descargar
            </button>
          )}
          {canManagePresupuesto && quote?.is_current && quoteEstado === "presupuestado" && (
            <button className="bg-emerald-600 text-white px-3 py-2 rounded disabled:opacity-60" onClick={aprobarPresupuesto} disabled={aprobando} type="button">
              {aprobando ? "Aprobando..." : "Aprobar"}
            </button>
          )}
          {canManagePresupuesto && quote?.is_current && canRejectQuote && (
            <button
              className="bg-amber-600 text-white px-3 py-2 rounded disabled:opacity-60"
              onClick={() => {
                setRejectModalError("");
                setRejectModalOpen(true);
              }}
              disabled={rechazando}
              type="button"
            >
              {rechazando ? "Rechazando..." : "Rechazar"}
            </button>
          )}
          {canManagePresupuesto && quote?.is_current && ["presupuestado", "aprobado"].includes(quoteEstado) && (
            <button
              className="bg-red-600 text-white px-3 py-2 rounded disabled:opacity-60"
              onClick={() => {
                setAnularModalError("");
                setAnularModalOpen(true);
              }}
              disabled={anulando}
              type="button"
            >
              {anulando ? "Anulando..." : "Anular"}
            </button>
          )}
          {canManagePresupuesto && quote?.is_current && quote?.can_revert_rejection && (
            <button className="bg-amber-600 text-white px-3 py-2 rounded disabled:opacity-60" onClick={revertirRechazo} disabled={creandoVersion} type="button">
              {creandoVersion ? "Revirtiendo..." : "Revertir rechazo"}
            </button>
          )}
          {canManagePresupuesto && !quote?.technical && quote?.is_current && quote?.can_create_new_version && (
            <button className="bg-slate-700 text-white px-3 py-2 rounded disabled:opacity-60" onClick={crearNuevaVersion} disabled={creandoVersion} type="button">
              {creandoVersion ? "Creando..." : "Nueva versión"}
            </button>
          )}
          {canManagePresupuesto && quote?.is_current && quoteEstado === "pendiente" && (
            <button className="bg-neutral-600 text-white px-3 py-2 rounded disabled:opacity-60" onClick={marcarNoAplica} disabled={emitiendo} type="button">
              {emitiendo ? "Marcando..." : "No aplica"}
            </button>
          )}
          {canManagePresupuesto && quote?.is_current && quoteEstado === "no_aplica" && (
            <button className="bg-neutral-500 text-white px-3 py-2 rounded disabled:opacity-60" onClick={quitarNoAplica} disabled={emitiendo} type="button">
              {emitiendo ? "Marcando..." : "Quitar 'No aplica'"}
            </button>
          )}
          {quote ? (
            <div className="ml-auto text-right">
              <div className="text-xs text-slate-500">Total con IVA</div>
              <div className="text-lg font-bold text-slate-900">{money(quote.total)}</div>
            </div>
          ) : null}
        </div>
      </div>

      {repuestoCreateContext && repuestoCreateContext.ingresoId === id && canCreateRepuesto && !isReadOnlyQuote ? (
        <RepuestoCreateModal
          canManage={canManageRepuestos}
          canEditCost={canEditRepuestoCost}
          initialName={repuestoCreateContext.initialName}
          onCreated={handleRepuestoCreated}
          onClose={closeRepuestoCreate}
        />
      ) : null}

      <RejectedBudgetChargeModal
        open={rejectModalOpen}
        title={`Rechazar ${tituloDoc}`}
        confirmLabel={`Confirmar rechazo de ${tituloDoc}`}
        saving={rechazando}
        error={rejectModalError}
        money={money}
        initialComment={quote?.rechazo_comentario || ""}
        initialCharge={data?.presupuesto_rechazado_cobro_neto ?? ""}
        quoteSummary={currentRejectReference}
        referenceTitle={`${tituloDocCap} a rechazar`}
        onClose={() => {
          if (rechazando) return;
          setRejectModalOpen(false);
          setRejectModalError("");
        }}
        onConfirm={confirmarRechazoPresupuesto}
      />
      <AnularPresupuestoModal
        open={anularModalOpen}
        tituloDoc={tituloDoc}
        aprobado={isAprobado}
        versionNum={quote?.version_num}
        total={quote ? money(quote.total || 0) : ""}
        saving={anulando}
        error={anularModalError}
        onClose={() => {
          if (anulando) return;
          setAnularModalOpen(false);
          setAnularModalError("");
        }}
        onConfirm={confirmarAnulacion}
      />
    </div>
  );
}

