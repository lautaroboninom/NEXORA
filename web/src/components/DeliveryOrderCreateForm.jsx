import { useEffect, useMemo, useRef, useState } from "react";
import {
  bejermanLookupErrorMessage,
  getClientesBasico,
  getDeliveryOrderBejermanArticleStock,
  getDeliveryOrderBejermanArticles,
  getDeliveryOrderBejermanDeposits,
  getDeliveryOrderRentalAvailableEquipment,
  patchDeliveryOrder,
  postDeliveryOrder,
} from "../lib/api";
import { useAuth } from "../context/AuthContext";
import {
  DELIVERY_ORDER_STOCK_LOTS_LIMIT,
  deliveryOrderAppendRentalEquipment,
  deliveryOrderDefaultDeposit,
  deliveryOrderFindStockLot,
  deliveryOrderItemCanOmitPartida,
  deliveryOrderItemRequiresPartida,
  deliveryOrderPartidaIsFixedEquipment,
  deliveryOrderRentalEquipmentKey,
  deliveryOrderRentalLotBlockReason,
  deliveryOrderSelectedRentalKeys,
  deliveryOrderSplitRentalLots,
  deliveryOrderUsedPartidaKeys,
  activeReceivedDevices,
  isSwapOrder,
} from "../lib/delivery-orders";
import { applyPartidasMasivas } from "../lib/partidas-masivas.js";
import DeliveryOrderPartidasMasivas from "./DeliveryOrderPartidasMasivas.jsx";
import DeliveryOrderSwapDevices from "./DeliveryOrderSwapDevices.jsx";

const BEJERMAN_COMPANIES = [
  { key: "SEPID", label: "SEPID" },
  { key: "MGBIO", label: "MG BIO" },
];
const SELLERS = [
  { code: "ADM", name: "Administración", label: "ADM Administración" },
  { code: "EZE", name: "Ezequiel Merino", label: "EZE Ezequiel Merino" },
  { code: "MAX", name: "Maximiliano Pereletegui", label: "MAX Maximiliano Pereletegui" },
  { code: "MER", name: "Mercado Libre", label: "MER Mercado Libre" },
  { code: "TOM", name: "Tomas Perez Avila", label: "TOM Tomas Perez Avila" },
];
const RENTAL_SELLER_CODE = "ADM";
// El backend resuelve la búsqueda contra el catálogo completo de Bejerman (el SDK
// no filtra del lado del servidor), así que disparar en cada tecla multiplica esa
// descarga por la cantidad de caracteres tipeados.
const ARTICLE_SEARCH_DEBOUNCE_MS = 350;
const ARTICLE_SEARCH_MIN_CHARS = 2;
// El atajo de equipos de alquiler cruza los candidatos locales contra el stock y
// las partidas de Bejerman, así que vale el mismo debounce que el buscador de
// artículos: sin él cada tecla dispara ese cruce entero de nuevo.
const RENTAL_SEARCH_DEBOUNCE_MS = 350;
const REMITO_PROFILE_BY_TYPE = {
  sale: "RT / MC / VAL",
  swap: "RT / MC / VAL",
  rental: "RTA / ALQ / STL",
  demo: "RTN / DEMO / VAL",
  service_release: "RSS / REP / STC",
};
const QUANTITY_TOLERANCE = 0.0001;
const FALLBACK_DEPOSITS = [
  { code: "VAL", label: "VAL" },
  { code: "STL", label: "STL" },
  { code: "STC", label: "STC" },
];
const PLANNING_STATUS_LABELS = {
  pendiente_stock: "Pendiente de stock",
  pendiente_armado: "Pendiente de armado",
};
const PLANNING_STATUSES = new Set(Object.keys(PLANNING_STATUS_LABELS));

const emptyPartida = (assignedQuantity = "1", stockDepositCode = "") => ({
  ingresoId: "",
  deviceId: "",
  partida: "",
  assignedQuantity,
  partidaExpirationDate: "",
  stockDepositCode,
  stockAvailableQuantity: "",
  stockCheckedAt: "",
});

const normalizePriceCurrency = (value, fallback = "ARS") => (
  String(value ?? "").trim().toUpperCase() === "USD" ? "USD" : fallback === "USD" ? "USD" : "ARS"
);

const emptyItem = (priceCurrency = "ARS") => ({
  id: "",
  ingresoId: "",
  deviceId: "",
  quantity: "1",
  articleCode: "",
  articleName: "",
  description: "",
  remitoArticleLegend: "",
  unitPrice: "",
  priceCurrency: normalizePriceCurrency(priceCurrency),
  discountPercent: "",
  partida: "",
  partidaExpirationDate: "",
  stockDepositCode: "",
  stockAvailableQuantity: "",
  stockCheckedAt: "",
  articleRequiresPartida: null,
  partidas: [emptyPartida()],
});

const initialForm = (defaultSellerCode = "") => {
  const seller = sellerByCode(defaultSellerCode);
  return {
    customerId: "",
    customerName: "",
    customerSearch: "",
    deliveryType: "sale",
    remitoGeneralLegend: "",
    status: "pendiente_armado",
    priority: "normal",
    sellerCode: seller.code,
    sellerName: seller.label,
    orderDate: new Date().toISOString().slice(0, 10),
    companyKey: "SEPID",
    operationCompanyLabel: "",
    priceCurrency: "ARS",
    commercialExchangeRate: "",
    commercialCondition: "",
    rawPedido: "",
    items: [emptyItem("ARS")],
    // Cambio de equipos: OS del cliente que se reciben en parte de pago.
    receivedDevices: [],
  };
};

// Lo que llega desde la OS ("Crear orden de cambio con esta OS"): cliente, empresa y la OS.
function formFromPrefill(prefill, defaultSellerCode = "") {
  const base = initialForm(defaultSellerCode);
  if (!prefill) return base;
  const customerName = clean(prefill.customerName);
  return {
    ...base,
    deliveryType: clean(prefill.deliveryType) || base.deliveryType,
    customerId: prefill.customerId ? String(prefill.customerId) : "",
    customerName,
    customerSearch: customerName,
    companyKey: normalizeCompanyKey(prefill.companyKey || base.companyKey),
    receivedDevices: Array.isArray(prefill.receivedDevices) ? prefill.receivedDevices : [],
  };
}

function receivedDeviceForForm(device) {
  return {
    id: clean(device?.id),
    ingresoId: device?.ingresoId,
    destino: clean(device?.destino),
    numeroInternoMg: clean(device?.numeroInternoMg),
    osLabel: clean(device?.osLabel),
    equipmentLabel: clean(device?.equipmentLabel),
    equipmentSerial: clean(device?.equipmentSerial),
    equipmentInternalNumber: clean(device?.equipmentInternalNumber),
    status: clean(device?.status),
    applyError: clean(device?.applyError),
    sortOrder: device?.sortOrder ?? 0,
  };
}

const customerDisplayMeta = (customer) =>
  [
    customer.alias_interno ? `Alias ${customer.alias_interno}` : "",
    `Código ${customer.cod_empresa || "-"}`,
    customer.cuit ? `CUIT ${customer.cuit}` : "",
  ].filter(Boolean).join(" · ");

const clean = (value) => String(value ?? "").trim();

function partidaInputKey(itemIndex, partidaIndex) {
  return `${itemIndex}:${partidaIndex}`;
}

function partidaMatchKey(value) {
  return clean(value).toLowerCase();
}

function formatServiceOrderReference(value) {
  const raw = clean(value);
  if (!raw) return "";
  const number = Number.parseInt(raw, 10);
  return Number.isFinite(number) ? `OS-${String(number).padStart(5, "0")}` : `OS-${raw}`;
}

function companyKeyForLabel(value) {
  const marker = clean(value).replace(/[-_\s]/g, "").toUpperCase();
  if (["MG", "MGB", "MGBI", "MGBIO", "MGBIOSA", "PORMG"].includes(marker) || marker.includes("MGBIO")) return "MGBIO";
  return "SEPID";
}

function normalizeCompanyKey(value) {
  const key = clean(value).toUpperCase();
  return BEJERMAN_COMPANIES.some((company) => company.key === key) ? key : "SEPID";
}

function normalizeSellerCode(value) {
  return clean(value).toUpperCase().slice(0, 4);
}

function sellerByCode(value) {
  const code = normalizeSellerCode(value);
  const known = SELLERS.find((seller) => seller.code === code);
  return known || { code, name: code, label: code };
}

function sellerNameForCode(value, fallback = "") {
  const code = normalizeSellerCode(value);
  if (!code) return clean(fallback);
  return sellerByCode(code).label;
}

function sellerOptionForCode(value, fallback = "") {
  const code = normalizeSellerCode(value);
  if (!code) return null;
  const seller = sellerByCode(code);
  return {
    code,
    label: seller.label || clean(fallback) || code,
  };
}

function sellerOptionsForCodes(...codes) {
  const options = SELLERS.map((seller) => ({ code: seller.code, label: seller.label }));
  const seen = new Set(options.map((seller) => seller.code));
  codes.forEach((code) => {
    const option = sellerOptionForCode(code);
    if (!option || seen.has(option.code)) return;
    seen.add(option.code);
    options.push(option);
  });
  return options;
}

function sellerFromOrder(order) {
  const code = normalizeSellerCode(order?.sellerCode || order?.seller_code);
  if (code) return sellerByCode(code);
  const name = clean(order?.sellerName);
  const marker = name.split(/\s+/)[0]?.toUpperCase();
  return SELLERS.find((seller) => seller.code === marker || seller.label === name || seller.name === name) || {
    code: "",
    name,
    label: name,
  };
}

function defaultDepositForDeliveryType(deliveryType) {
  return deliveryOrderDefaultDeposit(deliveryType);
}

function normalizeDepositOption(item) {
  const code = clean(item?.code || item?.depositCode || item?.id).toUpperCase();
  if (!code) return null;
  return {
    code,
    label: clean(item?.label || item?.name) || code,
  };
}

function quantityOf(value, fallback = "1") {
  const parsed = Number.parseFloat(String(value ?? "").replace(",", "."));
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function quantityNumber(value, fallback = 1) {
  const parsed = Number.parseFloat(String(value ?? "").replace(",", "."));
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : fallback;
}

function discountNumber(value) {
  const raw = clean(value);
  if (!raw) return 0;
  const parsed = Number.parseFloat(raw.replace(",", "."));
  return Number.isFinite(parsed) ? parsed : null;
}

function formatQuantity(value, fallback = 1) {
  const number = quantityNumber(value, fallback);
  if (Number.isInteger(number)) return String(number);
  return number.toLocaleString("es-AR", { maximumFractionDigits: 2 });
}

function decimalTextOrNull(value) {
  const raw = clean(value);
  return raw ? raw.replace(",", ".") : null;
}

function lotAvailableQuantity(lot) {
  const value = lot?.stockAvailableQuantity ?? lot?.availableQuantity ?? lot?.realQuantity ?? 0;
  const parsed = Number.parseFloat(String(value ?? "").replace(",", "."));
  return Number.isFinite(parsed) ? parsed : 0;
}

function lotExpiration(lot) {
  return clean(lot?.partidaExpirationDate || lot?.expirationDate);
}

function lotLabel(lot) {
  const pieces = [
    clean(lot?.partida),
    clean(lot?.equipmentInternalNumber),
    `Stock ${formatQuantity(lotAvailableQuantity(lot), 0)}`,
    lotExpiration(lot) ? `Vto. ${lotExpiration(lot)}` : "",
  ];
  return pieces.filter(Boolean).join(" - ");
}

function lotDraft(lot, assignedQuantity = "1", fallbackDeposit = "") {
  return {
    partida: clean(lot?.partida),
    assignedQuantity: String(assignedQuantity),
    partidaExpirationDate: lotExpiration(lot),
    stockDepositCode: clean(lot?.stockDepositCode || lot?.depositCode) || clean(fallbackDeposit) || "VAL",
    stockAvailableQuantity: String(lotAvailableQuantity(lot)),
    stockCheckedAt: clean(lot?.stockCheckedAt),
  };
}

function hasPartidaData(row) {
  return Boolean(
    clean(row?.partida) ||
      clean(row?.partidaExpirationDate) ||
      clean(row?.stockAvailableQuantity)
  );
}

function activePartidas(item) {
  return (Array.isArray(item?.partidas) ? item.partidas : []).filter(hasPartidaData);
}

function isBlankItem(item) {
  return !clean(item?.id) &&
    !clean(item?.ingresoId) &&
    !clean(item?.deviceId) &&
    !clean(item?.articleCode) &&
    !clean(item?.description) &&
    activePartidas(item).length === 0;
}

function partidaStats(item) {
  const total = quantityNumber(item.quantity);
  const rows = activePartidas(item);
  const assigned = rows.reduce((sum, row) => sum + quantityNumber(row.assignedQuantity, 0), 0);
  const pending = Math.max(0, total - assigned);
  const over = Math.max(0, assigned - total);
  const mismatch = rows.length > 0 && Math.abs(assigned - total) > QUANTITY_TOLERANCE;
  return {
    assignedNumber: assigned,
    pendingNumber: pending,
    overNumber: over,
    assigned: formatQuantity(assigned),
    total: formatQuantity(total),
    pending: formatQuantity(pending),
    over: formatQuantity(over, 0),
    lots: rows.filter((row) => clean(row.partida)).length,
    hasRows: rows.length > 0,
    mismatch,
    valid: !mismatch,
  };
}

function shiftIndexedState(current, removedIndex) {
  const next = {};
  Object.entries(current || {}).forEach(([key, value]) => {
    const numericKey = Number.parseInt(key, 10);
    if (!Number.isSafeInteger(numericKey) || numericKey === removedIndex) return;
    next[numericKey > removedIndex ? numericKey - 1 : numericKey] = value;
  });
  return next;
}

function itemFromOrderItem(item) {
  const quantity = String(item?.quantity || 1);
  const partidas = Array.isArray(item?.partidas) && item.partidas.length
    ? item.partidas.map((partida) => ({
        id: clean(partida.id),
        ingresoId: partida.ingresoId == null ? "" : String(partida.ingresoId),
        deviceId: partida.deviceId == null ? "" : String(partida.deviceId),
        partida: clean(partida.partida),
        assignedQuantity: String(partida.assignedQuantity || quantity),
        partidaExpirationDate: clean(partida.partidaExpirationDate),
        stockDepositCode: clean(partida.stockDepositCode),
        stockAvailableQuantity: partida.stockAvailableQuantity == null ? "" : String(partida.stockAvailableQuantity),
        stockCheckedAt: clean(partida.stockCheckedAt),
      }))
    : clean(item?.partida)
      ? [
          {
            ingresoId: item?.ingresoId == null ? "" : String(item.ingresoId),
            deviceId: item?.deviceId == null ? "" : String(item.deviceId),
            partida: clean(item.partida),
            assignedQuantity: quantity,
            partidaExpirationDate: clean(item.partidaExpirationDate),
            stockDepositCode: clean(item.stockDepositCode),
            stockAvailableQuantity: item.stockAvailableQuantity == null ? "" : String(item.stockAvailableQuantity),
            stockCheckedAt: clean(item.stockCheckedAt),
          },
        ]
      : [emptyPartida()];
  return {
    id: clean(item?.id),
    ingresoId: item?.ingresoId == null ? "" : String(item.ingresoId),
    deviceId: item?.deviceId == null ? "" : String(item.deviceId),
    quantity,
    articleCode: clean(item?.articleCode),
    articleName: clean(item?.articleName),
    description: clean(item?.description || item?.sourceText || item?.articleName || item?.articleCode),
    remitoArticleLegend: clean(item?.remitoArticleLegend || item?.accessories || ""),
    unitPrice: item?.unitPrice == null ? "" : String(item.unitPrice),
    priceCurrency: normalizePriceCurrency(item?.priceCurrency),
    discountPercent: Number(item?.discountPercent || 0) > 0 ? String(item.discountPercent) : "",
    partida: clean(item?.partida),
    partidaExpirationDate: clean(item?.partidaExpirationDate),
    stockDepositCode: clean(item?.stockDepositCode),
    stockAvailableQuantity: item?.stockAvailableQuantity == null ? "" : String(item.stockAvailableQuantity),
    stockCheckedAt: clean(item?.stockCheckedAt),
    articleRequiresPartida: deliveryOrderItemRequiresPartida(item),
    partidas,
  };
}

function equipmentItemFromOption(option) {
  const stock = option?.stockAvailableQuantity == null ? "" : String(option.stockAvailableQuantity);
  return {
    id: "",
    ingresoId: option?.ingresoId == null ? "" : String(option.ingresoId),
    deviceId: option?.deviceId == null ? "" : String(option.deviceId),
    quantity: "1",
    articleCode: clean(option?.articleCode),
    articleName: clean(option?.articleName),
    description: clean(option?.description || option?.equipmentDetail || option?.equipmentModel),
    remitoArticleLegend: clean(option?.remitoArticleLegend || option?.accessories || ""),
    unitPrice: "",
    priceCurrency: "ARS",
    discountPercent: "",
    partida: clean(option?.partida || option?.equipmentSerial),
    partidaExpirationDate: clean(option?.partidaExpirationDate),
    stockDepositCode: "STL",
    stockAvailableQuantity: stock,
    stockCheckedAt: clean(option?.stockCheckedAt),
    articleRequiresPartida: true,
    partidas: [
      {
        ...emptyPartida("1", "STL"),
        ingresoId: option?.ingresoId == null ? "" : String(option.ingresoId),
        deviceId: option?.deviceId == null ? "" : String(option.deviceId),
        partida: clean(option?.partida || option?.equipmentSerial),
        partidaExpirationDate: clean(option?.partidaExpirationDate),
        stockAvailableQuantity: stock,
        stockCheckedAt: clean(option?.stockCheckedAt),
      },
    ],
  };
}

function formFromOrder(order, defaultSellerCode = "") {
  if (!order?.id) return initialForm(defaultSellerCode);
  const orderCurrency = normalizePriceCurrency(order.priceCurrency);
  const items = Array.isArray(order.items) && order.items.length
    ? order.items.map((item) => ({ ...itemFromOrderItem(item), priceCurrency: normalizePriceCurrency(item?.priceCurrency, orderCurrency) }))
    : [emptyItem(orderCurrency)];
  const deliveryType = clean(order.deliveryType) || "sale";
  const seller = deliveryType === "rental" ? sellerByCode(RENTAL_SELLER_CODE) : sellerFromOrder(order);
  return {
    customerId: order.customerId ? String(order.customerId) : "",
    customerName: clean(order.customerName),
    customerSearch: clean(order.customerName),
    deliveryType,
    remitoGeneralLegend: clean(order.remitoGeneralLegend || (deliveryType === "rental" ? "Se entrega en alquiler" : "")),
    status: clean(order.status) || "pendiente_armado",
    priority: clean(order.priority) || "normal",
    sellerCode: seller.code,
    sellerName: seller.label,
    orderDate: clean(order.orderDate).slice(0, 10) || new Date().toISOString().slice(0, 10),
    companyKey: normalizeCompanyKey(order.companyKey || companyKeyForLabel(order.operationCompanyLabel || order.sourceCompanyId)),
    operationCompanyLabel: clean(order.operationCompanyLabel),
    priceCurrency: orderCurrency,
    commercialExchangeRate: clean(order.commercialExchangeRate),
    commercialCondition: clean(order.commercialCondition),
    rawPedido: clean(order.rawPedido),
    items,
    receivedDevices: activeReceivedDevices(order).map(receivedDeviceForForm),
  };
}

function partidasOpenStateForForm(form, forceOpen = false) {
  const next = {};
  (form?.items || []).forEach((item, index) => {
    if (forceOpen || activePartidas(item).length > 0) next[index] = true;
  });
  return next;
}

function depositFromForm(form) {
  for (const item of form?.items || []) {
    const itemDeposit = clean(item.stockDepositCode).toUpperCase();
    if (itemDeposit) return itemDeposit;
    for (const partida of item.partidas || []) {
      const partidaDeposit = clean(partida.stockDepositCode).toUpperCase();
      if (partidaDeposit) return partidaDeposit;
    }
  }
  return defaultDepositForDeliveryType(form?.deliveryType);
}

function itemForDeposit(item, stockDepositCode) {
  const deposit = clean(stockDepositCode).toUpperCase();
  return {
    ...item,
    stockDepositCode: deposit,
    partidas: (item.partidas || [emptyPartida()]).map((row) => ({
      ...row,
      stockDepositCode: clean(row.stockDepositCode) || deposit,
    })),
  };
}

function emptyItemForDeliveryType(deliveryType, priceCurrency = "ARS") {
  return itemForDeposit(emptyItem(priceCurrency), defaultDepositForDeliveryType(deliveryType));
}

function suppressEnterSubmit(event) {
  if (event.key === "Enter") event.preventDefault();
}

// Las listas de sugerencias tienen scroll propio: sin esto el resaltado que se mueve
// con las flechas se va abajo del recorte y parece que la navegación no hace nada.
// Es una función estable a propósito, así React sólo la llama al montar la opción.
function keepOptionVisible(node) {
  node?.scrollIntoView({ block: "nearest" });
}

export default function DeliveryOrderCreateForm({
  initialOrder = null,
  onCreated,
  onCancel,
  submitLabel,
  compact = false,
  readOnlyHeader = false,
  readOnlyItems = false,
  partidasRequired = false,
  partidasOpenByDefault = false,
  partidasSubmitRequiresAll = true,
  onPartidasSubmit = null,
  canEditItemDiscounts = false,
  prefill = null,
}) {
  const { user } = useAuth();
  const currentUserSellerCode =
    clean(user?.rol).toLowerCase() === "ventas" ? normalizeSellerCode(user?.bejermanSellerCode?.code) : "";
  const isEdit = Boolean(initialOrder?.id);
  const isPartidasMode = typeof onPartidasSubmit === "function";
  const formForProps = () =>
    !initialOrder?.id && prefill
      ? formFromPrefill(prefill, currentUserSellerCode)
      : formFromOrder(initialOrder, currentUserSellerCode);
  const initialFormState = formForProps();
  const [customers, setCustomers] = useState([]);
  const [form, setForm] = useState(() => initialFormState);
  const [depositCode, setDepositCode] = useState(() => depositFromForm(initialFormState));
  const [partidasOpenByItem, setPartidasOpenByItem] = useState(() =>
    partidasOpenStateForForm(initialFormState, partidasRequired || partidasOpenByDefault)
  );
  const [depositOptions, setDepositOptions] = useState(FALLBACK_DEPOSITS);
  const [loadingDeposits, setLoadingDeposits] = useState(false);
  const [depositWarning, setDepositWarning] = useState("");
  const [customerSearchOpen, setCustomerSearchOpen] = useState(false);
  const [loadingCustomers, setLoadingCustomers] = useState(false);
  const [customerActiveIndex, setCustomerActiveIndex] = useState(0);
  const [articleOptions, setArticleOptions] = useState({});
  const [articleActiveIndex, setArticleActiveIndex] = useState({});
  const [articleLoading, setArticleLoading] = useState({});
  const [articleEmpty, setArticleEmpty] = useState({});
  const [articleStock, setArticleStock] = useState({});
  const [articleUnavailable, setArticleUnavailable] = useState(false);
  const [partidaScanWarnings, setPartidaScanWarnings] = useState({});
  // Renglones con la carga masiva de partidas abierta.
  const [bulkPartidasOpenByItem, setBulkPartidasOpenByItem] = useState({});
  const partidaInputRefs = useRef({});
  const customerSearchRef = useRef(null);
  const customerNameRef = useRef(null);
  const articleSearchTimers = useRef({});
  const articleSearchSeq = useRef({});
  useEffect(() => {
    const timers = articleSearchTimers.current;
    return () => Object.values(timers).forEach((timer) => window.clearTimeout(timer));
  }, []);
  const [rentalSearch, setRentalSearch] = useState("");
  const [rentalEquipment, setRentalEquipment] = useState({ items: [], loading: false, unavailable: false, warning: "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const effectiveCompanyKey = useMemo(() => normalizeCompanyKey(form.companyKey), [form.companyKey]);
  const isRental = form.deliveryType === "rental";
  // En una reparación la partida es la serie del equipo del cliente: no se puede reemplazar
  // por otra del mismo artículo sin entregarle a alguien el equipo equivocado.
  const isFixedEquipmentPartida = deliveryOrderPartidaIsFixedEquipment(form.deliveryType);
  // El equipo dado de alta con su MG no tiene OS: la clave del atajo sigue al equipo,
  // si no todos los equipos sin OS comparten la clave vacía y el atajo esconde de más.
  const rentalEquipmentKey = (option) => deliveryOrderRentalEquipmentKey(option);
  const selectedRentalIngresoIds = useMemo(
    () => deliveryOrderSelectedRentalKeys(form.items),
    [form.items]
  );
  const sellerOptions = useMemo(
    () => sellerOptionsForCodes(currentUserSellerCode, form.sellerCode, initialOrder?.sellerCode),
    [currentUserSellerCode, form.sellerCode, initialOrder?.sellerCode]
  );
  const headerDisabled = saving || readOnlyHeader;
  const itemDisabled = saving || readOnlyItems;
  // Al cargar partidas los artículos quedan fijos, pero el depósito no: es de donde Recepción
  // saca las partidas, y trabarlo dejaba buscando en el VAL que eligió Ventas al crear la orden
  // aunque el stock estuviera en SAR. El guardado valida cada partida contra su depósito.
  const depositLocked = readOnlyItems && !isPartidasMode;
  const canEditPlanningStatus =
    !readOnlyHeader &&
    !isPartidasMode &&
    (!isEdit || PLANNING_STATUSES.has(clean(initialOrder?.status)));

  useEffect(() => {
    const nextForm = formForProps();
    setForm(nextForm);
    setDepositCode(depositFromForm(nextForm));
    setPartidasOpenByItem(partidasOpenStateForForm(nextForm, partidasRequired || partidasOpenByDefault));
    setDepositOptions(FALLBACK_DEPOSITS);
    setDepositWarning("");
    setLoadingDeposits(false);
    setCustomerSearchOpen(false);
    setCustomerActiveIndex(0);
    setArticleOptions({});
    setArticleActiveIndex({});
    setArticleLoading({});
    setArticleEmpty({});
    setArticleStock({});
    setArticleUnavailable(false);
    setPartidaScanWarnings({});
    setBulkPartidasOpenByItem({});
    partidaInputRefs.current = {};
    setRentalSearch("");
    setRentalEquipment({ items: [], loading: false, unavailable: false, warning: "" });
    setError("");
  }, [initialOrder?.id, currentUserSellerCode, partidasRequired, partidasOpenByDefault]);

  useEffect(() => {
    if (!isRental) return undefined;
    let active = true;
    // La carga inicial va derecho; sólo se difiere lo que se dispara tecleando.
    const delay = rentalSearch ? RENTAL_SEARCH_DEBOUNCE_MS : 0;
    setRentalEquipment((current) => ({ ...current, loading: true, warning: "" }));
    const timer = window.setTimeout(() => {
      getDeliveryOrderRentalAvailableEquipment({
        q: rentalSearch,
        limit: 80,
        companyKey: effectiveCompanyKey,
      })
        .then((data) => {
          if (!active) return;
          setRentalEquipment({
            items: Array.isArray(data?.items) ? data.items : [],
            loading: false,
            unavailable: Boolean(data?.unavailable),
            warning: clean(data?.warning),
          });
        })
        .catch((err) => {
          if (!active) return;
          setRentalEquipment({
            items: [],
            loading: false,
            unavailable: true,
            warning: bejermanLookupErrorMessage(err, "No se pudieron consultar equipos de alquiler disponibles."),
          });
        });
    }, delay);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [isRental, rentalSearch, effectiveCompanyKey]);

  useEffect(() => {
    let active = true;
    setLoadingCustomers(true);
    getClientesBasico()
      .then((data) => {
        if (active) setCustomers(Array.isArray(data) ? data : []);
      })
      .catch((err) => {
        if (!active) return;
        setCustomers([]);
        setError(err?.message || "No se pudieron cargar los clientes.");
      })
      .finally(() => {
        if (active) setLoadingCustomers(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const customerById = useMemo(() => {
    const out = new Map();
    customers.forEach((customer) => out.set(String(customer.id), customer));
    return out;
  }, [customers]);

  const filteredCustomers = useMemo(() => {
    const q = clean(form.customerSearch).toLowerCase();
    if (!q) return customers.slice(0, 30);
    return customers
      .filter((customer) =>
        [customer.razon_social, customer.nombre, customer.alias_interno, customer.cod_empresa, customer.cuit, customer.telefono]
          .filter(Boolean)
          .join(" ")
          .toLowerCase()
          .includes(q)
      )
      .slice(0, 30);
  }, [customers, form.customerSearch]);

  useEffect(() => {
    setCustomerActiveIndex((current) => {
      if (!filteredCustomers.length) return 0;
      return Math.min(current, filteredCustomers.length - 1);
    });
  }, [filteredCustomers.length]);

  // Los mensajes personalizados dejan el campo inválido hasta limpiarlos a mano:
  // se limpian con cada cambio de valor, incluso cuando lo cambia selectCustomer.
  useEffect(() => {
    if (customerSearchRef.current) customerSearchRef.current.setCustomValidity("");
    if (customerNameRef.current) customerNameRef.current.setCustomValidity("");
  }, [form.customerSearch, form.customerName]);

  const setAllItemDeposits = (nextDeposit) => {
    const normalized = clean(nextDeposit).toUpperCase() || defaultDepositForDeliveryType(form.deliveryType);
    setForm((current) => ({
      ...current,
      items: current.items.map((item) => ({
        ...item,
        stockDepositCode: normalized,
        stockAvailableQuantity: "",
        stockCheckedAt: "",
        partidas: (item.partidas || [emptyPartida()]).map((row) => ({
          ...row,
          stockDepositCode: normalized,
          stockAvailableQuantity: "",
          stockCheckedAt: "",
        })),
      })),
    }));
  };

  useEffect(() => {
    if (isRental) {
      setDepositCode("STL");
      setDepositOptions([{ code: "STL", label: "STL" }]);
      setDepositWarning("");
      setLoadingDeposits(false);
      setForm((current) => ({
        ...current,
        items: current.items.length
          ? current.items.map((item) => itemForDeposit(item, "STL"))
          : [emptyItemForDeliveryType("rental", current.priceCurrency)],
      }));
      return undefined;
    }
    let active = true;
    setLoadingDeposits(true);
    setDepositWarning("");
    getDeliveryOrderBejermanDeposits({ companyKey: effectiveCompanyKey })
      .then((data) => {
        if (!active) return;
        const parsed = (Array.isArray(data?.items) ? data.items : [])
          .map(normalizeDepositOption)
          .filter(Boolean);
        const nextOptions = parsed.length ? parsed : FALLBACK_DEPOSITS;
        setDepositOptions(nextOptions);
        setDepositWarning(clean(data?.warning));
        const normalized = clean(depositCode).toUpperCase();
        if (nextOptions.some((option) => option.code === normalized)) {
          setDepositCode(normalized);
        } else {
          const preferred = defaultDepositForDeliveryType(form.deliveryType);
          const next = nextOptions.some((option) => option.code === preferred) ? preferred : nextOptions[0]?.code || preferred;
          setAllItemDeposits(next);
          setArticleStock({});
          setDepositCode(next);
        }
      })
      .catch(() => {
        if (!active) return;
        setDepositOptions(FALLBACK_DEPOSITS);
        setDepositWarning("No fue posible consultar depósitos Bejerman. Se muestran depósitos estándar.");
        const normalized = clean(depositCode).toUpperCase();
        if (!FALLBACK_DEPOSITS.some((option) => option.code === normalized)) {
          const next = defaultDepositForDeliveryType(form.deliveryType);
          setAllItemDeposits(next);
          setArticleStock({});
          setDepositCode(next);
        }
      })
      .finally(() => {
        if (active) setLoadingDeposits(false);
      });
    return () => {
      active = false;
    };
  }, [effectiveCompanyKey, isRental]);

  const update = (field) => (event) => {
    if (readOnlyHeader) return;
    const value = event.target.value;
    if (field === "deliveryType") {
      const nextDeposit = defaultDepositForDeliveryType(value);
      setDepositCode(nextDeposit);
      if (value !== "rental") setAllItemDeposits(nextDeposit);
      setArticleStock({});
      setPartidaScanWarnings({});
      setBulkPartidasOpenByItem({});
      setRentalSearch("");
    } else if (field === "companyKey") {
      setArticleStock({});
      setPartidaScanWarnings({});
    }
    setForm((current) => {
      if (field === "deliveryType") {
        const currentSeller = sellerByCode(current.sellerCode);
        const nextSeller =
          value === "rental"
            ? sellerByCode(RENTAL_SELLER_CODE)
            : current.deliveryType === "rental"
              ? sellerByCode(currentUserSellerCode)
              : currentSeller;
        const nextGeneralLegend =
          value === "rental"
            ? (clean(current.remitoGeneralLegend) || "Se entrega en alquiler")
            : current.remitoGeneralLegend;
        return {
          ...current,
          deliveryType: value,
          remitoGeneralLegend: nextGeneralLegend,
          sellerCode: nextSeller.code,
          sellerName: nextSeller.label,
          items: value === "rental"
            ? [emptyItemForDeliveryType("rental", current.priceCurrency)]
            : current.deliveryType === "rental"
              ? [emptyItemForDeliveryType(value, current.priceCurrency)]
              : current.items,
        };
      }
      if (field === "companyKey") {
        // Las OS recibidas tienen que estar en el STR de la misma empresa que la orden.
        return { ...current, companyKey: value, receivedDevices: [] };
      }
      return { ...current, [field]: value };
    });
  };

  const changeSeller = (event) => {
    if (readOnlyHeader) return;
    if (isRental) return;
    const seller = sellerByCode(event.target.value);
    setForm((current) => ({
      ...current,
      sellerCode: seller.code,
      sellerName: seller.label,
    }));
  };

  const selectCustomer = (customer) => {
    if (readOnlyHeader) return;
    if (!customer) return;
    setForm((current) => ({
      ...current,
      customerId: String(customer.id || ""),
      customerName: customer.razon_social || customer.nombre || "",
      customerSearch: customer.razon_social || customer.nombre || "",
      // Los equipos recibidos tienen que ser del cliente de la orden.
      receivedDevices:
        String(customer.id || "") === String(current.customerId || "") ? current.receivedDevices : [],
    }));
    setCustomerSearchOpen(false);
    setCustomerActiveIndex(0);
  };

  const handleCustomerSearchKeyDown = (event) => {
    if (readOnlyHeader) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setCustomerSearchOpen(true);
      setCustomerActiveIndex((current) => (filteredCustomers.length ? (current + 1) % filteredCustomers.length : 0));
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setCustomerSearchOpen(true);
      setCustomerActiveIndex((current) => (filteredCustomers.length ? (current - 1 + filteredCustomers.length) % filteredCustomers.length : 0));
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      setCustomerSearchOpen(false);
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      if (customerSearchOpen && filteredCustomers.length) {
        selectCustomer(filteredCustomers[customerActiveIndex] || filteredCustomers[0]);
      }
      return;
    }
    if (event.key === "Tab" && customerSearchOpen && filteredCustomers.length) {
      selectCustomer(filteredCustomers[customerActiveIndex] || filteredCustomers[0]);
    }
  };

  const updateItem = (index, changes) => {
    if (readOnlyItems) return;
    setForm((current) => {
      const targetItem = current.items[index];
      const targetArticleCode = clean(changes?.articleCode ?? targetItem?.articleCode);
      const isArticleLegendChange = Object.prototype.hasOwnProperty.call(changes || {}, "remitoArticleLegend");

      return {
        ...current,
        items: current.items.map((item, itemIndex) => {
          if (itemIndex === index) {
            return { ...item, ...changes };
          }
          if (
            isArticleLegendChange &&
            targetArticleCode &&
            clean(item.articleCode).toUpperCase() === targetArticleCode.toUpperCase()
          ) {
            return { ...item, remitoArticleLegend: changes.remitoArticleLegend };
          }
          return item;
        }),
      };
    });
  };

  const updatePartida = (itemIndex, partidaIndex, changes) => {
    setForm((current) => ({
      ...current,
      items: current.items.map((item, index) =>
        index === itemIndex
          ? {
              ...item,
              partidas: (item.partidas || [emptyPartida()]).map((row, rowIndex) =>
                rowIndex === partidaIndex ? { ...row, ...changes } : row
              ),
            }
          : item
      ),
    }));
  };

  const setPartidaScanWarning = (itemIndex, partidaIndex, message) => {
    const key = partidaInputKey(itemIndex, partidaIndex);
    setPartidaScanWarnings((current) => ({ ...current, [key]: message }));
  };

  const clearPartidaScanWarning = (itemIndex, partidaIndex) => {
    const key = partidaInputKey(itemIndex, partidaIndex);
    setPartidaScanWarnings((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
  };

  const focusPartidaInput = (itemIndex, partidaIndex) => {
    window.setTimeout(() => {
      const input = partidaInputRefs.current[partidaInputKey(itemIndex, partidaIndex)];
      input?.focus();
      input?.select();
    }, 0);
  };

  const changePartidaValue = (itemIndex, partidaIndex, value) => {
    clearPartidaScanWarning(itemIndex, partidaIndex);
    updatePartida(itemIndex, partidaIndex, { partida: value });
  };

  const handlePartidaScanKeyDown = (event, itemIndex, partidaIndex, stockLots) => {
    if (event.key !== "Enter" && event.key !== "Tab") return;
    if (event.key === "Enter") event.preventDefault();

    const scannedPartida = clean(event.currentTarget.value);
    if (!scannedPartida) {
      if (event.key === "Tab") return;
      setPartidaScanWarning(itemIndex, partidaIndex, "Ingrese una partida.");
      return;
    }

    event.preventDefault();
    const item = form.items[itemIndex] || {};
    const rows = item.partidas || [emptyPartida()];
    const stockState = articleStock[itemIndex];
    if (!clean(item.articleCode)) {
      setPartidaScanWarning(itemIndex, partidaIndex, "Seleccione un artículo antes de escanear partidas.");
      focusPartidaInput(itemIndex, partidaIndex);
      return;
    }
    if (stockState?.loading) {
      setPartidaScanWarning(itemIndex, partidaIndex, "Espere a que terminen de cargar las partidas disponibles.");
      focusPartidaInput(itemIndex, partidaIndex);
      return;
    }

    const scannedKey = partidaMatchKey(scannedPartida);
    // Sin lote y sin `missing`, la partida quedó afuera de un listado recortado: entra como se
    // escaneó y la valida el guardado, que consulta el depósito completo.
    const { lot: matchingLot, missing } = deliveryOrderFindStockLot(stockLots, scannedPartida, {
      truncated: stockState?.truncated,
    });
    if (missing) {
      setPartidaScanWarning(itemIndex, partidaIndex, "La partida escaneada no figura para este artículo en el depósito seleccionado.");
      focusPartidaInput(itemIndex, partidaIndex);
      return;
    }
    const blockReason = deliveryOrderRentalLotBlockReason(matchingLot);
    if (blockReason) {
      setPartidaScanWarning(itemIndex, partidaIndex, blockReason);
      focusPartidaInput(itemIndex, partidaIndex);
      return;
    }

    const duplicate = rows.some((row, rowIndex) => rowIndex !== partidaIndex && partidaMatchKey(row.partida) === scannedKey);
    if (duplicate) {
      setPartidaScanWarning(itemIndex, partidaIndex, "La partida ya está cargada en este renglón.");
      focusPartidaInput(itemIndex, partidaIndex);
      return;
    }

    const requested = quantityNumber(item.quantity, 1);
    const assignedOther = rows.reduce(
      (sum, row, rowIndex) => sum + (rowIndex === partidaIndex ? 0 : quantityNumber(row.assignedQuantity, 0)),
      0
    );
    const remaining = Math.max(0, requested - assignedOther);
    if (remaining <= QUANTITY_TOLERANCE) {
      setPartidaScanWarning(itemIndex, partidaIndex, "La cantidad del renglón ya está completa.");
      focusPartidaInput(itemIndex, partidaIndex);
      return;
    }

    const available = lotAvailableQuantity(matchingLot);
    const assignedQuantity = Math.min(1, remaining, available > 0 ? available : 1);
    const draft = matchingLot
      ? lotDraft(matchingLot, assignedQuantity, depositCode)
      : {
          partida: scannedPartida,
          assignedQuantity: String(assignedQuantity),
          partidaExpirationDate: "",
          stockAvailableQuantity: "",
          stockCheckedAt: "",
        };
    const nextRows = rows.map((row, rowIndex) =>
      rowIndex === partidaIndex ? { ...row, ...draft } : row
    );
    const remainingAfterScan = remaining - assignedQuantity;
    let nextFocusIndex = partidaIndex;
    if (remainingAfterScan > QUANTITY_TOLERANCE) {
      const nextEmptyIndex = nextRows.findIndex((row, rowIndex) => rowIndex !== partidaIndex && !clean(row.partida));
      if (nextEmptyIndex >= 0) {
        nextFocusIndex = nextEmptyIndex;
      } else {
        nextFocusIndex = nextRows.length;
        nextRows.push(emptyPartida("1", clean(matchingLot?.stockDepositCode || matchingLot?.depositCode) || clean(item.stockDepositCode) || depositCode));
      }
    }

    setForm((current) => ({
      ...current,
      items: current.items.map((currentItem, index) =>
        index === itemIndex ? { ...currentItem, partidas: nextRows } : currentItem
      ),
    }));
    clearPartidaScanWarning(itemIndex, partidaIndex);
    focusPartidaInput(itemIndex, nextFocusIndex);
  };

  const handlePartidaBlur = (itemIndex, partidaIndex, stockLots) => {
    const item = form.items[itemIndex] || {};
    const rows = item.partidas || [emptyPartida()];
    const row = rows[partidaIndex] || {};
    const partida = clean(row.partida);
    if (!partida) {
      clearPartidaScanWarning(itemIndex, partidaIndex);
      return;
    }
    const stockState = articleStock[itemIndex];
    if (!clean(item.articleCode) || stockState?.loading || stockState?.unavailable) return;
    const lots = Array.isArray(stockLots) ? stockLots : [];
    if (!stockState || !lots.length) return;
    const { lot: matchingLot, missing } = deliveryOrderFindStockLot(lots, partida, { truncated: stockState.truncated });
    if (missing) {
      setPartidaScanWarning(itemIndex, partidaIndex, "La partida no figura para este artículo en el depósito seleccionado.");
      return;
    }
    if (!matchingLot) {
      // Afuera de un listado recortado: queda como se escribió y la valida el guardado.
      clearPartidaScanWarning(itemIndex, partidaIndex);
      return;
    }
    const blockReason = deliveryOrderRentalLotBlockReason(matchingLot);
    if (blockReason) {
      setPartidaScanWarning(itemIndex, partidaIndex, blockReason);
      return;
    }
    const assignedQuantity = clean(row.assignedQuantity) || "1";
    updatePartida(itemIndex, partidaIndex, lotDraft(matchingLot, assignedQuantity, depositCode));
    clearPartidaScanWarning(itemIndex, partidaIndex);
  };

  const addItem = () => {
    if (readOnlyItems) return;
    setForm((current) => ({
      ...current,
      items: [...current.items, emptyItemForDeliveryType(current.deliveryType, current.priceCurrency)],
    }));
  };

  const addRentalEquipment = (option) => {
    if (readOnlyItems) return;
    if (!clean(option?.ingresoId) && !clean(option?.deviceId)) return;
    const key = rentalEquipmentKey(option);
    if (key && selectedRentalIngresoIds.has(key)) return;

    const { items: nextItems, targetIndex, added } = deliveryOrderAppendRentalEquipment(
      form.items,
      option,
      {
        priceCurrency: form.priceCurrency,
        fallbackDeposit: "STL",
      }
    );

    if (!added) return;

    setForm((current) => ({
      ...current,
      items: nextItems,
    }));

    setPartidasOpenByItem((current) => ({ ...current, [targetIndex]: true }));
    const articleCode = clean(option?.articleCode);
    if (articleCode) void loadArticleStock(targetIndex, articleCode, "STL");
  };

  const removeItem = (index) => {
    if (readOnlyItems) return;
    setForm((current) => ({
      ...current,
      items: current.items.length > 1 || current.deliveryType === "rental"
        ? current.items.filter((_, itemIndex) => itemIndex !== index)
        : current.items,
    }));
    setArticleOptions((current) => shiftIndexedState(current, index));
    setArticleActiveIndex((current) => shiftIndexedState(current, index));
    setArticleLoading((current) => shiftIndexedState(current, index));
    setArticleEmpty((current) => shiftIndexedState(current, index));
    setArticleStock((current) => shiftIndexedState(current, index));
    setPartidasOpenByItem((current) => shiftIndexedState(current, index));
    setPartidaScanWarnings({});
    // La lista pegada vive dentro del panel, que no se corre de renglón junto con los índices.
    setBulkPartidasOpenByItem({});
    partidaInputRefs.current = {};
  };

  const addPartida = (itemIndex) => {
    openPartidas(itemIndex);
    setForm((current) => ({
      ...current,
      items: current.items.map((item, index) => {
        if (index !== itemIndex) return item;
        const stats = partidaStats(item);
        const assignedQuantity = stats.pendingNumber > 0 ? String(stats.pendingNumber) : "1";
        return { ...item, partidas: [...(item.partidas || []), emptyPartida(assignedQuantity, depositCode)] };
      }),
    }));
  };

  const removePartida = (itemIndex, partidaIndex) => {
    setForm((current) => ({
      ...current,
      items: current.items.map((item, index) => {
        if (index !== itemIndex) return item;
        const next = (item.partidas || []).filter((_, rowIndex) => rowIndex !== partidaIndex);
        return { ...item, partidas: next.length ? next : [emptyPartida()] };
      }),
    }));
    setPartidaScanWarnings({});
  };

  const openPartidas = (itemIndex) => {
    setPartidasOpenByItem((current) => ({ ...current, [itemIndex]: true }));
    const item = form.items[itemIndex] || {};
    const articleCode = clean(item.articleCode);
    if (articleCode) {
      void loadArticleStock(itemIndex, articleCode, clean(item.stockDepositCode) || depositCode);
    }
  };

  const closePartidas = (itemIndex) => {
    if (partidasRequired) return;
    setPartidasOpenByItem((current) => ({ ...current, [itemIndex]: false }));
  };

  // Abrir la carga masiva abre también el bloque de partidas: lo que se carga tiene que quedar a la vista.
  const toggleBulkPartidas = (itemIndex) => {
    const opening = !bulkPartidasOpenByItem[itemIndex];
    setBulkPartidasOpenByItem((current) => ({ ...current, [itemIndex]: opening }));
    if (opening) openPartidas(itemIndex);
  };

  const applyBulkPartidas = (itemIndex, filas, { adjustQuantity = false } = {}) => {
    setForm((current) => ({
      ...current,
      items: current.items.map((item, index) =>
        index === itemIndex
          ? applyPartidasMasivas(item, filas, { adjustQuantity: adjustQuantity && !readOnlyItems })
          : item
      ),
    }));
    setPartidaScanWarnings({});
  };

  const clearPartidas = (itemIndex) => {
    const item = form.items[itemIndex] || {};
    const count = activePartidas(item).length;
    const label = isRental ? `los ${count} NS` : `las ${count} partidas`;
    if (count > 1 && !window.confirm(`¿Quitar ${label} del renglón ${itemIndex + 1}?`)) return;
    setForm((current) => ({
      ...current,
      items: current.items.map((row, index) =>
        index === itemIndex ? { ...row, partidas: [emptyPartida("1", clean(row.stockDepositCode) || depositCode)] } : row
      ),
    }));
    setPartidaScanWarnings({});
  };

  const closeArticleOptions = (index) => {
    setArticleOptions((current) => ({ ...current, [index]: [] }));
    setArticleActiveIndex((current) => ({ ...current, [index]: 0 }));
    setArticleEmpty((current) => ({ ...current, [index]: false }));
  };

  const fetchArticleOptions = async (index, q) => {
    // Descarta las respuestas que llegan fuera de orden: sin esto, la búsqueda de
    // "MAS" puede pisar a la de "MASCARA" si el servidor contesta más tarde.
    const seq = (articleSearchSeq.current[index] || 0) + 1;
    articleSearchSeq.current[index] = seq;
    const isCurrent = () => articleSearchSeq.current[index] === seq;

    setArticleLoading((current) => ({ ...current, [index]: true }));
    setArticleEmpty((current) => ({ ...current, [index]: false }));
    try {
      const data = await getDeliveryOrderBejermanArticles({ q, search: q, limit: 8, companyKey: effectiveCompanyKey });
      if (!isCurrent()) return;
      const items = Array.isArray(data?.items) ? data.items : [];
      setArticleUnavailable(Boolean(data?.unavailable));
      setArticleOptions((current) => ({ ...current, [index]: items }));
      setArticleActiveIndex((current) => ({ ...current, [index]: 0 }));
      setArticleEmpty((current) => ({ ...current, [index]: items.length === 0 }));
    } catch {
      if (!isCurrent()) return;
      setArticleUnavailable(true);
      setArticleOptions((current) => ({ ...current, [index]: [] }));
      setArticleActiveIndex((current) => ({ ...current, [index]: 0 }));
      setArticleEmpty((current) => ({ ...current, [index]: true }));
    } finally {
      if (isCurrent()) {
        setArticleLoading((current) => ({ ...current, [index]: false }));
      }
    }
  };

  const searchArticles = (index, value) => {
    if (readOnlyItems) return;
    setPartidaScanWarnings({});
    updateItem(index, {
      articleCode: "",
      articleName: value,
      description: value,
      partida: "",
      partidaExpirationDate: "",
      stockDepositCode: depositCode,
      stockAvailableQuantity: "",
      stockCheckedAt: "",
      articleRequiresPartida: null,
      partidas: [emptyPartida("1", depositCode)],
    });
    setArticleStock((current) => ({ ...current, [index]: null }));
    window.clearTimeout(articleSearchTimers.current[index]);

    const q = clean(value);
    if (q.length < ARTICLE_SEARCH_MIN_CHARS) {
      // Invalida cualquier búsqueda en vuelo para que no repueble el listado.
      articleSearchSeq.current[index] = (articleSearchSeq.current[index] || 0) + 1;
      closeArticleOptions(index);
      setArticleLoading((current) => ({ ...current, [index]: false }));
      return;
    }

    articleSearchTimers.current[index] = window.setTimeout(() => {
      void fetchArticleOptions(index, q);
    }, ARTICLE_SEARCH_DEBOUNCE_MS);
  };

  const loadArticleStock = async (index, articleCode, requestedDepositCode = depositCode) => {
    const code = clean(articleCode);
    const selectedDeposit = clean(requestedDepositCode).toUpperCase() || defaultDepositForDeliveryType(form.deliveryType);
    if (!code) {
      setArticleStock((current) => ({ ...current, [index]: null }));
      return;
    }
    setArticleStock((current) => ({
      ...current,
      [index]: { items: [], loading: true, unavailable: false, warning: "", depositCode: selectedDeposit },
    }));
    try {
      const data = await getDeliveryOrderBejermanArticleStock({
        articleCode: code,
        limit: DELIVERY_ORDER_STOCK_LOTS_LIMIT,
        companyKey: effectiveCompanyKey,
        deliveryType: form.deliveryType,
        depositCode: selectedDeposit,
        // Al editar, los NS de esta misma orden no cuentan como reservados por otra.
        orderId: initialOrder?.id,
      });
      const unavailable = Boolean(data?.unavailable);
      setArticleStock((current) => ({
        ...current,
        [index]: {
          items: Array.isArray(data?.items) ? data.items : [],
          loading: false,
          unavailable,
          truncated: Boolean(data?.truncated),
          warning: clean(data?.warning) || (
            unavailable
              ? `No se pudieron consultar ${isRental ? "los NS" : "las partidas"} de Bejerman. Reintentá en unos minutos.`
              : ""
          ),
          depositCode: clean(data?.depositCode) || selectedDeposit,
        },
      }));
    } catch (err) {
      setArticleStock((current) => ({
        ...current,
        [index]: {
          items: [],
          loading: false,
          unavailable: true,
          warning: bejermanLookupErrorMessage(
            err,
            `No se pudieron consultar ${isRental ? "los NS" : "las partidas"} de Bejerman.`,
          ),
          depositCode: selectedDeposit,
        },
      }));
    }
  };

  useEffect(() => {
    form.items.forEach((item, index) => {
      const articleCode = clean(item.articleCode);
      // Un renglón que ya trae partidas muestra el bloque abierto sin pasar por openPartidas:
      // sin esto el panel de sugerencias arranca vacío al editar una orden ya cargada.
      const partidasVisible = partidasRequired || partidasOpenByDefault || activePartidas(item).length > 0;
      if (articleCode && partidasVisible) {
        void loadArticleStock(index, articleCode, clean(item.stockDepositCode) || depositCode);
      }
    });
  }, [initialOrder?.id, partidasRequired, partidasOpenByDefault, effectiveCompanyKey, depositCode]);

  const changeDeposit = (event) => {
    if (depositLocked) return;
    const nextDeposit = clean(event.target.value).toUpperCase() || defaultDepositForDeliveryType(form.deliveryType);
    setDepositCode(nextDeposit);
    setAllItemDeposits(nextDeposit);
    setArticleStock({});
    setPartidaScanWarnings({});
    form.items.forEach((item, index) => {
      if ((partidasRequired || partidasOpenByItem[index]) && clean(item.articleCode)) {
        void loadArticleStock(index, item.articleCode, nextDeposit);
      }
    });
  };

  const chooseArticle = (index, article) => {
    if (readOnlyItems) return;
    setPartidaScanWarnings({});
    const articleCode = clean(article?.code);
    const existingLegend = form.items.find(
      (it, idx) => idx !== index && articleCode && clean(it.articleCode).toUpperCase() === articleCode.toUpperCase() && clean(it.remitoArticleLegend)
    )?.remitoArticleLegend || "";
    const articleName = clean(article?.name || article?.description || articleCode);
    const articleRequiresPartida = deliveryOrderItemRequiresPartida(article);
    updateItem(index, {
      articleCode,
      articleName,
      description: clean(article?.description) || articleName || articleCode,
      remitoArticleLegend: existingLegend || clean(form.items[index]?.remitoArticleLegend),
      partida: "",
      partidaExpirationDate: "",
      stockDepositCode: depositCode,
      stockAvailableQuantity: "",
      stockCheckedAt: "",
      articleRequiresPartida,
      partidas: [emptyPartida("1", depositCode)],
    });
    closeArticleOptions(index);
    setArticleStock((current) => ({ ...current, [index]: null }));
    if (partidasRequired || partidasOpenByItem[index]) {
      void loadArticleStock(index, articleCode, depositCode);
    }
  };

  // Mientras busca, el listado anterior queda oculto detrás de "Buscando artículos...":
  // navegarlo a ciegas con las flechas terminaría eligiendo un artículo que no se ve.
  const articleOptionsFor = (index) =>
    readOnlyItems || articleLoading[index] ? [] : articleOptions[index] || [];

  // El índice guardado puede quedar fuera de rango si llegó una tanda más corta.
  const articleActiveFor = (index, options) =>
    options.length ? Math.min(Math.max(articleActiveIndex[index] || 0, 0), options.length - 1) : 0;

  const handleArticleSearchKeyDown = (event, index) => {
    const options = articleOptionsFor(index);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (!options.length) return;
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = (articleActiveFor(index, options) + step + options.length) % options.length;
      setArticleActiveIndex((current) => ({ ...current, [index]: next }));
      return;
    }
    if (event.key === "Escape") {
      if (!options.length) return;
      event.preventDefault();
      closeArticleOptions(index);
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      if (options.length) chooseArticle(index, options[articleActiveFor(index, options)]);
      return;
    }
    // Tab no se cancela: elige lo resaltado y sigue al campo siguiente.
    if (event.key === "Tab" && options.length) {
      chooseArticle(index, options[articleActiveFor(index, options)]);
    }
  };

  const chooseLot = (itemIndex, partidaIndex, lot) => {
    clearPartidaScanWarning(itemIndex, partidaIndex);
    const item = form.items[itemIndex] || {};
    const requested = quantityNumber(item.quantity, 1);
    const currentRows = item.partidas || [];
    const assignedOther = currentRows.reduce(
      (sum, row, index) => sum + (index === partidaIndex ? 0 : quantityNumber(row.assignedQuantity, 0)),
      0
    );
    const remaining = Math.max(0, requested - assignedOther);
    const available = lotAvailableQuantity(lot);
    const assigned = available > 0 ? Math.min(remaining || requested, available) : remaining || requested;

    // Si después de asignar esta partida todavía quedan cantidades pendientes,
    // agregar automáticamente una fila vacía para que el usuario pueda seguir
    // seleccionando sin tener que hacer clic en "Agregar partida" cada vez.
    const remainingAfterChoice = remaining - assigned;
    if (remainingAfterChoice > QUANTITY_TOLERANCE) {
      const draft = lotDraft(lot, assigned, depositCode);
      const nextRows = currentRows.map((row, index) =>
        index === partidaIndex ? { ...row, ...draft } : row
      );
      const nextEmptyIndex = nextRows.findIndex((row, index) => index !== partidaIndex && !clean(row.partida));
      let nextFocusIndex;
      if (nextEmptyIndex >= 0) {
        nextFocusIndex = nextEmptyIndex;
      } else {
        nextFocusIndex = nextRows.length;
        nextRows.push(emptyPartida(String(remainingAfterChoice), clean(lot?.stockDepositCode || lot?.depositCode) || clean(item.stockDepositCode) || depositCode));
      }
      setForm((current) => ({
        ...current,
        items: current.items.map((currentItem, index) =>
          index === itemIndex ? { ...currentItem, partidas: nextRows } : currentItem
        ),
      }));
      focusPartidaInput(itemIndex, nextFocusIndex);
    } else {
      updatePartida(itemIndex, partidaIndex, lotDraft(lot, assigned, depositCode));
    }
  };

  const buildPartidasPayloadForItem = (item) =>
    activePartidas(item).map((row, rowIndex) => ({
      id: clean(row.id) || null,
      ingresoId: clean(row.ingresoId) ? Number(row.ingresoId) : null,
      deviceId: clean(row.deviceId) ? Number(row.deviceId) : null,
      partida: clean(row.partida),
      assignedQuantity: quantityOf(row.assignedQuantity),
      partidaExpirationDate: clean(row.partidaExpirationDate) || null,
      stockDepositCode: clean(row.stockDepositCode) || depositCode || null,
      stockAvailableQuantity: decimalTextOrNull(row.stockAvailableQuantity),
      stockCheckedAt: clean(row.stockCheckedAt) || null,
      sortOrder: rowIndex,
    }));

  const validateItems = (items, { requirePartidas = false } = {}) => {
    if (isRental && !items.length) return "Cargue al menos un artículo de alquiler.";
    for (let index = 0; index < items.length; index += 1) {
      const item = items[index];
      const description = clean(item.description) || clean(item.articleName) || clean(item.articleCode);
      if (!description) return `El renglón ${index + 1} necesita un detalle.`;
      if (isRental && !clean(item.articleCode)) return `El renglón ${index + 1} de alquiler necesita un artículo Bejerman.`;
      const total = quantityNumber(item.quantity, 0);
      if (total <= 0) return `La cantidad del renglón ${index + 1} debe ser mayor a cero.`;
      if (canEditItemDiscounts) {
        const discount = discountNumber(item.discountPercent);
        if (discount === null || discount < 0 || discount > 100) return `El descuento del renglón ${index + 1} debe estar entre 0 y 100.`;
      }
      const rows = activePartidas(item);
      if (!rows.length) {
        if (deliveryOrderItemCanOmitPartida({ deliveryType: form.deliveryType }, item)) continue;
        if (requirePartidas) return isRental ? `Faltan NS del renglón ${index + 1}.` : `Complete las partidas del renglón ${index + 1}.`;
        continue;
      }
      let assigned = 0;
      const seenPartidas = new Set();
      for (const row of rows) {
        const rowPartida = clean(row.partida);
        if (!rowPartida || quantityNumber(row.assignedQuantity, 0) <= 0) {
          return isRental
            ? `Cada NS del renglón ${index + 1} necesita número y cantidad.`
            : `Cada partida del renglón ${index + 1} necesita número y cantidad.`;
        }
        const rowPartidaKey = rowPartida.toLowerCase();
        if (seenPartidas.has(rowPartidaKey)) {
          return isRental
            ? `El NS ${rowPartida} ya está cargado en el renglón ${index + 1}.`
            : `La partida ${rowPartida} ya está cargada en el renglón ${index + 1}.`;
        }
        seenPartidas.add(rowPartidaKey);
        const stockState = articleStock[index];
        const stockLots = Array.isArray(stockState?.items) ? stockState.items : [];
        if (clean(item.articleCode) && stockState && !stockState.loading && !stockState.unavailable) {
          const { lot: matchingLot, missing } = deliveryOrderFindStockLot(stockLots, rowPartida, {
            truncated: stockState.truncated,
          });
          if (missing) {
            return isRental
              ? `NS sin stock en STL: ${rowPartida}.`
              : `La partida ${rowPartida} no figura para este artículo en el depósito seleccionado.`;
          }
          // Sin lote, la partida quedó afuera de un listado recortado: la valida el guardado.
          if (matchingLot) {
            const blockReason = deliveryOrderRentalLotBlockReason(matchingLot);
            if (blockReason) return blockReason;
            if (quantityNumber(row.assignedQuantity, 0) - lotAvailableQuantity(matchingLot) > QUANTITY_TOLERANCE) {
              return isRental
                ? `NS sin stock suficiente en STL: ${rowPartida}.`
                : `La partida ${rowPartida} no tiene stock suficiente en el depósito seleccionado.`;
            }
          }
        }
        assigned += quantityNumber(row.assignedQuantity, 0);
      }
      if (Math.abs(assigned - total) > QUANTITY_TOLERANCE) {
        return isRental
          ? `La suma de los NS del renglón ${index + 1} debe ser igual a ${formatQuantity(total)}.`
          : `La suma de las partidas del renglón ${index + 1} debe ser igual a ${formatQuantity(total)}.`;
      }
    }
    return "";
  };

  const buildItemsPayload = () =>
    form.items
      .map((item, index) => {
        const description = clean(item.description) || clean(item.articleName) || clean(item.articleCode);
        const partidas = buildPartidasPayloadForItem(item);
        return {
          id: clean(item.id) || null,
          ingresoId: clean(item.ingresoId) ? Number(item.ingresoId) : null,
          deviceId: clean(item.deviceId) ? Number(item.deviceId) : null,
          articleCode: clean(item.articleCode) || null,
          articleName: clean(item.articleName) || null,
          articleRequiresPartida: deliveryOrderItemRequiresPartida(item),
          description,
          remitoArticleLegend: clean(item.remitoArticleLegend) || null,
          quantity: quantityOf(item.quantity),
          unitPrice: decimalTextOrNull(item.unitPrice),
          priceCurrency: normalizePriceCurrency(item.priceCurrency, form.priceCurrency),
          ...(canEditItemDiscounts ? { discountPercent: decimalTextOrNull(item.discountPercent) || "0" } : {}),
          partida: partidas.length ? null : clean(item.partida) || null,
          partidaExpirationDate: partidas.length ? null : clean(item.partidaExpirationDate) || null,
          stockDepositCode: partidas.length ? null : clean(item.stockDepositCode) || depositCode || null,
          stockAvailableQuantity: partidas.length ? null : decimalTextOrNull(item.stockAvailableQuantity),
          stockCheckedAt: partidas.length ? null : clean(item.stockCheckedAt) || null,
          sortOrder: index,
          partidas,
        };
      })
      .filter((item) => item.description);

  const buildPartidasPayload = () =>
    form.items.map((item) => ({
      itemId: clean(item.id),
      partidas: buildPartidasPayloadForItem(item),
    }));

  const saveOrder = async (event) => {
    event.preventDefault();
    const validationError = validateItems(form.items, {
      requirePartidas: partidasRequired || (isPartidasMode && partidasSubmitRequiresAll),
    });

    if (validationError) {
      setError(validationError);
      return;
    }

    if (isPartidasMode) {
      const partidasPayload = buildPartidasPayload();
      if (partidasPayload.some((item) => !item.itemId)) {
        setError("No se pueden guardar partidas porque falta el identificador de un renglón.");
        return;
      }
      setSaving(true);
      setError("");
      try {
        const saved = await onPartidasSubmit(partidasPayload);
        if (onCreated) onCreated(saved);
      } catch (err) {
        setError(err?.message || "No se pudieron guardar las partidas.");
      } finally {
        setSaving(false);
      }
      return;
    }

    const customer = customerById.get(String(form.customerId));
    const items = buildItemsPayload();
    const rawPedido = clean(form.rawPedido) || items.map((item) => item.description).join("\n");
    if (!clean(form.customerName)) {
      setError("Cliente en remito es requerido.");
      return;
    }
    if (!clean(form.companyKey)) {
      setError("Empresa Bejerman es requerida.");
      return;
    }
    if (!rawPedido || !items.length) {
      setError("Cargue al menos un renglón de artículo o detalle.");
      return;
    }
    const isSwap = isSwapOrder(form.deliveryType);
    if (isSwap && !form.customerId) {
      setError("El cambio de equipos necesita un cliente registrado: los equipos que se reciben tienen que estar a su nombre.");
      return;
    }
    if (isSwap && !form.receivedDevices.length) {
      setError("Elegí al menos un equipo que se recibe en parte de pago.");
      return;
    }

    const effectiveSellerCode = isRental ? RENTAL_SELLER_CODE : normalizeSellerCode(form.sellerCode);
    const payload = {
      customerId: form.customerId ? Number(form.customerId) : null,
      customerName: clean(form.customerName),
      bejermanCustomerCode: customer?.cod_empresa || initialOrder?.bejermanCustomerCode || "",
      deliveryType: form.deliveryType,
      remitoGeneralLegend: clean(form.remitoGeneralLegend) || null,
      ...(canEditPlanningStatus ? { status: form.status } : {}),
      priority: form.priority,
      sellerName: sellerNameForCode(effectiveSellerCode, form.sellerName),
      sellerCode: effectiveSellerCode,
      orderDate: form.orderDate,
      companyKey: effectiveCompanyKey,
      operationCompanyLabel: clean(form.operationCompanyLabel),
      priceCurrency: form.priceCurrency === "USD" ? "USD" : "ARS",
      rawPedido,
      commercialExchangeRate: clean(form.commercialExchangeRate) || null,
      commercialCondition: clean(form.commercialCondition) || null,
      items,
      ...(isSwap
        ? {
          receivedDevices: form.receivedDevices.map((device) => ({
            ingresoId: Number(device.ingresoId),
            destino: clean(device.destino) || null,
            numeroInternoMg: clean(device.destino) === "mg" ? clean(device.numeroInternoMg) : "",
          })),
        }
        : {}),
    };

    setSaving(true);
    setError("");
    try {
      const saved = isEdit
        ? await patchDeliveryOrder(initialOrder.id, payload)
        : await postDeliveryOrder(payload);
      if (!isEdit) {
        const resetForm = initialForm(currentUserSellerCode);
        setForm(resetForm);
        setDepositCode(depositFromForm(resetForm));
        setCustomerSearchOpen(false);
        setArticleOptions({});
        setArticleActiveIndex({});
        setArticleLoading({});
        setArticleEmpty({});
        setArticleStock({});
        setArticleUnavailable(false);
        setBulkPartidasOpenByItem({});
        setRentalSearch("");
        setRentalEquipment({ items: [], loading: false, unavailable: false, warning: "" });
      }
      if (onCreated) onCreated(saved);
    } catch (err) {
      setError(err?.message || (isEdit ? "No se pudo guardar la entrega." : "No se pudo crear la entrega."));
    } finally {
      setSaving(false);
    }
  };

  const hasPartidaQuantityMismatch = form.items.some((item) => partidaStats(item).mismatch);

  return (
    <form onSubmit={saveOrder} className={compact ? "space-y-4" : "space-y-5"}>
      {error && <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Concepto</span>
          <select
            value={form.deliveryType}
            onChange={update("deliveryType")}
            className="h-10 w-full rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
          >
            <option value="sale">Venta</option>
            <option value="swap">Cambio de equipos (venta con parte de pago)</option>
            <option value="rental">Alquiler</option>
            <option value="demo">Demo</option>
          </select>
        </label>

        <label className="relative text-sm md:col-span-2">
          <span className="mb-1 block text-xs uppercase text-gray-500">Cliente</span>
          <input
            ref={customerSearchRef}
            value={form.customerSearch}
            required={!clean(form.customerName)}
            onInvalid={(event) => {
              event.target.setCustomValidity("Elegí un cliente de la lista.");
            }}
            onFocus={() => {
              if (readOnlyHeader) return;
              setCustomerSearchOpen(true);
              setCustomerActiveIndex(0);
            }}
            onKeyDown={handleCustomerSearchKeyDown}
            onChange={(event) => {
              if (readOnlyHeader) return;
              setForm((current) => ({
                ...current,
                customerId: "",
                customerSearch: event.target.value,
                // Sin cliente elegido no hay equipos recibidos: tienen que ser suyos.
                receivedDevices: [],
              }));
              setCustomerActiveIndex(0);
              setCustomerSearchOpen(true);
            }}
            className="h-10 w-full rounded border px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={loadingCustomers || headerDisabled}
          />
          {!readOnlyHeader && customerSearchOpen && (
            <div className="absolute z-30 mt-1 max-h-64 w-full overflow-y-auto rounded border bg-white shadow-lg">
              {filteredCustomers.length ? (
                filteredCustomers.map((customer, customerIndex) => (
                  <button
                    key={customer.id}
                    type="button"
                    ref={customerIndex === customerActiveIndex ? keepOptionVisible : null}
                    onMouseDown={(event) => event.preventDefault()}
                    onMouseEnter={() => setCustomerActiveIndex(customerIndex)}
                    onClick={() => selectCustomer(customer)}
                    className={`w-full px-3 py-2 text-left text-sm ${customerIndex === customerActiveIndex ? "bg-slate-100" : "hover:bg-gray-50"}`}
                  >
                    <span className="block truncate font-medium">{customer.razon_social || customer.nombre}</span>
                    <span className="block truncate text-xs text-gray-500">
                      {customerDisplayMeta(customer)}
                    </span>
                  </button>
                ))
              ) : (
                <div className="px-3 py-2 text-xs text-gray-500">Sin coincidencias.</div>
              )}
            </div>
          )}
        </label>

        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Cliente en remito</span>
          <input
            ref={customerNameRef}
            value={form.customerName}
            onChange={update("customerName")}
            onInvalid={(event) => {
              event.target.setCustomValidity("Completá el nombre que va impreso en el remito.");
            }}
            onKeyDown={suppressEnterSubmit}
            className="h-10 w-full rounded border px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
            required
          />
        </label>

        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Vendedor</span>
          <select
            value={form.sellerCode}
            onChange={changeSeller}
            className="h-10 w-full rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled || isRental}
          >
            {sellerOptions.map((seller) => (
              <option key={seller.code} value={seller.code}>
                {seller.label}
              </option>
            ))}
          </select>
          <span className="mt-1 block truncate text-xs text-gray-500">
            {isRental ? "Alquiler usa ADM." : sellerNameForCode(form.sellerCode, form.sellerName) || "Sin código."}
          </span>
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Fecha</span>
          <input
            type="date"
            value={form.orderDate}
            onChange={update("orderDate")}
            className="h-10 w-full rounded border px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
            required
          />
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Empresa Bejerman</span>
          <select
            value={form.companyKey}
            onChange={update("companyKey")}
            className="h-10 w-full rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
            required
          >
            {BEJERMAN_COMPANIES.map((company) => (
              <option key={company.key} value={company.key}>
                {company.label}
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Prioridad</span>
          <select
            value={form.priority}
            onChange={update("priority")}
            className="h-10 w-full rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
          >
            <option value="normal">Normal</option>
            <option value="urgente">Urgente</option>
          </select>
        </label>
        {canEditPlanningStatus && (
          <label className="text-sm">
            <span className="mb-1 block text-xs uppercase text-gray-500">Estado</span>
            <select
              value={form.status}
              onChange={update("status")}
              className="h-10 w-full rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
              disabled={headerDisabled}
            >
              {Object.entries(PLANNING_STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">TC</span>
          <input
            value={form.commercialExchangeRate}
            onChange={update("commercialExchangeRate")}
            onKeyDown={suppressEnterSubmit}
            className="h-10 w-full rounded border px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
          />
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Moneda default</span>
          <select
            value={form.priceCurrency}
            onChange={update("priceCurrency")}
            className="h-10 w-full rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
          >
            <option value="ARS">$</option>
            <option value="USD">U$S</option>
          </select>
        </label>
        <div className="rounded border bg-gray-50 px-3 py-2 text-sm text-gray-700">
          <span className="mb-1 block text-xs uppercase text-gray-500">Perfil</span>
          <span>{REMITO_PROFILE_BY_TYPE[form.deliveryType] || "-"}</span>
        </div>
        <label className="text-sm xl:col-span-2">
          <span className="mb-1 block text-xs uppercase text-gray-500">Condición</span>
          <input
            value={form.commercialCondition}
            onChange={update("commercialCondition")}
            onKeyDown={suppressEnterSubmit}
            className="h-10 w-full rounded border px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
          />
        </label>
        <label className="text-sm xl:col-span-2">
          <span className="mb-1 block text-xs uppercase text-gray-500">Leyenda general en remito</span>
          <input
            value={form.remitoGeneralLegend}
            onChange={update("remitoGeneralLegend")}
            onKeyDown={suppressEnterSubmit}
            placeholder={isRental ? "Se entrega en alquiler" : "Leyenda opcional al inicio del remito"}
            className="h-10 w-full rounded border px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
            disabled={headerDisabled}
          />
          {isRental && (
            <span className="mt-1 block text-xs text-gray-500">
              Por defecto: &quot;Se entrega en alquiler&quot;. Se imprime una sola vez arriba de todo en cada remito.
            </span>
          )}
        </label>
      </div>

      {isSwapOrder(form.deliveryType) && !isPartidasMode ? (
        <DeliveryOrderSwapDevices
          customerId={form.customerId}
          companyKey={effectiveCompanyKey}
          orderId={initialOrder?.id || ""}
          value={form.receivedDevices}
          onChange={(next) => setForm((current) => ({ ...current, receivedDevices: next }))}
          disabled={headerDisabled}
          items={form.items}
          remitoGeneralLegend={form.remitoGeneralLegend}
        />
      ) : null}

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-sm font-semibold text-gray-900">
            {isRental
              ? "Artículos de alquiler"
              : isSwapOrder(form.deliveryType)
                ? "Equipos y artículos que entregamos (venta)"
                : "Artículos"}
          </h3>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-xs text-gray-600">
              <span className="uppercase">Depósito</span>
              <select
                value={depositCode}
                onChange={changeDeposit}
                className="h-8 min-w-[92px] rounded border bg-white px-2 text-sm text-gray-900 disabled:bg-gray-100 disabled:text-gray-600"
                disabled={saving || depositLocked || isRental || loadingDeposits || !form.companyKey}
              >
                {depositOptions.map((option) => (
                  <option key={option.code} value={option.code}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
        {depositWarning && (
          <div className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            {depositWarning}
          </div>
        )}
        {articleUnavailable && (
          <div className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            Catálogo Bejerman no disponible. Se puede cargar texto libre.
          </div>
        )}

        {isRental && (
          <div className="rounded border bg-gray-50 p-3">
            <label className="block text-sm">
              <span className="mb-1 block text-xs uppercase text-gray-500">Atajo: agregar equipo disponible ahora</span>
              <input
                value={rentalSearch}
                onChange={(event) => setRentalSearch(event.target.value)}
                onKeyDown={suppressEnterSubmit}
                placeholder="OS, serie, MG, modelo o artículo"
                className="h-10 w-full rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
                disabled={itemDisabled}
              />
            </label>
            {rentalEquipment.warning && (
              <div className="mt-2 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                {rentalEquipment.warning}
              </div>
            )}
            {rentalEquipment.loading ? (
              <div className="mt-3 text-sm text-gray-500">Consultando equipos en Estantería de Alquiler...</div>
            ) : (
              <div className="mt-3 grid gap-2 md:grid-cols-2">
                {(rentalEquipment.items || [])
                  .filter((option) => !selectedRentalIngresoIds.has(rentalEquipmentKey(option)))
                  .slice(0, 12)
                  .map((option) => (
                    <button
                      key={`${option.ingresoId}-${option.deviceId}`}
                      type="button"
                      onClick={() => addRentalEquipment(option)}
                      className="rounded border bg-white px-3 py-2 text-left text-sm hover:bg-gray-50 disabled:opacity-50"
                      disabled={itemDisabled}
                    >
                      <span className="block font-semibold text-gray-900">{option.sourceReference || (option.ingresoId ? formatServiceOrderReference(option.ingresoId) : option.equipmentInternalNumber || option.equipmentSerial)}</span>
                      <span className="mt-0.5 block text-gray-700">{option.equipmentDetail || option.equipmentModel}</span>
                      <span className="mt-1 block text-xs text-gray-500">
                        Serie/partida {option.partida || option.equipmentSerial || "-"} · Artículo {option.articleCode || "-"} · STL {formatQuantity(option.stockAvailableQuantity, 0)}
                      </span>
                    </button>
                  ))}
                {!rentalEquipment.loading &&
                  (rentalEquipment.items || []).filter((option) => !selectedRentalIngresoIds.has(rentalEquipmentKey(option))).length === 0 && (
                    <div className="rounded border bg-white px-3 py-2 text-sm text-gray-500">Sin equipos seleccionables para el filtro actual.</div>
                  )}
              </div>
            )}
          </div>
        )}

        {form.items.map((item, index) => {
          const stats = partidaStats(item);
          const lotWordSingular = isRental ? "NS" : "partida";
          const canOmitPartida = deliveryOrderItemCanOmitPartida({ deliveryType: form.deliveryType }, item) && !stats.hasRows;
          const partidaQuantityMessage = stats.mismatch
            ? `La suma de las cantidades por ${lotWordSingular} debe ser igual a la cantidad del artículo (${stats.total}).`
            : "";
          const stockState = articleStock[index];
          const stockLots = Array.isArray(stockState?.items) ? stockState.items : [];
          // Un NS puede tener stock en STL y no poder alquilarse (figura alquilado, fuera de la
          // estantería, sin alta): no se ofrece, se lista aparte con el motivo.
          const { usable: usableStockLots, blocked: blockedStockLots } = deliveryOrderSplitRentalLots(stockLots);
          const partidaRows = item.partidas || [emptyPartida()];
          const suggestedPartidaIndex = Math.max(0, partidaRows.length - 1);
          const suggestedRow = partidaRows[suggestedPartidaIndex];
          const suggestedPartidaQuery = clean(suggestedRow?.partida).toLowerCase();
          // Las sugerencias son para completar la fila en curso: si su NS ya quedó resuelto contra
          // el stock (atajo o clic en la sugerencia) sobra ofrecer justo el que ya está elegido.
          const suggestedRowResolved = Boolean(suggestedPartidaQuery && clean(suggestedRow?.stockCheckedAt));
          const usedPartidas = deliveryOrderUsedPartidaKeys(
            form.items,
            index,
            suggestedPartidaIndex,
            stockState?.depositCode || depositCode,
          );
          const visibleStockLots = suggestedRowResolved
            ? []
            : usableStockLots.filter((lot) => {
                const lotPartida = clean(lot?.partida).toLowerCase();
                if (lotPartida && usedPartidas.has(lotPartida)) return false;
                if (!suggestedPartidaQuery) return true;
                return lotLabel(lot).toLowerCase().includes(suggestedPartidaQuery);
              });
          const partidasOpen = !canOmitPartida && (partidasRequired || Boolean(partidasOpenByItem[index]) || stats.hasRows);
          // Una reparación no elige partidas del stock, y un artículo sin partida no tiene qué cargar.
          const bulkPartidasAvailable = !canOmitPartida && !isFixedEquipmentPartida;
          const bulkPartidasOpen = bulkPartidasAvailable && Boolean(bulkPartidasOpenByItem[index]);
          return (
            <div key={item.id || index} className="rounded border bg-gray-50 p-2">
              <div className={`grid grid-cols-1 gap-2 ${canEditItemDiscounts ? "lg:grid-cols-[72px_minmax(240px,1.6fr)_minmax(200px,1fr)_96px_66px_72px_38px]" : "lg:grid-cols-[72px_minmax(240px,1.6fr)_minmax(200px,1fr)_96px_66px_38px]"}`}>
                <input
                  value={item.quantity}
                  onChange={(event) => updateItem(index, { quantity: event.target.value })}
                  onKeyDown={suppressEnterSubmit}
                  placeholder="Cant."
                  className={`rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600 ${stats.mismatch ? "border-red-400 text-red-900 focus:outline-red-500" : ""}`}
                  disabled={itemDisabled}
                />
                <div className="relative">
                  <input
                    value={item.articleCode || item.articleName}
                    onChange={(event) => searchArticles(index, event.target.value)}
                    onKeyDown={(event) => handleArticleSearchKeyDown(event, index)}
                    placeholder="Buscar por código o detalle"
                    className="w-full rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
                    disabled={itemDisabled}
                  />
                  {item.articleCode && (
                    <p className="mt-1 truncate text-[11px] text-gray-500">{item.articleName || item.articleCode}</p>
                  )}
                  {articleLoading[index] && (
                    <div className="absolute z-30 mt-1 w-full rounded border bg-white px-3 py-2 text-xs text-gray-500 shadow-lg">
                      Buscando artículos...
                    </div>
                  )}
                  {!readOnlyItems && !articleLoading[index] && (articleOptions[index] || []).length > 0 && (
                    <div className="absolute z-30 mt-1 max-h-56 w-full overflow-y-auto rounded border bg-white shadow-lg">
                      {(articleOptions[index] || []).map((article, optionIndex) => {
                        const optionActive = optionIndex === articleActiveFor(index, articleOptions[index] || []);
                        return (
                          <button
                            key={`${article.code || article.id || ""}-${article.name || article.description || ""}`}
                            type="button"
                            ref={optionActive ? keepOptionVisible : null}
                            onMouseDown={(event) => event.preventDefault()}
                            onMouseEnter={() => setArticleActiveIndex((current) => ({ ...current, [index]: optionIndex }))}
                            onClick={() => chooseArticle(index, article)}
                            className={`block w-full border-b px-3 py-2 text-left text-sm ${optionActive ? "bg-slate-100" : "hover:bg-gray-50"}`}
                            disabled={saving}
                          >
                            <span className="block font-mono text-xs text-sky-700">{article.code || "Sin código"}</span>
                            <span className="block truncate text-gray-900">{article.name || article.description || "-"}</span>
                            {article.description && article.description !== article.name && (
                              <span className="mt-0.5 block line-clamp-2 text-xs text-gray-500">{article.description}</span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  )}
                  {!articleLoading[index] && articleEmpty[index] && (
                    <div className="absolute z-30 mt-1 w-full rounded border bg-white px-3 py-2 text-xs text-gray-500 shadow-lg">
                      Sin coincidencias en Bejerman.
                    </div>
                  )}
                </div>
                <textarea
                  value={item.description}
                  onChange={(event) => updateItem(index, { description: event.target.value })}
                  placeholder="Detalle del renglón"
                  rows={2}
                  className="rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
                  disabled={itemDisabled}
                />
                <input
                  value={item.unitPrice}
                  onChange={(event) => updateItem(index, { unitPrice: event.target.value })}
                  onKeyDown={suppressEnterSubmit}
                  placeholder="Precio"
                  className="rounded border bg-white px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
                  disabled={itemDisabled}
                />
                <select
                  value={item.priceCurrency}
                  onChange={(event) => updateItem(index, { priceCurrency: event.target.value })}
                  className="rounded border bg-white px-2 py-2 disabled:bg-gray-100 disabled:text-gray-600"
                  disabled={itemDisabled}
                  aria-label="Moneda del precio"
                >
                  <option value="ARS">$</option>
                  <option value="USD">U$S</option>
                </select>
                {canEditItemDiscounts && (
                  <input
                    value={item.discountPercent}
                    onChange={(event) => updateItem(index, { discountPercent: event.target.value })}
                    onKeyDown={suppressEnterSubmit}
                    placeholder="Desc. %"
                    className="rounded border bg-white px-2 py-2 text-right disabled:bg-gray-100 disabled:text-gray-600"
                    disabled={itemDisabled}
                  />
                )}
                {!readOnlyItems ? (
                  <button
                    type="button"
                    onClick={() => removeItem(index)}
                    disabled={form.items.length <= 1}
                    className="rounded border bg-white px-3 py-2 text-sm hover:bg-gray-50 disabled:opacity-40"
                    aria-label="Quitar renglón"
                  >
                    X
                  </button>
                ) : (
                  <div aria-hidden="true" />
                )}
              </div>

              <div className="mt-2">
                <label className="block text-xs text-gray-600">
                  <span className="font-medium text-gray-700">
                    {isRental ? "Accesorios del equipo (impreso en remito)" : "Leyenda / accesorios del artículo en remito"}
                  </span>
                  <input
                    value={item.remitoArticleLegend || ""}
                    onChange={(event) => updateItem(index, { remitoArticleLegend: event.target.value })}
                    onKeyDown={suppressEnterSubmit}
                    placeholder={isRental ? "Ej: Bolso, cable de alimentación, tubo corrugado, fuente" : "Aclaración o accesorios para este artículo"}
                    className="mt-1 h-9 w-full rounded border bg-white px-3 py-1.5 text-sm disabled:bg-gray-100 disabled:text-gray-600"
                    disabled={itemDisabled}
                  />
                  {isRental && item.articleCode && (
                    <span className="mt-0.5 block text-[11px] text-gray-500">
                      {clean(item.remitoArticleLegend) ? (
                        <>
                          Se imprimirá en el remito como:{" "}
                          <em>
                            Los siguientes equipos se entregan con: {clean(item.remitoArticleLegend)}
                          </em>{" "}
                          (se sincroniza entre renglones del mismo artículo).
                        </>
                      ) : (
                        "Opcional. Si se deja vacío, no se imprimirá ninguna leyenda para este artículo."
                      )}
                    </span>
                  )}
                  {!isRental && item.articleCode && clean(item.remitoArticleLegend) && (
                    <span className="mt-0.5 block text-[11px] text-gray-500">
                      Se imprimirá en el remito para este artículo (se sincroniza entre renglones del mismo artículo).
                    </span>
                  )}
                </label>
              </div>

              <div className="mt-2 rounded border border-gray-200 bg-white p-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-xs font-medium uppercase text-gray-500">{isRental ? "NS" : "Partidas"}</div>
                    {canOmitPartida ? (
                      <div className="mt-0.5 text-xs text-emerald-700">No requiere partida en Bejerman.</div>
                    ) : !partidasOpen && (
                      <div className="mt-0.5 text-xs text-gray-500">
                        {isRental ? "Opcional al crear la orden. Recepción deberá completar los NS antes de preparar." : "Opcional al crear la orden. Recepción deberá completarlas antes de preparar."}
                      </div>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className={`text-xs ${stats.valid ? "text-gray-600" : "text-red-700"}`}>
                      Asignado {stats.assigned} / {stats.total}
                      {stats.mismatch && stats.overNumber > 0 ? ` · Excede ${stats.over}` : ` · Pendiente ${stats.pending}`}
                    </div>
                    {bulkPartidasAvailable && (
                      <button
                        type="button"
                        onClick={() => toggleBulkPartidas(index)}
                        aria-pressed={bulkPartidasOpen}
                        className={`rounded border px-3 py-1.5 text-sm ${
                          bulkPartidasOpen ? "border-sky-300 bg-sky-100 text-sky-900" : "bg-white hover:bg-gray-50"
                        }`}
                        disabled={saving}
                      >
                        Carga masiva
                      </button>
                    )}
                    {!canOmitPartida && !partidasOpen ? (
                      <button type="button" onClick={() => openPartidas(index)} className="rounded border bg-white px-3 py-1.5 text-sm hover:bg-gray-50" disabled={saving}>
                        {isRental ? "Indicar NS" : "Indicar partidas"}
                      </button>
                    ) : (
                      !canOmitPartida && !partidasRequired && !stats.hasRows && (
                        <button type="button" onClick={() => closePartidas(index)} className="rounded border bg-white px-3 py-1.5 text-sm hover:bg-gray-50" disabled={saving}>
                          {isRental ? "Ocultar NS" : "Ocultar partidas"}
                        </button>
                      )
                    )}
                  </div>
                </div>
                {bulkPartidasOpen && (
                  <DeliveryOrderPartidasMasivas
                    items={form.items}
                    itemIndex={index}
                    deliveryType={form.deliveryType}
                    companyKey={effectiveCompanyKey}
                    depositCode={isRental ? "STL" : clean(item.stockDepositCode) || depositCode}
                    orderId={initialOrder?.id || ""}
                    canAdjustQuantity={!readOnlyItems}
                    disabled={saving}
                    onApply={(filas, options) => applyBulkPartidas(index, filas, options)}
                    onClose={() => toggleBulkPartidas(index)}
                  />
                )}
                {partidasRequired && !stats.hasRows && !canOmitPartida && (
                  <div className="mt-2 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                    {isRental ? "Faltan NS para poder preparar o emitir el RTA." : "Complete las partidas faltantes para poder marcar la orden como preparada."}
                  </div>
                )}
                {partidasOpen && (
                  <>
                    {partidaQuantityMessage && (
                      <div className="mt-2 rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                        {partidaQuantityMessage}
                      </div>
                    )}
                    <div className="mt-2 space-y-2">
                      {partidaRows.map((row, partidaIndex) => {
                        const rowHasData = hasPartidaData(row);
                        const scanWarning = partidaScanWarnings[partidaInputKey(index, partidaIndex)];
                        return (
                          <div key={partidaIndex} className="space-y-1">
                            <div className="grid grid-cols-1 gap-2 lg:grid-cols-[minmax(170px,1fr)_100px_140px_95px_42px]">
                              <input
                                ref={(node) => {
                                  const key = partidaInputKey(index, partidaIndex);
                                  if (node) partidaInputRefs.current[key] = node;
                                  else delete partidaInputRefs.current[key];
                                }}
                                value={row.partida}
                                onChange={(event) => changePartidaValue(index, partidaIndex, event.target.value)}
                                onKeyDown={(event) => handlePartidaScanKeyDown(event, index, partidaIndex, stockLots)}
                                onBlur={() => handlePartidaBlur(index, partidaIndex, stockLots)}
                                placeholder={isRental ? "NS" : "Partida / serie"}
                                className={`h-10 w-full rounded border bg-white px-3 py-2 ${
                                  scanWarning ? "border-amber-400 focus:outline-amber-500" : ""
                                }`}
                                disabled={saving}
                              />
                              <input
                                value={row.assignedQuantity}
                                onChange={(event) => updatePartida(index, partidaIndex, { assignedQuantity: event.target.value })}
                                onKeyDown={suppressEnterSubmit}
                                placeholder="Cantidad"
                                className={`h-10 rounded border bg-white px-3 py-2 ${
                                  stats.mismatch && rowHasData ? "border-red-400 text-red-900 focus:outline-red-500" : ""
                                }`}
                                disabled={saving}
                              />
                              <input
                                type="date"
                                value={row.partidaExpirationDate}
                                onChange={(event) => updatePartida(index, partidaIndex, { partidaExpirationDate: event.target.value })}
                                className="h-10 rounded border bg-white px-3 py-2"
                                disabled={saving}
                              />
                              <input
                                value={row.stockAvailableQuantity}
                                onChange={(event) => updatePartida(index, partidaIndex, { stockAvailableQuantity: event.target.value })}
                                onKeyDown={suppressEnterSubmit}
                                placeholder="Stock"
                                className="h-10 rounded border bg-white px-3 py-2"
                                disabled={saving}
                              />
                              <button
                                type="button"
                                onClick={() => removePartida(index, partidaIndex)}
                                disabled={saving || (item.partidas || []).length <= 1}
                                className="rounded border bg-white px-3 py-2 text-sm hover:bg-gray-50 disabled:opacity-40"
                                aria-label="Quitar partida"
                              >
                                X
                              </button>
                            </div>
                            {scanWarning && <div className="text-xs text-amber-800">{scanWarning}</div>}
                          </div>
                        );
                      })}
                    </div>
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <button type="button" onClick={() => addPartida(index)} className="rounded border bg-white px-3 py-1.5 text-sm hover:bg-gray-50" disabled={saving}>
                          {isRental ? "Agregar NS" : "Agregar partida"}
                        </button>
                        {/* Después de una carga masiva, sacar una lista equivocada de a una X no es opción. */}
                        {stats.lots > 1 && (
                          <button
                            type="button"
                            onClick={() => clearPartidas(index)}
                            className="rounded border bg-white px-3 py-1.5 text-sm text-red-700 hover:bg-red-50"
                            disabled={saving}
                          >
                            {isRental ? `Quitar los ${stats.lots} NS` : `Quitar las ${stats.lots} partidas`}
                          </button>
                        )}
                      </div>
                      {item.articleCode && (
                        <button
                          type="button"
                          onClick={() => loadArticleStock(index, item.articleCode)}
                          className="rounded border border-sky-200 bg-white px-2 py-1 text-xs text-sky-800 hover:bg-sky-50"
                          disabled={saving || stockState?.loading}
                        >
                          {stockState?.loading ? "Consultando..." : isRental ? "Actualizar NS sugeridos" : "Actualizar partidas sugeridas"}
                        </button>
                      )}
                    </div>
                    {item.articleCode && (
                      <div className="mt-2 rounded border border-sky-100 bg-sky-50 px-3 py-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <div className="text-xs font-medium uppercase text-sky-900">{isRental ? "NS disponibles" : "Partidas disponibles"}</div>
                            {/* El contador va aparte del listado: con el NS ya cargado el filtro deja
                                una sola tarjeta a la vista y sin esto parece que hay uno solo en el depósito. */}
                            <div className="text-xs text-sky-700">
                              Depósito {stockState?.depositCode || depositCode}
                              {usableStockLots.length > 0
                                ? ` · ${usableStockLots.length} ${isRental ? (usableStockLots.length === 1 ? "disponible" : "disponibles") : "con stock"}`
                                : ""}
                            </div>
                          </div>
                        </div>
                        {stockState?.loading && (
                          <div className="mt-2 text-xs text-sky-800">Buscando partidas con stock positivo en {stockState?.depositCode || depositCode}...</div>
                        )}
                        {!stockState?.loading && stockState?.warning && (
                          <div className="mt-2 text-xs text-amber-800">{stockState.warning}</div>
                        )}
                        {!stockState?.loading && isFixedEquipmentPartida && (
                          <div className="mt-2 text-xs text-sky-800">
                            La partida de una reparación es la serie del equipo del cliente: no se
                            reemplaza por otra del depósito.
                          </div>
                        )}
                        {!stockState?.loading && !isFixedEquipmentPartida && visibleStockLots.length > 0 && (
                          <div className="mt-2 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
                            {visibleStockLots.slice(0, 12).map((lot) => (
                              <button
                                key={`${lot.partida}-${lotExpiration(lot)}-${lotAvailableQuantity(lot)}`}
                                type="button"
                                onClick={() => chooseLot(index, suggestedPartidaIndex, lot)}
                                className="rounded border border-sky-200 bg-sky-50 px-3 py-2 text-left text-xs text-gray-700 hover:bg-white"
                                disabled={saving}
                              >
                                <span className="block font-mono text-sm font-semibold">{lot.partida || "-"}</span>
                                <span className="mt-0.5 block">{lotLabel(lot)}</span>
                              </button>
                            ))}
                          </div>
                        )}
                        {!stockState?.loading && !isFixedEquipmentPartida && usableStockLots.length > 0 && visibleStockLots.length === 0 && (
                          <div className="mt-2 text-xs text-sky-800">
                            {suggestedRowResolved
                              ? `${isRental ? "El NS" : "La partida"} de este renglón ya está tomado del stock.`
                              : "Sin coincidencias para el filtro ingresado."}
                          </div>
                        )}
                        {!stockState?.loading && stockLots.length > 0 && usableStockLots.length === 0 && (
                          <div className="mt-2 text-xs text-amber-800">
                            Ninguno de los NS con stock en {stockState?.depositCode || depositCode} se puede alquilar.
                          </div>
                        )}
                        {/* Sin estos dos avisos el recuadro queda con el título solo, que se lee
                            como "no hay nada disponible" incluso cuando nunca se consultó. */}
                        {!stockState && (
                          <div className="mt-2 text-xs text-sky-800">
                            Todavía no se consultaron. Use "{isRental ? "Actualizar NS sugeridos" : "Actualizar partidas sugeridas"}".
                          </div>
                        )}
                        {stockState && !stockState.loading && !stockState.warning && stockLots.length === 0 && (
                          <div className="mt-2 text-xs text-amber-800">
                            Sin {isRental ? "NS" : "partidas"} con stock en {stockState.depositCode || depositCode} para este artículo.
                          </div>
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>
              {item.articleName && (
                <div className="mt-2 text-xs text-gray-600">Artículo seleccionado: {item.articleName}</div>
              )}
            </div>
          );
        })}
      </div>

      {!readOnlyItems && (
        <div className="flex justify-end">
          <button type="button" onClick={addItem} className="rounded border px-3 py-1.5 text-sm hover:bg-gray-50">
            Agregar renglón
          </button>
        </div>
      )}

      <label className="block text-sm">
        <span className="mb-1 block text-xs uppercase text-gray-500">Comentarios</span>
        <span className="mb-1 block text-xs text-gray-500">
          Instrucciones, referencias u observaciones generales que no corresponden a un renglón.
        </span>
        <textarea
          value={form.rawPedido}
          onChange={update("rawPedido")}
          rows={4}
          placeholder="Escribí aquí los comentarios de la entrega."
          className="w-full rounded border px-3 py-2 disabled:bg-gray-100 disabled:text-gray-600"
          disabled={headerDisabled}
        />
      </label>

      {/* Dentro de un modal el formulario es largo (cabecera + renglones + partidas): sin
          barra fija, el botón de guardar queda enterrado al final del scroll y no se ve. */}
      <div
        className={`flex justify-end gap-2 ${
          compact ? "sticky bottom-0 z-10 -mx-1 border-t bg-white px-1 py-3" : ""
        }`}
      >
        {onCancel && (
          <button type="button" className="rounded border px-4 py-2 text-sm hover:bg-gray-50" onClick={onCancel} disabled={saving}>
            Cancelar
          </button>
        )}
        <button type="submit" className="btn" disabled={saving || (!isPartidasMode && loadingCustomers) || hasPartidaQuantityMismatch}>
          {saving ? (isPartidasMode || isEdit ? "Guardando..." : "Creando...") : submitLabel || (isEdit ? "Guardar cambios" : "Crear entrega")}
        </button>
      </div>
    </form>
  );
}
