import { useEffect, useMemo, useRef, useState } from "react";
import {
  deliveryOrderInvoicePdfUrl,
  getBlob,
  getDeliveryOrder,
  getDeliveryOrders,
  getIngreso,
  patchDeliveryOrderItemPartidas,
  patchDeliveryOrderPriority,
  patchDeliveryOrderRemitoLocation,
  postDeliveryOrderCancel,
  postDeliveryOrderDelivered,
  postDeliveryOrderDriveSync,
  postDeliveryOrderInvoiced,
} from "../lib/api";
import { openPrintablePdf, waitForPdfBlob } from "../lib/pdf";
import { useAuth } from "../context/AuthContext";
import { can, PERMISSION_CODES } from "../lib/permissions";
import DeliveryOrderCreateForm from "../components/DeliveryOrderCreateForm.jsx";
import DeliveryOrderCommercialCorrectionModal from "../components/DeliveryOrderCommercialCorrectionModal.jsx";
import DeliveryOrderManualRemitoModal from "../components/DeliveryOrderManualRemitoModal.jsx";
import DeliveryOrderRemitoModal from "../components/DeliveryOrderRemitoModal.jsx";
import DeliveryOrderSwapReceivedPanel from "../components/DeliveryOrderSwapReceivedPanel.jsx";
import {
  isSwapOrder,
  swapOrderState,
  deliveryOrderBejermanCustomerLabel,
  deliveryOrderCompanyLabel,
  deliveryOrderCommercialLabel,
  deliveryOrderItemCanOmitPartida,
  deliveryOrderItemsSummary,
  deliveryOrderItemPriceCurrency,
  deliveryOrderPendingDeliveryDays,
  deliveryOrderPriceCurrency,
  deliveryOrderServiceReleaseIngresoIds,
  deliveryOrderServiceReleaseReferences,
  formatServiceOrderReference,
} from "../lib/delivery-orders";
import { ArrowDown, ArrowUp, CloudUpload, FileText, MapPinned, Pencil, Plus, Printer, X } from "lucide-react";
import {
  DesktopTableWrap,
  MobileDataCard,
  MobileDataField,
  MobileDataList,
  ResponsiveActionBar,
  ResponsiveModalOverlay,
  ResponsiveModalPanel,
  fullWidthButtonClass,
} from "../components/Responsive.jsx";
import { useLocation, useNavigate } from "react-router-dom";
import useQueryState from "../hooks/useQueryState";
import { SortableTh } from "../components/TableSortControls.jsx";
import { DELIVERY_ORDER_SORT_OPTIONS } from "../lib/delivery-order-sort";
import { parseSort, sortForDirection } from "../lib/table-sort";

const STATUS_LABELS = {
  pendiente_stock: "Pendiente de stock",
  pendiente_armado: "Pendiente de armado",
  armado_pendiente_entrega: "Pendiente de entrega",
  entregado_pendiente_facturacion: "Pendiente de facturación",
  entregado_no_facturable: "Entregado",
  facturado: "Facturado",
  cancelado: "Cancelado",
};

const STATUS_CHIP_LABELS = {
  ...STATUS_LABELS,
  entregado_pendiente_facturacion: "Entregado",
  entregado_no_facturable: "Entregado",
};

const STATUS_CHIP_CLASSES = {
  pendiente_stock: "border-sky-200 bg-sky-50 text-sky-800",
  pendiente_armado: "border-amber-300 bg-amber-100 text-amber-900",
  armado_pendiente_entrega: "border-emerald-200 bg-emerald-50 text-emerald-800",
  entregado_pendiente_facturacion: "border-gray-200 bg-gray-100 text-gray-600",
  entregado_no_facturable: "border-sky-200 bg-sky-50 text-sky-800",
  facturado: "border-slate-200 bg-slate-50 text-slate-600",
  cancelado: "border-red-200 bg-red-50 text-red-700",
};

const PENDING_ARMADO_ROW_CLASS = "bg-amber-100/90";
const URGENT_PENDING_ARMADO_ROW_CLASS = "bg-orange-200/75";
const PENDING_STOCK_ROW_CLASS = "bg-sky-50/90";

const TYPE_LABELS = {
  sale: "Venta",
  swap: "Cambio de equipos",
  service_release: "Servicio técnico",
  rental: "Alquiler",
  demo: "Demo",
};

const PAGE_SIZE = 25;
// Al elegir un criterio en el selector arrancamos por la dirección que la gente
// espera: alfabético para los textos, pero la fecha siempre de la más nueva.
const DEFAULT_SORT_DIRECTIONS = { fecha: "desc" };
const PENDING_DELIVERY_STATUS_FILTER = "pendiente_stock,pendiente_armado,armado_pendiente_entrega";
const ORDER_HISTORY_STATUS_FILTER = "entregado_pendiente_facturacion,entregado_no_facturable,facturado";
const PENDING_DELIVERY_STATUSES = new Set(["pendiente_armado", "armado_pendiente_entrega"]);
const NON_CANCELABLE_STATUSES = new Set(["entregado_pendiente_facturacion", "entregado_no_facturable", "facturado", "cancelado"]);
const EDITABLE_STATUSES = new Set(["pendiente_stock", "pendiente_armado", "armado_pendiente_entrega"]);
const COMMERCIAL_CORRECTION_BLOCKED_STATUSES = new Set(["entregado_no_facturable", "facturado", "cancelado"]);
const REMITO_LOCATIONS = new Set(["recepcion", "oficina"]);
const STUCK_REMITO_GROUP_STATUSES = new Set(["sent_unknown", "failed_review", "failed"]);

// El recordatorio de cada mañana abre la lista ya filtrada con `?estado=armado_pendiente_entrega`.
function statusFilterFromSearch(search) {
  const estado = String(new URLSearchParams(search || "").get("estado") || "").trim();
  return STATUS_LABELS[estado] ? estado : "";
}

const REMITO_STATUS_LABELS = {
  pending: "Pendiente",
  reserved: "Reservado",
  sending: "Enviando",
  generated: "Emitido",
  reconciled: "Asociado",
  failed: "Falló",
  sent_unknown: "Sin confirmar",
  failed_review: "Requiere revisión",
};

const REMITO_SET_STATUS = {
  complete: { label: "Remitos completos", className: "border-emerald-200 bg-emerald-50 text-emerald-800" },
  partial: { label: "Faltan remitos", className: "border-amber-300 bg-amber-50 text-amber-900" },
  review: { label: "Requiere revisión", className: "border-red-200 bg-red-50 text-red-700" },
};

function normalizeRemitoLocation(value) {
  const location = String(value || "").trim().toLowerCase();
  return REMITO_LOCATIONS.has(location) ? location : "";
}

function deliveryOrderRemitos(order) {
  if (Array.isArray(order?.remitos) && order.remitos.length) {
    return order.remitos.filter((remito) => remito && typeof remito === "object");
  }
  const remitoNumber = String(order?.remitoNumber || "").trim();
  const legacyNumbers = Array.isArray(order?.remitoNumbers)
    ? order.remitoNumbers.map((number) => String(number || "").trim()).filter(Boolean)
    : [];
  const groupId = String(order?.bejermanRemitoGroupId || "").trim();
  if (!remitoNumber && !legacyNumbers.length && !groupId) return [];
  const group = order?.bejermanRemitoGroup && typeof order.bejermanRemitoGroup === "object"
    ? order.bejermanRemitoGroup
    : {};
  const numbers = legacyNumbers.length ? legacyNumbers : [remitoNumber || group.remitoNumber || ""];
  return numbers.map((number, index) => {
    const isPrimary = index === 0;
    return {
      id: isPrimary ? group.id || groupId || number : `${number}-${index}`,
      groupId: isPrimary ? group.id || groupId : "",
      remitoNumber: number,
      documentMode: isPrimary ? group.responseSummary?.documentMode || "" : "",
      allocationStatus: "",
      status: isPrimary ? group.status || "" : "",
      generated: isPrimary ? group.generated : undefined,
      uncertain: isPrimary ? group.uncertain : undefined,
      pdfUrl: isPrimary ? group.pdfUrl || "" : "",
      printUrl: isPrimary ? order?.remitoPrintUrl || group.printUrl || "" : "",
    };
  });
}

function orderHasRemitos(order) {
  return deliveryOrderRemitos(order).some((remito) => String(remito?.remitoNumber || "").trim());
}

function orderRemitoNumberSummary(order) {
  const numbers = deliveryOrderRemitos(order)
    .map((remito) => String(remito?.remitoNumber || "").trim())
    .filter(Boolean);
  return numbers.length ? numbers.join(" / ") : String(order?.remitoNumber || "").trim();
}

function orderHasPendingRemitoParts(order) {
  return String(order?.remitoSetStatus || "").trim().toLowerCase() === "partial";
}

function orderHasCompleteRemitoSet(order) {
  const status = String(order?.remitoSetStatus || "").trim().toLowerCase();
  return !status || status === "complete";
}

function orderHasManualRemitoSet(order) {
  return deliveryOrderRemitos(order).some((remito) =>
    ["register", "existing"].includes(String(remito?.documentMode || "").trim().toLowerCase()),
  );
}

function orderHasOnlineRemitoSet(order) {
  const remitos = deliveryOrderRemitos(order);
  if (remitos.some((remito) => ["emit", "online"].includes(String(remito?.documentMode || "").trim().toLowerCase()))) {
    return true;
  }
  const activeStatuses = new Set(["pending", "reserved", "sending"]);
  return remitos.some((remito) => activeStatuses.has(String(remito?.status || "").trim().toLowerCase()));
}

function isCancelableOrder(order) {
  return !NON_CANCELABLE_STATUSES.has(order?.status) && !orderHasRemitos(order);
}

function isEditableOrder(order) {
  return (
    EDITABLE_STATUSES.has(order?.status) &&
    !orderHasRemitos(order) &&
    !order?.bejermanRemitoGroupId
  );
}

// La urgencia se puede cambiar mientras la orden siga pendiente de entrega, aunque ya tenga
// remito: es de la entrega física. Las de servicio técnico nacen normales y se marcan acá.
function isPriorityEditableOrder(order) {
  return EDITABLE_STATUSES.has(order?.status);
}

function canSyncDrive(user) {
  return can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_SYNC_DRIVE);
}

function canEditItemDiscounts(user) {
  return can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_EDIT_DISCOUNTS);
}

function canEditCommercialFields(user) {
  return can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_ASSIGN_ARTICLES);
}

function safeReturnPath(value) {
  const path = String(value || "").trim();
  return path.startsWith("/") && !path.startsWith("//") ? path : "";
}

function canCorrectCommercialTerms(user, order) {
  const remitoNumber = orderRemitoNumberSummary(order);
  const billingRequired = order?.bejermanRemitoGroup?.responseSummary?.billingRequired;
  const billingRequiredText = String(billingRequired ?? "").trim().toLowerCase();
  const remitoRequiresBilling =
    billingRequired === true ||
    billingRequiredText === "true" ||
    remitoNumber.toUpperCase().split(/\s+/)[0] === "RT";
  return (
    can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_CORRECT_COMMERCIAL_TERMS) &&
    Boolean(order?.status) &&
    !COMMERCIAL_CORRECTION_BLOCKED_STATUSES.has(order.status) &&
    Boolean(remitoNumber) &&
    !String(order?.invoiceNumber || "").trim() &&
    remitoRequiresBilling
  );
}

function canPrintInvoiceForOrder(user, order) {
  return Boolean(String(order?.invoiceNumber || "").trim()) && can(user, PERMISSION_CODES.PAGE_DELIVERY_ORDERS);
}

function invoiceDocumentLabel(order) {
  return String(order?.invoiceNumber || order?.orderNumber || "factura").trim() || "factura";
}

function isUrgentOrder(order) {
  return String(order?.priority || "").trim().toLowerCase() === "urgente";
}

function pendingArmadoRowClass(order) {
  if (order?.status === "pendiente_stock" && !orderHasRemitos(order)) {
    return PENDING_STOCK_ROW_CLASS;
  }
  if (order?.status !== "pendiente_armado" || orderHasRemitos(order)) {
    return "";
  }
  return isUrgentOrder(order) ? URGENT_PENDING_ARMADO_ROW_CLASS : PENDING_ARMADO_ROW_CLASS;
}

function canSelectForRemito(order) {
  return (
    PENDING_DELIVERY_STATUSES.has(order?.status) &&
    (!orderHasRemitos(order) || (orderHasPendingRemitoParts(order) && orderHasOnlineRemitoSet(order))) &&
    !NON_CANCELABLE_STATUSES.has(order?.status)
  );
}

function canConfirmDelivery(order) {
  return (
    PENDING_DELIVERY_STATUSES.has(order?.status) &&
    orderHasRemitos(order) &&
    orderHasCompleteRemitoSet(order)
  );
}

function canLoadManualRemito(order) {
  if (!PENDING_DELIVERY_STATUSES.has(order?.status)) return false;
  if (orderHasRemitos(order)) {
    return orderHasPendingRemitoParts(order) && orderHasManualRemitoSet(order);
  }
  if (!order?.bejermanRemitoGroupId) return true;
  return STUCK_REMITO_GROUP_STATUSES.has(String(order?.bejermanRemitoGroup?.status || "").trim().toLowerCase());
}

function UrgentChip() {
  return (
    <span className="inline-flex whitespace-nowrap rounded-full border border-red-300 bg-red-50 px-2 py-0.5 text-xs font-medium text-red-700">
      Urgente
    </span>
  );
}

function StatusChip({ status }) {
  const chipClass = STATUS_CHIP_CLASSES[status] || "border-gray-200 bg-gray-50 text-gray-700";
  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium ${chipClass}`}
      title={STATUS_LABELS[status] || status || ""}
    >
      {STATUS_CHIP_LABELS[status] || status || "-"}
    </span>
  );
}

function SwapStateChip({ order }) {
  if (!isSwapOrder(order) || order.status === "cancelado") return null;
  const state = swapOrderState(order);
  if (state.destinationsPending) {
    return (
      <span className="rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800">
        Falta destino ({state.destinationsPending})
      </span>
    );
  }
  if (state.errors) {
    return (
      <span className="rounded border border-red-300 bg-red-50 px-2 py-0.5 text-xs font-medium text-red-700">
        Toma sin aplicar ({state.errors})
      </span>
    );
  }
  return null;
}

// El remito ya salió y la orden sigue sin «Entregar»: es lo que Recepción se olvida de cerrar.
function PendingDeliveryChip({ order }) {
  const days = deliveryOrderPendingDeliveryDays(order);
  if (!days) return null;
  const since = days === 1 ? "desde ayer" : `hace ${days} días`;
  return (
    <span
      className="inline-flex whitespace-nowrap rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800"
      title="El remito ya está emitido. Si el pedido salió, apretá «Entregar»."
    >
      Falta «Entregar» · {since}
    </span>
  );
}

function OrderStatusCell({ order }) {
  return (
    <div className="flex flex-col items-start gap-1">
      {isUrgentOrder(order) && <UrgentChip />}
      <StatusChip status={order.status} />
      <PendingDeliveryChip order={order} />
      <SwapStateChip order={order} />
    </div>
  );
}

function ArticlesCell({ order }) {
  const summary = deliveryOrderItemsSummary(order);
  return (
    <div className="max-w-[360px]">
      <div className="font-medium text-gray-900">{summary.primary}</div>
      {summary.secondary && <div className="mt-0.5 text-xs text-gray-500">{summary.secondary}</div>}
    </div>
  );
}

function OrderNumberCell({ value }) {
  const text = String(value || "-").trim() || "-";
  const parts = text.split("-");
  if (parts.length >= 3) {
    return (
      <div className="w-[116px] leading-tight">
        <div className="font-semibold text-gray-900">{parts.slice(0, 2).join("-")}</div>
        <div className="mt-0.5 text-xs font-semibold text-gray-900">{parts.slice(2).join("-")}</div>
      </div>
    );
  }
  return <div className="w-[116px] break-words font-semibold leading-tight text-gray-900">{text}</div>;
}

const remitoPrintUrlFromGroupId = (groupId) =>
  `/api/ordenes-entrega/remito-bejerman/${encodeURIComponent(groupId)}/print/`;

function remitoDocumentPrintUrl(remito) {
  const directUrl = String(remito?.printUrl || "").trim();
  if (directUrl) return directUrl;
  const mode = String(remito?.documentMode || "").trim().toLowerCase();
  if (mode === "register" || mode === "existing") return "";
  const groupId = String(remito?.groupId || remito?.bejermanRemitoGroupId || "").trim();
  return remito?.generated && groupId ? remitoPrintUrlFromGroupId(groupId) : "";
}

function remitoStatusLabel(remito) {
  const status = String(remito?.status || "").trim().toLowerCase();
  if (REMITO_STATUS_LABELS[status]) return REMITO_STATUS_LABELS[status];
  if (remito?.uncertain) return "Sin confirmar";
  if (remito?.generated) return "Emitido";
  return status || "Registrado";
}

function remitoStatusClass(remito) {
  const status = String(remito?.status || "").trim().toLowerCase();
  if (["failed", "failed_review", "sent_unknown"].includes(status) || remito?.uncertain) {
    return "border-amber-300 bg-amber-50 text-amber-900";
  }
  if (["generated", "reconciled"].includes(status) || remito?.generated) {
    return "border-emerald-200 bg-emerald-50 text-emerald-800";
  }
  return "border-gray-200 bg-gray-50 text-gray-700";
}

function remitoModeLabel(remito) {
  const mode = String(remito?.documentMode || "").trim().toLowerCase();
  //if (mode === "register") return "Registrado en Bejerman";
  //if (mode === "existing") return "Existente en Bejerman";
  //if (mode === "emit" || mode === "online") return "Emitido desde NEXORA";
  return "";
}

function RemitoSetStatusChip({ order }) {
  const status = String(order?.remitoSetStatus || "").trim().toLowerCase();
  const config = REMITO_SET_STATUS[status];
  if (!config || status === "complete" && deliveryOrderRemitos(order).length < 2) return null;
  return (
    <span className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium ${config.className}`}>
      {config.label}
    </span>
  );
}

function RemitoDocumentLinks({ remito, includeNumber = false, emptyLabel = "" }) {
  const printUrl = remitoDocumentPrintUrl(remito);
  const pdfUrl = String(remito?.pdfUrl || "").trim();
  if (!printUrl && !pdfUrl) return emptyLabel ? <span className="text-gray-500">{emptyLabel}</span> : null;
  const number = String(remito?.remitoNumber || "").trim();
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
      {includeNumber && number && <span className="w-full font-mono text-[11px] text-gray-600">{number}</span>}
      {/* Un solo acceso: "Imprimir" abre el PDF listo para imprimir. El enlace "PDF"
          que había al lado llevaba al mismo documento y sólo confundía. */}
      {(printUrl || pdfUrl) && (
        <a
          href={printUrl || pdfUrl}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-blue-700 hover:underline"
        >
          <Printer className="h-3.5 w-3.5" aria-hidden="true" />
          Imprimir
        </a>
      )}
    </div>
  );
}

function RemitoDocuments({ order, showLinks = true }) {
  const remitos = deliveryOrderRemitos(order);
  if (!remitos.length) return <span>-</span>;
  return (
    <div className="space-y-1.5">
      {remitos.map((remito, index) => {
        const number = String(remito?.remitoNumber || "").trim() || `Remito ${index + 1}`;
        const modeLabel = remitoModeLabel(remito);
        const allocationStatus = String(remito?.allocationStatus || "").trim().toLowerCase();
        const allocationUnknown = allocationStatus === "unknown" || allocationStatus === "external_unknown";
        return (
          <div
            key={remito?.linkId || remito?.id || remito?.groupId || `${number}-${index}`}
            className="rounded border border-gray-200 bg-white px-2 py-1.5"
          >
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="font-mono text-xs font-semibold text-gray-900">{number}</span>
              {/* El "Imprimir" va al lado del estado, no en un renglón aparte. */}
              <span className={`inline-flex rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${remitoStatusClass(remito)}`}>
                {remitoStatusLabel(remito)}
              </span>
              {showLinks && <RemitoDocumentLinks remito={remito} />}
            </div>
            {(modeLabel || allocationUnknown) && (
              <div className="mt-0.5 text-[10px] text-gray-500">

              </div>
            )}
          </div>
        );
      })}
      <RemitoSetStatusChip order={order} />
    </div>
  );
}

function exitRemitoIngresoId(order) {
  if (order?.deliveryType !== "service_release") return "";
  const ingresoIds = deliveryOrderServiceReleaseIngresoIds(order);
  return ingresoIds.length === 1 ? ingresoIds[0] : "";
}

function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  return new Intl.DateTimeFormat("es-AR", {
    dateStyle: "short",
    timeStyle: "short",
  }).format(date);
}

function formatDate(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  return new Intl.DateTimeFormat("es-AR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  }).format(date);
}

function formatQuantity(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "-";
  return number.toLocaleString("es-AR", { maximumFractionDigits: 2 });
}

function formatMoney(value, currency = "ARS") {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  const normalizedCurrency = String(currency || "").toUpperCase() === "USD" ? "USD" : "ARS";
  return number.toLocaleString("es-AR", {
    style: "currency",
    currency: normalizedCurrency,
    maximumFractionDigits: 2,
  });
}

function formatPercent(value) {
  const number = Number(value || 0);
  if (!Number.isFinite(number) || number <= 0) return "";
  return number.toLocaleString("es-AR", { maximumFractionDigits: 2 });
}

export default function DeliveryOrders() {
  const { user } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [filters, setFilters] = useState(() => ({
    status: statusFilterFromSearch(location.search) || PENDING_DELIVERY_STATUS_FILTER,
    q: "",
    deliveryType: "",
  }));
  const [searchText, setSearchText] = useState("");
  const [orders, setOrders] = useState([]);
  const [page, setPage] = useState(0);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [driveSyncing, setDriveSyncing] = useState(false);
  const [error, setError] = useState("");
  const [sort, setSort] = useQueryState("sort", "");
  const [driveSyncMessage, setDriveSyncMessage] = useState("");
  const [manualInvoicePrint, setManualInvoicePrint] = useState(null);
  const [createModalOpen, setCreateModalOpen] = useState(false);
  // Orden de cambio armada desde una OS ("Crear orden de cambio con esta OS").
  const [createPrefill, setCreatePrefill] = useState(null);
  const [editingOrder, setEditingOrder] = useState(null);
  const [reviewReturnTo, setReviewReturnTo] = useState("");
  const [detailOrder, setDetailOrder] = useState(null);
  const [commercialCorrectionOrder, setCommercialCorrectionOrder] = useState(null);
  const [partidasOrder, setPartidasOrder] = useState(null);
  const [manualRemitoOrder, setManualRemitoOrder] = useState(null);
  const [remitoModalOpen, setRemitoModalOpen] = useState(false);
  // Las órdenes que se están remitiendo se guardan aparte de la selección de la grilla: el
  // detalle puede abrirse por link directo (?orderId=) sin que la orden esté en la página actual.
  const [remitoOrders, setRemitoOrders] = useState([]);
  const [historyModalOpen, setHistoryModalOpen] = useState(false);
  const [orderHistory, setOrderHistory] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const remitoLocationIntentRef = useRef(new Set());
  const handledRouteOrderRef = useRef("");

  const canCreate = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_CREATE);
  const canPrepare = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_PREPARE);
  const canDeliver = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_DELIVER);
  const canInvoice = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_INVOICE);
  const canCancel = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_CANCEL);
  const canMoveRemito = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_UPDATE_REMITO_LOCATION);
  const canGenerateRemito = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_GENERATE_BEJERMAN_REMITO);
  const canAssignArticles = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_ASSIGN_ARTICLES);
  const canManageRouteSheet = can(user, PERMISSION_CODES.ACTION_ROUTE_SHEET_MANAGE);

  const openExitRemito = async (target) => {
    const ingresoId =
      typeof target === "object" && target !== null
        ? exitRemitoIngresoId(target)
        : String(target || "").trim();
    if (!ingresoId) {
      setError("La orden no tiene una OS vinculada para imprimir.");
      return;
    }
    setSaving(true);
    try {
      const blob = await getBlob(`/api/ingresos/${encodeURIComponent(ingresoId)}/remito/`);
      if (!(blob instanceof Blob)) throw new Error("La respuesta no fue un PDF");
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank", "noopener");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      setError("");
    } catch (err) {
      setError(err?.message || "No se pudo imprimir la OS.");
    } finally {
      setSaving(false);
    }
  };

  const selectedOrders = useMemo(
    () => orders.filter((order) => selected.includes(order.id)),
    [orders, selected]
  );

  const loadOrderHistory = async () => {
    setHistoryLoading(true);
    try {
      const data = await getDeliveryOrders({ status: ORDER_HISTORY_STATUS_FILTER, limit: 50 });
      setOrderHistory(Array.isArray(data?.items) ? data.items : []);
      setError("");
    } catch (err) {
      setError(err?.message || "No se pudo cargar el historial de pedidos.");
    } finally {
      setHistoryLoading(false);
    }
  };

  const visibleOrdersByRemitoGroup = useMemo(() => {
    const grouped = new Map();
    orders.forEach((order) => {
      const groupId = order.bejermanRemitoGroupId;
      if (!groupId) return;
      const group = grouped.get(groupId) || [];
      group.push(order);
      grouped.set(groupId, group);
    });
    return grouped;
  }, [orders]);

  const remitoGroupSummary = (order) => {
    const group = order.bejermanRemitoGroup;
    if (group?.orders?.length) {
      return {
        count: Number(group.orderCount || group.orders.length),
        labels: group.orders.map((item) => item.sourceReference || item.orderNumber).filter(Boolean),
      };
    }
    if (!order.bejermanRemitoGroupId) return null;
    const visibleGroup = visibleOrdersByRemitoGroup.get(order.bejermanRemitoGroupId) || [];
    return {
      count: visibleGroup.length,
      labels: visibleGroup.map((item) => item.sourceReference || item.orderNumber).filter(Boolean),
    };
  };

  const load = (pageToLoad = page) => {
    setLoading(true);
    getDeliveryOrders({
      status: filters.status,
      q: filters.q,
      deliveryType: filters.deliveryType,
      sort,
      limit: PAGE_SIZE,
      offset: pageToLoad * PAGE_SIZE,
    })
      .then((data) => {
        setOrders(Array.isArray(data?.items) ? data.items : []);
        setTotal(Number(data?.total || 0));
        setSelected([]);
        setError("");
      })
      .catch((err) => setError(err?.message || "No se pudieron cargar las órdenes."))
      .finally(() => setLoading(false));
  };

  const mergeRefreshedOrders = (refreshedOrders) => {
    const byId = new Map((refreshedOrders || []).filter((order) => order?.id).map((order) => [order.id, order]));
    if (!byId.size) return;
    setOrders((current) => current.map((order) => byId.get(order.id) || order));
  };

  const refreshOrderForDisplay = async (order) => {
    if (!order?.id) return order;
    const refreshed = await getDeliveryOrder(order.id);
    mergeRefreshedOrders([refreshed]);
    return refreshed;
  };

  const openDetailOrder = async (order) => {
    if (!order?.id) return;
    setSaving(true);
    try {
      const refreshed = await refreshOrderForDisplay(order);
      setDetailOrder(refreshed);
      setError("");
    } catch (err) {
      setError(err?.message || "No se pudo abrir la orden de entrega.");
    } finally {
      setSaving(false);
    }
  };

  useEffect(() => {
    load();
  }, [filters.status, filters.deliveryType, filters.q, page, sort]);

  // El link del aviso puede llegar con la pantalla ya abierta: el estado pisa el filtro y se saca
  // de la dirección, así no vuelve a pisarlo cuando otro link (?orderId=) cambie la búsqueda.
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (!params.has("estado")) return;
    const status = statusFilterFromSearch(location.search);
    if (status) {
      setFilters((current) => (current.status === status ? current : { ...current, status }));
      setPage(0);
    }
    params.delete("estado");
    const nextSearch = params.toString();
    navigate({ pathname: location.pathname, search: nextSearch ? `?${nextSearch}` : "" }, { replace: true });
  }, [location.pathname, location.search, navigate]);

  useEffect(() => {
    if (!user) return;
    const params = new URLSearchParams(location.search);
    const orderId = String(params.get("orderId") || "").trim();
    const editRequested = params.get("edit") === "1";
    const returnTo = safeReturnPath(params.get("returnTo"));
    if (!orderId || handledRouteOrderRef.current === orderId) return;
    handledRouteOrderRef.current = orderId;

    getDeliveryOrder(orderId)
      .then((order) => {
        if (!order?.id) throw new Error("No se encontró la orden de entrega.");
        setError("");
        if (editRequested && canAssignArticles && isEditableOrder(order)) {
          setReviewReturnTo(returnTo);
          setDetailOrder(null);
          setEditingOrder(order);
        } else {
          setDetailOrder(order);
          if (editRequested) {
            setError(
              !canAssignArticles
                ? "No tiene permiso para modificar los artículos de esta orden."
                : "La orden todavía está bloqueada. Primero debe verificarse que el RT no se importó.",
            );
          }
        }
      })
      .catch((err) => setError(err?.message || "No se pudo abrir la orden de entrega."))
      .finally(() => {
        params.delete("orderId");
        params.delete("edit");
        params.delete("reviewGroupId");
        params.delete("returnTo");
        const nextSearch = params.toString();
        navigate(
          {
            pathname: location.pathname,
            search: nextSearch ? `?${nextSearch}` : "",
          },
          { replace: true }
        );
      });
  }, [canAssignArticles, location.pathname, location.search, navigate, user]);

  // Desde la OS se llega con ?nueva=swap&ingreso=ID: se abre el alta como cambio de equipos,
  // con el cliente, la empresa y esa OS ya cargados entre lo que se recibe.
  useEffect(() => {
    if (!user) return;
    const params = new URLSearchParams(location.search);
    if (params.get("nueva") !== "swap") return;
    const ingresoId = String(params.get("ingreso") || "").trim();
    params.delete("nueva");
    params.delete("ingreso");
    const nextSearch = params.toString();
    navigate({ pathname: location.pathname, search: nextSearch ? `?${nextSearch}` : "" }, { replace: true });
    if (!canCreate) {
      setError("No tiene permiso para crear órdenes de entrega.");
      return;
    }
    const abrir = (prefill) => {
      setCreatePrefill(prefill);
      setCreateModalOpen(true);
    };
    if (!ingresoId) {
      abrir({ deliveryType: "swap" });
      return;
    }
    getIngreso(ingresoId)
      .then((ingreso) =>
        abrir({
          deliveryType: "swap",
          customerId: ingreso?.customer_id,
          customerName: ingreso?.razon_social,
          companyKey: ingreso?.empresa_bejerman,
          receivedDevices: [
            {
              ingresoId: Number(ingresoId),
              destino: "",
              numeroInternoMg: "",
              osLabel: `OS ${ingresoId}`,
              equipmentLabel: [ingreso?.marca, ingreso?.modelo].filter(Boolean).join(" "),
              equipmentSerial: ingreso?.numero_serie || "",
            },
          ],
        })
      )
      .catch((err) => setError(err?.message || "No se pudo leer la OS para armar el cambio de equipos."));
  }, [canCreate, location.pathname, location.search, navigate, user]);

  const updateFilter = (field) => (event) => {
    setFilters((prev) => ({ ...prev, [field]: event.target.value }));
    if (field !== "q") setPage(0);
  };

  const applySearch = () => {
    const nextQuery = searchText.trim();
    setSearchText(nextQuery);
    if (filters.q === nextQuery && page === 0) {
      load(0);
      return;
    }
    setFilters((prev) => ({ ...prev, q: nextQuery }));
    if (page === 0) {
      return;
    }
    setPage(0);
  };

  const updateSort = (value) => {
    setSort(value);
    setPage(0);
  };

  // El orden por defecto del backend ya es "las más nuevas arriba", así que volver
  // a ese orden es simplemente limpiar el sort: por eso encabeza el selector.
  const activeSort = parseSort(sort);
  // Sin criterio elegido mandan las más nuevas arriba, así que la flecha muestra
  // "descendente" aunque el sort venga vacío.
  const activeSortDirection = activeSort.field ? activeSort.direction : "desc";
  const changeSortField = (field) =>
    updateSort(field ? sortForDirection(field, DEFAULT_SORT_DIRECTIONS[field] || "asc") : "");
  const toggleSortDirection = () => {
    if (!activeSort.field) return;
    updateSort(sortForDirection(activeSort.field, activeSort.direction === "desc" ? "asc" : "desc"));
  };

  const handleDriveSync = async () => {
    setDriveSyncing(true);
    setError("");
    setDriveSyncMessage("");
    try {
      const data = await postDeliveryOrderDriveSync();
      const created = Number(data?.createdRows ?? data?.appendedRows ?? 0);
      const existing = Number(data?.alreadyInDrive ?? data?.skippedExisting ?? 0);
      const range = data?.range ? ` (${data.range})` : "";
      setDriveSyncMessage(`Drive sincronizado: ${created} filas agregadas, ${existing} ya existían.${range}`);
    } catch (err) {
      setError(err?.message || "No se pudo sincronizar con Drive.");
    } finally {
      setDriveSyncing(false);
    }
  };

  const runAction = async (action) => {
    setSaving(true);
    try {
      await action();
      setError("");
      load();
    } catch (err) {
      setError(err?.message || "No se pudo completar la acción.");
    } finally {
      setSaving(false);
    }
  };

  const handleTogglePriority = (order) => {
    if (!order?.id) return;
    const nextPriority = isUrgentOrder(order) ? "normal" : "urgente";
    runAction(async () => {
      const updated = await patchDeliveryOrderPriority(order.id, nextPriority);
      if (updated?.id) setDetailOrder((current) => (current?.id === updated.id ? updated : current));
    });
  };

  const handleCancelOrder = (order) => {
    if (!order?.id) return;
    const orderLabel = order.orderNumber ? ` ${order.orderNumber}` : "";
    if (!window.confirm(`¿Seguro que querés cancelar la orden de entrega${orderLabel}?`)) return;
    runAction(() => postDeliveryOrderCancel(order.id));
  };

  const handleDeliverOrder = (order) => {
    if (!order?.id || !canConfirmDelivery(order)) return;
    const orderLabel = order.orderNumber ? ` ${order.orderNumber}` : "";
    const remitoNumbers = orderRemitoNumberSummary(order);
    const remitoLabel = remitoNumbers ? ` con remito ${remitoNumbers}` : "";
    if (!window.confirm(`¿Confirmás que la orden de entrega${orderLabel}${remitoLabel} ya fue entregada?`)) return;
    runAction(() => postDeliveryOrderDelivered(order.id));
  };

  const handleLoadManualRemito = async (order) => {
    if (!order?.id) return;
    setSaving(true);
    try {
      const refreshed = await refreshOrderForDisplay(order);
      if (!canLoadManualRemito(refreshed)) {
        setError("La orden cambió y ya no admite la carga manual de remitos.");
        return;
      }
      const groupStatus = String(refreshed?.bejermanRemitoGroup?.status || "").trim().toLowerCase();
      if (
        STUCK_REMITO_GROUP_STATUSES.has(groupStatus) &&
        !window.confirm(
          "Esta orden tiene una emisión Bejerman trabada en revisión. Cargar el remito acá va a reemplazar ese proceso por el número que ingreses. ¿Confirmás que ya lo emitiste directamente en Bejerman?"
        )
      ) {
        return;
      }
      setError("");
      setManualRemitoOrder(refreshed);
    } catch (err) {
      setError(err?.message || "No se pudo verificar la orden antes de cargar los remitos.");
    } finally {
      setSaving(false);
    }
  };

  const openInvoiceBlob = (blob, order) =>
    openPrintablePdf(blob, {
      title: `Factura ${invoiceDocumentLabel(order)}`,
      documentLabel: `Factura ${invoiceDocumentLabel(order)}`,
    });

  const handlePrintInvoice = async (order) => {
    if (!order?.id) return;
    setSaving(true);
    setManualInvoicePrint(null);
    try {
      const label = invoiceDocumentLabel(order);
      const blob = await waitForPdfBlob(deliveryOrderInvoicePdfUrl(order.id), {
        label: `factura ${label}`,
      });
      const result = openInvoiceBlob(blob, order);
      if (result.opened) {
        setError("");
      } else {
        setManualInvoicePrint({ blob, order });
        setError(`La factura ${label} está lista, pero el navegador bloqueó la ventana automática.`);
      }
    } catch (err) {
      setError(err?.message || "No se pudo imprimir la factura.");
    } finally {
      setSaving(false);
    }
  };

  const openManualInvoicePrint = () => {
    if (!manualInvoicePrint?.blob) return;
    const result = openInvoiceBlob(manualInvoicePrint.blob, manualInvoicePrint.order);
    if (result.opened) {
      setManualInvoicePrint(null);
      setError("");
      return;
    }
    setError("El navegador sigue bloqueando la ventana de impresión de la factura.");
  };

  // Se guarda renglón por renglón: si uno falla, los anteriores ya quedaron guardados y los
  // siguientes no, así que el error tiene que decir dónde se cortó.
  const saveDetailPartidas = async (itemsPayload) => {
    if (!partidasOrder?.id) return null;
    let saved = partidasOrder;
    const items = itemsPayload || [];
    for (let index = 0; index < items.length; index += 1) {
      try {
        saved = await patchDeliveryOrderItemPartidas(partidasOrder.id, items[index].itemId, items[index].partidas || []);
      } catch (err) {
        const detail = err?.data?.detail || err?.message || "no se pudieron guardar las partidas";
        throw new Error(
          `Renglón ${index + 1}: ${detail}` +
            (index > 0 ? ` Los ${index} renglones anteriores sí se guardaron.` : "")
        );
      }
    }
    return saved;
  };

  const openEditOrder = (order) => {
    setDetailOrder(null);
    setEditingOrder(order);
  };

  const openCommercialCorrection = async (order) => {
    if (!order?.id) return;
    setSaving(true);
    try {
      const refreshed = await refreshOrderForDisplay(order);
      setDetailOrder(null);
      setCommercialCorrectionOrder(refreshed);
      setError("");
    } catch (err) {
      setError(err?.message || "No se pudo abrir la corrección comercial.");
    } finally {
      setSaving(false);
    }
  };

  const handleCommercialCorrectionSaved = (saved) => {
    setError("");
    setCommercialCorrectionOrder(null);
    if (saved?.id) {
      mergeRefreshedOrders([saved]);
      setDetailOrder(saved);
    }
    load();
  };

  const openRouteSheetForOrder = (order) => {
    if (!order?.id) return;
    const today = new Date().toISOString().slice(0, 10);
    navigate(`/hoja-de-ruta?date=${encodeURIComponent(today)}&orderId=${encodeURIComponent(order.id)}`);
  };

  const toggleSelected = (orderId) => {
    const order = orders.find((item) => item.id === orderId);
    if (order && !canSelectForRemito(order)) return;
    setSelected((current) =>
      current.includes(orderId) ? current.filter((id) => id !== orderId) : [...current, orderId]
    );
  };

  const openRemitoModal = async (ordersOverride) => {
    const targetOrders = Array.isArray(ordersOverride) ? ordersOverride : selectedOrders;
    if (!targetOrders.length) return;
    if (targetOrders.some((order) => !canSelectForRemito(order))) {
      setError("Solo se pueden generar remitos para pedidos pendientes de armado o entrega.");
      return;
    }
    setSaving(true);
    try {
      const refreshed = await Promise.all(targetOrders.map((order) => refreshOrderForDisplay(order)));
      mergeRefreshedOrders(refreshed);
      if (refreshed.some((order) => !canSelectForRemito(order))) {
        const stillValidIds = new Set(refreshed.filter((order) => canSelectForRemito(order)).map((order) => order.id));
        setSelected((current) => current.filter((orderId) => stillValidIds.has(orderId)));
        setError("Solo se pueden generar remitos para pedidos pendientes de armado o entrega.");
        return;
      }
      setError("");
      setSelected(targetOrders.map((order) => order.id));
      setRemitoOrders(refreshed);
      setRemitoModalOpen(true);
    } catch (err) {
      setError(err?.message || "No se pudieron verificar las órdenes seleccionadas.");
    } finally {
      setSaving(false);
    }
  };

  const handleRetryRemitoFailure = (order) => {
    if (!order?.id) return;
    openRemitoModal([order]);
  };

  const openHistoryModal = () => {
    setHistoryModalOpen(true);
    loadOrderHistory();
  };

  const markRemitoLocationIntent = (orderId) => {
    if (orderId) remitoLocationIntentRef.current.add(orderId);
  };

  const handleRemitoLocationChange = (order) => (event) => {
    const orderId = order?.id;
    const nextLocation = normalizeRemitoLocation(event.target.value);
    const currentLocation = normalizeRemitoLocation(order?.remitoLocation);
    const hasOperatorIntent = remitoLocationIntentRef.current.has(orderId);
    remitoLocationIntentRef.current.delete(orderId);

    if (!hasOperatorIntent || !nextLocation || nextLocation === currentLocation) {
      event.target.value = currentLocation;
      return;
    }

    runAction(() =>
      patchDeliveryOrderRemitoLocation(orderId, { remitoLocation: nextLocation })
    );
  };

  const renderOrderNumber = (order) => {
    const ingresoId = exitRemitoIngresoId(order);
    const serviceReferences = deliveryOrderServiceReleaseReferences(order);
    const serviceCount = Math.max(
      serviceReferences.length,
      Number.parseInt(String(order?.serviceReleaseCount || ""), 10) || 0
    );
    const isGroupedServiceRelease = order?.deliveryType === "service_release" && serviceCount > 1;
    return (
      <div>
        {isGroupedServiceRelease ? (
          <div className="w-[116px] leading-tight">
            <div className="font-semibold text-gray-900">{serviceReferences[0] || order.orderNumber}</div>
            <div className="mt-0.5 text-xs font-semibold text-sky-700">+ {serviceCount - 1} OS</div>
          </div>
        ) : (
          <OrderNumberCell value={serviceReferences[0] || order.orderNumber} />
        )}
        {order?.createdAt && (
          <div className="mt-0.5 text-xs text-gray-500" title={`Creada: ${formatDateTime(order.createdAt)}`}>
            {formatDate(order.createdAt)}
          </div>
        )}
        {ingresoId && (
          <button
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              openExitRemito(ingresoId);
            }}
            disabled={saving}
            className="mt-1 inline-flex items-center gap-1 text-xs text-blue-700 hover:underline disabled:opacity-50"
          >
            <Printer className="h-3.5 w-3.5" aria-hidden="true" />
            Imprimir OS
          </button>
        )}
      </div>
    );
  };

  const renderOrderActions = (order) => (
    <div className="flex flex-col gap-1" onClick={(event) => event.stopPropagation()}>
      {order.lastRemitoFailure?.message && (
        <div className="rounded border border-amber-300 bg-amber-50 px-2 py-1 text-[11px] text-amber-900">
          <div>No se pudo emitir: {order.lastRemitoFailure.message}</div>
          {canPrepare && canSelectForRemito(order) && (
            <button
              type="button"
              onClick={() => handleRetryRemitoFailure(order)}
              disabled={saving}
              className="mt-1 rounded border border-amber-400 bg-white px-2 py-0.5 text-[11px] font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-50"
            >
              Reintentar
            </button>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-1">
      {canDeliver && canConfirmDelivery(order) && (
        <button
          type="button"
          onClick={() => handleDeliverOrder(order)}
          className="rounded border px-2 py-1 text-xs hover:bg-gray-50"
        >
          Entregado
        </button>
      )}
      {canPrepare && canLoadManualRemito(order) && (
        <button
          type="button"
          onClick={() => handleLoadManualRemito(order)}
          disabled={saving}
          className="rounded border px-2 py-1 text-xs hover:bg-gray-50 disabled:opacity-50"
        >
          {orderHasPendingRemitoParts(order) ? "Completar remitos" : "Cargar remito"}
        </button>
      )}
      {canManageRouteSheet && PENDING_DELIVERY_STATUSES.has(order.status) && (
        <button
          type="button"
          onClick={() => openRouteSheetForOrder(order)}
          className="inline-flex items-center gap-1 rounded border px-2 py-1 text-xs hover:bg-gray-50"
        >
          <MapPinned className="h-3.5 w-3.5" aria-hidden="true" />
          Hoja de ruta
        </button>
      )}
      {canInvoice && order.status === "entregado_pendiente_facturacion" && (
        <button
          type="button"
          onClick={() => {
            const invoiceNumber = window.prompt("Número de factura", "");
            if (invoiceNumber) runAction(() => postDeliveryOrderInvoiced(order.id, { invoiceNumber }));
          }}
          className="rounded border px-2 py-1 text-xs hover:bg-gray-50"
        >
          Facturar
        </button>
      )}
      {canCancel && isCancelableOrder(order) && (
        <button
          type="button"
          onClick={() => handleCancelOrder(order)}
          className="rounded border px-2 py-1 text-xs text-red-700 hover:bg-red-50"
        >
          Cancelar
        </button>
      )}
      </div>
    </div>
  );

  const renderOrderRemito = (order) => {
    const groupSummary = remitoGroupSummary(order);
    const groupLabels = (groupSummary?.labels || []).slice(0, 4).join(", ");
    return (
      <div onClick={(event) => event.stopPropagation()}>
        <RemitoDocuments order={order} />
        {groupSummary?.count > 1 && (
          <div className="mt-1 rounded border border-blue-100 bg-blue-50 px-2 py-1 text-[11px] text-blue-800">
            Agrupa {groupSummary.count} órdenes{groupLabels ? `: ${groupLabels}` : ""}
          </div>
        )}
        {orderHasRemitos(order) && canMoveRemito && (
          <select
            value={normalizeRemitoLocation(order.remitoLocation)}
            onPointerDown={() => markRemitoLocationIntent(order.id)}
            onKeyDown={() => markRemitoLocationIntent(order.id)}
            onChange={handleRemitoLocationChange(order)}
            className="mt-1 h-8 w-full rounded border px-2 text-xs"
          >
            <option value="" disabled>Ubicación</option>
            <option value="recepcion">Recepción</option>
            <option value="oficina">Oficina</option>
          </select>
        )}
      </div>
    );
  };

  const renderOrderInvoice = (order) => (
    <div onClick={(event) => event.stopPropagation()}>
      <div>{order.invoiceNumber || "-"}</div>
      {canPrintInvoiceForOrder(user, order) && (
        <button
          type="button"
          onClick={() => handlePrintInvoice(order)}
          disabled={saving}
          className="mt-1 inline-flex items-center gap-1 text-xs text-blue-700 hover:underline disabled:opacity-50"
        >
          <Printer className="h-3.5 w-3.5" aria-hidden="true" />
          Imprimir factura
        </button>
      )}
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Órdenes de entrega</h1>
          <p className="text-sm text-gray-600">Pedidos pendientes de entrega, remitos y cierre administrativo.</p>
        </div>
        <ResponsiveActionBar>
          <button
            type="button"
            onClick={openHistoryModal}
            className={`inline-flex items-center gap-2 rounded border px-3 py-2 text-sm hover:bg-gray-50 ${fullWidthButtonClass}`}
          >
            <Printer className="h-4 w-4" aria-hidden="true" />
            Historial de pedidos
          </button>
          {canSyncDrive(user) && (
            <button
              type="button"
              onClick={handleDriveSync}
              disabled={driveSyncing}
              className={`inline-flex items-center gap-2 rounded border px-3 py-2 text-sm hover:bg-gray-50 disabled:opacity-50 ${fullWidthButtonClass}`}
            >
              <CloudUpload className="h-4 w-4" aria-hidden="true" />
              {driveSyncing ? "Sincronizando..." : "Sincronizar con Drive"}
            </button>
          )}
          {canCreate && (
            <button
              type="button"
              onClick={() => setCreateModalOpen(true)}
              className={`inline-flex items-center gap-2 rounded bg-blue-600 px-3 py-2 text-sm text-white hover:bg-blue-700 ${fullWidthButtonClass}`}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Nueva orden de entrega
            </button>
          )}
          {canGenerateRemito && (
            <button
              type="button"
              disabled={!selectedOrders.length || saving}
              onClick={() => openRemitoModal()}
              className={`rounded bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-50 ${fullWidthButtonClass}`}
            >
              Generar remito Bejerman
            </button>
          )}
        </ResponsiveActionBar>
      </div>

      <div className="grid gap-2 border p-3 sm:grid-cols-2 lg:grid-cols-[150px_150px_minmax(190px,230px)_minmax(220px,1fr)_auto] lg:items-end">
        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Estado</span>
          <select
            value={filters.status}
            onChange={updateFilter("status")}
            className="h-9 w-full rounded border px-2"
          >
            <option value={PENDING_DELIVERY_STATUS_FILTER}>Pedidos pendientes</option>
            <option value="">Todos</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Tipo</span>
          <select
            value={filters.deliveryType}
            onChange={updateFilter("deliveryType")}
            className="h-9 w-full rounded border px-2"
          >
            <option value="">Todos</option>
            {Object.entries(TYPE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <div className="text-sm">
          <span className="mb-1 block text-xs uppercase text-gray-500">Ordenar por</span>
          <div className="flex gap-1">
            <select
              value={activeSort.field}
              onChange={(event) => changeSortField(event.target.value)}
              className="h-9 w-full min-w-0 rounded border px-2"
              aria-label="Ordenar la lista"
            >
              <option value="">Más nuevas primero</option>
              {DELIVERY_ORDER_SORT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={!activeSort.field}
              onClick={toggleSortDirection}
              className="flex h-9 shrink-0 items-center justify-center rounded border px-2 hover:bg-gray-50 disabled:opacity-40"
              aria-label={activeSortDirection === "desc" ? "Cambiar a orden ascendente" : "Cambiar a orden descendente"}
              title={activeSortDirection === "desc" ? "Descendente" : "Ascendente"}
            >
              {activeSortDirection === "desc" ? (
                <ArrowDown aria-hidden="true" className="h-4 w-4" />
              ) : (
                <ArrowUp aria-hidden="true" className="h-4 w-4" />
              )}
            </button>
          </div>
        </div>
        <label className="text-sm sm:col-span-2 lg:col-span-1">
          <span className="mb-1 block text-xs uppercase text-gray-500">Buscar</span>
          <input
            value={searchText}
            onChange={(event) => setSearchText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") applySearch();
            }}
            className="h-9 w-full rounded border px-2"
            placeholder="Orden, cliente, artículo, partida o vendedor"
          />
        </label>
        <button type="button" onClick={applySearch} className="h-9 rounded border px-3 text-sm hover:bg-gray-50 sm:col-span-2 lg:col-span-1">
          Aplicar
        </button>
      </div>

      {error && <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
      {driveSyncMessage && (
        <div className="rounded border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          {driveSyncMessage}
        </div>
      )}
      {manualInvoicePrint?.blob && (
        <div className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          <button
            type="button"
            onClick={openManualInvoicePrint}
            className="inline-flex items-center gap-2 rounded border border-amber-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-amber-100"
          >
            <Printer className="h-4 w-4" aria-hidden="true" />
            Abrir e imprimir factura
          </button>
        </div>
      )}

      <MobileDataList>
        {loading && !orders.length && <MobileDataCard className="text-center text-gray-500">Cargando...</MobileDataCard>}
        {orders.map((order) => {
            const articles = deliveryOrderItemsSummary(order);
            return (
              <MobileDataCard
                key={order.id}
                className={`${pendingArmadoRowClass(order)} cursor-pointer`}
                onClick={() => openDetailOrder(order)}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    {renderOrderNumber(order)}
                    <div className="mt-1 break-words text-sm text-gray-700">{order.customerName || "-"}</div>
                  </div>
                  <input
                    type="checkbox"
                    checked={selected.includes(order.id)}
                    onClick={(event) => event.stopPropagation()}
                    onChange={() => toggleSelected(order.id)}
                    disabled={!canSelectForRemito(order)}
                    className="h-5 w-5 shrink-0 cursor-pointer rounded border-gray-300 accent-slate-900 disabled:cursor-not-allowed disabled:opacity-40"
                    aria-label={`Seleccionar ${order.orderNumber || "orden"}`}
                  />
                </div>
                <div className="mt-3 grid grid-cols-1 gap-2 min-[420px]:grid-cols-2">
                  <MobileDataField label="Tipo" value={TYPE_LABELS[order.deliveryType] || order.deliveryType} />
                  <MobileDataField label="Empresa" value={deliveryOrderCompanyLabel(order)} />
                  <MobileDataField label="Estado">
                    <OrderStatusCell order={order} />
                  </MobileDataField>
                  <MobileDataField label="Artículos" className="min-[420px]:col-span-2">
                    <div className="font-medium">{articles.primary}</div>
                    {articles.secondary && <div className="text-xs text-gray-500">{articles.secondary}</div>}
                  </MobileDataField>
                  <MobileDataField label="Comercial" value={deliveryOrderCommercialLabel(order) || "-"} />
                  <MobileDataField label="Factura">
                    {renderOrderInvoice(order)}
                  </MobileDataField>
                  <MobileDataField label="Remito" className="min-[420px]:col-span-2">
                    {renderOrderRemito(order)}
                  </MobileDataField>
                </div>
                <div className="mt-3 border-t border-gray-100 pt-2">{renderOrderActions(order)}</div>
              </MobileDataCard>
            );
        })}
        {!loading && !orders.length && <MobileDataCard className="text-center text-gray-500">Sin órdenes.</MobileDataCard>}
      </MobileDataList>

      <DesktopTableWrap className="border">
        <table className="min-w-full text-sm">
          <thead className="bg-gray-50 text-left text-xs uppercase text-gray-500">
            <tr>
              <th className="px-2 py-2"></th>
              <SortableTh field="orden" sort={sort} onSortChange={updateSort} className="w-[116px] px-2 py-2">Orden</SortableTh>
              <SortableTh field="cliente" sort={sort} onSortChange={updateSort} className="px-2 py-2">Cliente</SortableTh>
              <SortableTh field="tipo" sort={sort} onSortChange={updateSort} className="px-2 py-2">Tipo</SortableTh>
              <SortableTh field="estado" sort={sort} onSortChange={updateSort} className="px-2 py-2">Estado</SortableTh>
              <SortableTh field="articulos" sort={sort} onSortChange={updateSort} className="px-2 py-2">Artículos</SortableTh>
              <SortableTh field="comercial" sort={sort} onSortChange={updateSort} className="px-2 py-2">Comercial</SortableTh>
              <SortableTh field="remito" sort={sort} onSortChange={updateSort} className="px-2 py-2">Remito</SortableTh>
              <SortableTh field="factura" sort={sort} onSortChange={updateSort} className="px-2 py-2">Factura</SortableTh>
              <th className="px-2 py-2">Acciones</th>
            </tr>
          </thead>
          <tbody>
            {loading && !orders.length ? (
              <tr>
                <td colSpan={10} className="px-3 py-8 text-center text-gray-500">
                  Cargando...
                </td>
              </tr>
            ) : (
              orders.map((order) => {
                return (
                <tr
                  key={order.id}
                  onClick={() => openDetailOrder(order)}
                  className={`cursor-pointer border-t align-top hover:bg-gray-50 ${pendingArmadoRowClass(order)}`}
                >
                  <td className="px-3 py-2" onClick={(event) => event.stopPropagation()}>
                    <input
                      type="checkbox"
                      checked={selected.includes(order.id)}
                      onChange={() => toggleSelected(order.id)}
                      disabled={!canSelectForRemito(order)}
                      className="h-5 w-5 cursor-pointer rounded border-gray-300 align-middle accent-slate-900 disabled:cursor-not-allowed disabled:opacity-40"
                    />
                  </td>
                  <td className="w-[116px] px-2 py-2">
                    {renderOrderNumber(order)}
                  </td>
                  <td className="px-2 py-2">{order.customerName || "-"}</td>
                  <td className="px-2 py-2">
                    <div>{TYPE_LABELS[order.deliveryType] || order.deliveryType}</div>
                    <div className="mt-0.5 text-xs text-gray-500">{deliveryOrderCompanyLabel(order)}</div>
                  </td>
                  <td className="px-2 py-2">
                    <OrderStatusCell order={order} />
                  </td>
                  <td className="px-2 py-2"><ArticlesCell order={order} /></td>
                  <td className="px-2 py-2 text-xs text-gray-600">{deliveryOrderCommercialLabel(order) || "-"}</td>
                  <td className="px-2 py-2">
                    {renderOrderRemito(order)}
                  </td>
                  <td className="px-2 py-2">
                    {renderOrderInvoice(order)}
                  </td>
                  <td className="px-2 py-2">
                    {renderOrderActions(order)}
                  </td>
                </tr>
                );
              })
            )}
            {!loading && !orders.length && (
              <tr>
                <td colSpan={10} className="px-3 py-8 text-center text-gray-500">
                  Sin órdenes.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </DesktopTableWrap>
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-gray-600">
        <div>
          {total > 0
            ? `Mostrando ${page * PAGE_SIZE + 1}-${page * PAGE_SIZE + orders.length} de ${total}`
            : "Sin resultados"}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setPage((current) => Math.max(0, current - 1))}
            disabled={loading || page === 0}
            className="h-9 rounded border px-3 text-sm hover:bg-gray-50 disabled:opacity-50"
          >
            Anterior
          </button>
          <span className="min-w-[90px] text-center">
            Página {page + 1} de {Math.max(1, Math.ceil(total / PAGE_SIZE))}
          </span>
          <button
            type="button"
            onClick={() => setPage((current) => current + 1)}
            disabled={loading || (page + 1) * PAGE_SIZE >= total}
            className="h-9 rounded border px-3 text-sm hover:bg-gray-50 disabled:opacity-50"
          >
            Siguiente
          </button>
        </div>
      </div>
      <DeliveryOrderRemitoModal
        open={remitoModalOpen}
        orders={remitoOrders}
        canAssignArticles={canAssignArticles}
        onClose={() => setRemitoModalOpen(false)}
        onGenerated={(result, options = {}) => {
          const refreshedOrders = Array.isArray(result?.orders)
            ? result.orders.filter((order) => order?.id)
            : result?.order?.id
              ? [result.order]
              : [];
          if (refreshedOrders.length) mergeRefreshedOrders(refreshedOrders);
          if (options.keepOpen) return;
          setRemitoModalOpen(false);
          setSelected([]);
          load();
        }}
      />
      <DeliveryOrderManualRemitoModal
        open={Boolean(manualRemitoOrder)}
        order={manualRemitoOrder}
        onClose={() => setManualRemitoOrder(null)}
        onSaved={(result, options = {}) => {
          if (result?.order?.id) {
            mergeRefreshedOrders([result.order]);
            if (options.keepOpen) setManualRemitoOrder(result.order);
          }
          load();
          if (options.keepOpen) return;
          setManualRemitoOrder(null);
        }}
      />
      <OrderHistoryModal
        open={historyModalOpen}
        loading={historyLoading}
        items={orderHistory}
        onClose={() => setHistoryModalOpen(false)}
      />
      <DeliveryOrderDetailModal
        open={Boolean(detailOrder)}
        order={detailOrder}
        canEdit={canEditCommercialFields(user) && isEditableOrder(detailOrder)}
        canEditPartidas={canAssignArticles && isEditableOrder(detailOrder)}
        canEditPriority={canEditCommercialFields(user) && isPriorityEditableOrder(detailOrder)}
        priorityBusy={saving}
        onTogglePriority={() => handleTogglePriority(detailOrder)}
        canCorrectCommercialTerms={canCorrectCommercialTerms(user, detailOrder)}
        canPrintInvoice={canPrintInvoiceForOrder(user, detailOrder)}
        canGenerateRemito={canGenerateRemito && canSelectForRemito(detailOrder)}
        onGenerateRemito={() => {
          const target = detailOrder;
          setDetailOrder(null);
          openRemitoModal([target]);
        }}
        onEdit={() => openEditOrder(detailOrder)}
        onEditPartidas={() => setPartidasOrder(detailOrder)}
        onCorrectCommercialTerms={() => openCommercialCorrection(detailOrder)}
        onPrintInvoice={() => handlePrintInvoice(detailOrder)}
        onPrintExitOrder={openExitRemito}
        onOrderChanged={(updated) => {
          if (!updated?.id) return;
          setDetailOrder(updated);
          mergeRefreshedOrders([updated]);
        }}
        onClose={() => setDetailOrder(null)}
      />
      <DeliveryOrderCommercialCorrectionModal
        open={Boolean(commercialCorrectionOrder)}
        order={commercialCorrectionOrder}
        onClose={() => setCommercialCorrectionOrder(null)}
        onSaved={handleCommercialCorrectionSaved}
      />
      <NewDeliveryOrderModal
        open={createModalOpen}
        onClose={() => {
          setCreateModalOpen(false);
          setCreatePrefill(null);
        }}
        formProps={{ canEditItemDiscounts: canEditItemDiscounts(user), prefill: createPrefill }}
        onCreated={() => {
          setError("");
          load();
        }}
      />
      <NewDeliveryOrderModal
        open={Boolean(editingOrder)}
        order={editingOrder}
        onClose={() => {
          setEditingOrder(null);
          if (reviewReturnTo) navigate(reviewReturnTo);
        }}
        formProps={{ canEditItemDiscounts: canEditItemDiscounts(user) }}
        onCreated={() => {
          setError("");
          setEditingOrder(null);
          if (reviewReturnTo) {
            navigate(reviewReturnTo);
          } else {
            load();
          }
        }}
      />
      <NewDeliveryOrderModal
        open={Boolean(partidasOrder)}
        order={partidasOrder}
        title="Cargar partidas"
        description="Registre las partidas que Recepción tomó del depósito. La orden no se marca como preparada en este paso."
        submitLabel="Guardar partidas"
        formProps={{
          readOnlyHeader: true,
          readOnlyItems: true,
          partidasOpenByDefault: true,
          partidasSubmitRequiresAll: false,
          onPartidasSubmit: saveDetailPartidas,
        }}
        onClose={() => setPartidasOrder(null)}
        onCreated={(saved) => {
          setError("");
          setPartidasOrder(null);
          if (saved?.id) setDetailOrder(saved);
          load();
        }}
      />
    </div>
  );
}

function DetailField({ label, value, children, className = "" }) {
  return (
    <div className={className}>
      <div className="text-[11px] font-semibold uppercase text-gray-500">{label}</div>
      <div className="mt-0.5 break-words text-sm text-gray-900">{children ?? value ?? "-"}</div>
    </div>
  );
}

function DeliveryOrderDetailModal({
  open,
  order,
  canEdit,
  canEditPartidas,
  canEditPriority,
  priorityBusy,
  onTogglePriority,
  canCorrectCommercialTerms,
  canPrintInvoice,
  canGenerateRemito,
  onEdit,
  onEditPartidas,
  onCorrectCommercialTerms,
  onPrintInvoice,
  onPrintExitOrder,
  onGenerateRemito,
  onOrderChanged,
  onClose,
}) {
  const navigate = useNavigate();

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open || !order) return null;

  const items = Array.isArray(order.items) ? order.items : [];
  const isServiceRelease = order.deliveryType === "service_release";
  const currency = deliveryOrderPriceCurrency(order);
  const timeline = [
    ["Creada", order.createdAt],
    ["Preparada", order.preparedAt],
    ["Entregada", order.deliveredAt],
    ["Facturada", order.invoicedAt],
    ["Cancelada", order.cancelledAt],
  ].filter(([, value]) => value);

  return (
    <ResponsiveModalOverlay role="dialog" aria-modal="true" align="center" onClick={onClose}>
      <ResponsiveModalPanel
        scroll={false}
        className="flex max-w-6xl flex-col"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b px-4 py-3 sm:px-5 sm:py-4">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">{order.orderNumber || "Orden de entrega"}</h2>
            <p className="text-sm text-gray-600">{order.customerName || "-"}</p>
          </div>
          <div className="flex items-center gap-2">
            {canPrintInvoice && (
              <button
                type="button"
                onClick={onPrintInvoice}
                className="inline-flex items-center gap-2 rounded border px-3 py-2 text-sm hover:bg-gray-50"
              >
                <Printer className="h-4 w-4" aria-hidden="true" />
                Imprimir factura
              </button>
            )}
            {canEdit && (
              <button
                type="button"
                onClick={onEdit}
                className="inline-flex items-center gap-2 rounded border px-3 py-2 text-sm hover:bg-gray-50"
              >
                <Pencil className="h-4 w-4" aria-hidden="true" />
                Editar orden
              </button>
            )}
            {canCorrectCommercialTerms && (
              <button
                type="button"
                onClick={onCorrectCommercialTerms}
                className="inline-flex items-center gap-2 rounded border px-3 py-2 text-sm hover:bg-gray-50"
              >
                <Pencil className="h-4 w-4" aria-hidden="true" />
                Corregir precio/plazo
              </button>
            )}
            {canGenerateRemito && (
              <button
                type="button"
                onClick={onGenerateRemito}
                className="inline-flex items-center gap-2 rounded bg-slate-900 px-3 py-2 text-sm text-white hover:bg-slate-800"
              >
                <FileText className="h-4 w-4" aria-hidden="true" />
                Generar remito Bejerman
              </button>
            )}
            <button type="button" className="text-sm text-gray-500 hover:text-gray-900" onClick={onClose}>
              Cerrar
            </button>
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-auto p-3 sm:p-5">
          <div className="grid grid-cols-1 gap-3 rounded border bg-gray-50 p-3 sm:grid-cols-2 lg:grid-cols-4">
            <DetailField label="Cliente" value={order.customerName || "-"} className="lg:col-span-2" />
            <DetailField label="Cliente Bejerman" value={deliveryOrderBejermanCustomerLabel(order) || "-"} />
          <DetailField label="Estado">
              <OrderStatusCell order={order} />
          </DetailField>
            <DetailField label="Concepto" value={TYPE_LABELS[order.deliveryType] || order.deliveryType || "-"} />
            <DetailField label="Empresa" value={deliveryOrderCompanyLabel(order)} />
            <DetailField label="Vendedor" value={order.sellerName || order.sellerCode || "-"} />
            <DetailField label="Fecha" value={order.orderDate || "-"} />
            <DetailField label="Condición" value={order.commercialCondition || "-"} />
            <DetailField label="Plazo comercial" value={order.commercialDeadline || "-"} />
            <DetailField label="Moneda" value={currency === "USD" ? "U$S" : "$"} />
            <DetailField label="TC" value={order.commercialExchangeRate || "-"} />
            <DetailField label="Prioridad">
              <div className="flex flex-wrap items-center gap-2">
                <span>{isUrgentOrder(order) ? "Urgente" : "Normal"}</span>
                {canEditPriority && (
                  <button
                    type="button"
                    onClick={onTogglePriority}
                    disabled={priorityBusy}
                    className="rounded border px-2 py-0.5 text-xs hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {isUrgentOrder(order) ? "Quitar urgencia" : "Marcar urgente"}
                  </button>
                )}
              </div>
            </DetailField>
            <DetailField label="Remitos">
              <RemitoDocuments order={order} />
            </DetailField>
            <DetailField label="Factura" value={order.invoiceNumber || "-"} />
            <DetailField
              label="Leyenda general remito"
              value={order.remitoGeneralLegend || (order.deliveryType === "rental" ? "Se entrega en alquiler" : "-")}
              className="lg:col-span-2"
            />
          </div>

          {isSwapOrder(order) ? (
            <DeliveryOrderSwapReceivedPanel order={order} onOrderChanged={onOrderChanged} />
          ) : null}

          <div className="mt-4">
            <h3 className="text-sm font-semibold text-gray-900">
              {isSwapOrder(order) ? "Lo que se entrega en venta" : "Artículos"}
            </h3>
            <div className="mt-2 overflow-hidden rounded border">
              <table className="min-w-full text-left text-sm">
                <thead className="bg-gray-50 text-xs uppercase text-gray-500">
                  <tr>
                    {isServiceRelease && <th className="px-3 py-2 font-medium">OS</th>}
                    <th className="px-3 py-2 font-medium">Código</th>
                    <th className="px-3 py-2 font-medium">Detalle</th>
                    <th className="px-3 py-2 font-medium">Cantidad</th>
                    <th className="px-3 py-2 font-medium">Precio</th>
                    <th className="px-3 py-2 font-medium">Partidas</th>
                  </tr>
                </thead>
                <tbody className="divide-y bg-white">
                  {items.map((item) => {
                    const itemCurrency = deliveryOrderItemPriceCurrency(item, order);
                    const canOmitPartida = deliveryOrderItemCanOmitPartida(order, item);
                    const partidas = Array.isArray(item.partidas) && item.partidas.length
                      ? item.partidas
                      : item.partida
                        ? [{ partida: item.partida, assignedQuantity: item.quantity, partidaExpirationDate: item.partidaExpirationDate }]
                        : [];
                    const itemIngresoId = item.ingresoId || (items.length === 1 ? order.ingresoId : "");
                    const itemServiceReference = formatServiceOrderReference(itemIngresoId);
                    return (
                      <tr key={item.id || `${item.articleCode}-${item.description}`} className="align-top">
                        {isServiceRelease && (
                          <td className="whitespace-nowrap px-3 py-2">
                            <div className="flex flex-col items-start">
                              {itemIngresoId ? (
                                <button
                                  type="button"
                                  onClick={() => {
                                    onClose();
                                    navigate(`/ingresos/${itemIngresoId}`);
                                  }}
                                  className="font-mono text-xs font-semibold text-sky-700 hover:underline"
                                  title="Ir a la orden de servicio"
                                >
                                  {itemServiceReference || "-"}
                                </button>
                              ) : (
                                <div className="font-mono text-xs font-semibold text-gray-900">{itemServiceReference || "-"}</div>
                              )}
                              {itemIngresoId && (
                                <button
                                  type="button"
                                  onClick={() => onPrintExitOrder?.(itemIngresoId)}
                                  className="mt-1 inline-flex items-center gap-1 text-xs text-blue-700 hover:underline"
                                >
                                  <Printer className="h-3.5 w-3.5" aria-hidden="true" />
                                  Imprimir
                                </button>
                              )}
                            </div>
                          </td>
                        )}
                        <td className="px-3 py-2 font-mono text-xs text-sky-700">{item.articleCode || "-"}</td>
                        <td className="px-3 py-2">
                          <div className="font-medium text-gray-900">{item.articleName || item.description || "-"}</div>
                          {item.description && item.description !== item.articleName && (
                            <div className="mt-0.5 text-xs text-gray-500">{item.description}</div>
                          )}
                          {item.remitoArticleLegend && (
                            <div className="mt-1 rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs text-slate-700">
                              <span className="font-medium">Accesorios / leyenda:</span> {item.remitoArticleLegend}
                            </div>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2">{formatQuantity(item.quantity)}</td>
                        <td className="whitespace-nowrap px-3 py-2">
                          <div>{formatMoney(item.unitPrice, itemCurrency)}</div>
                          {Number(item.discountPercent || 0) > 0 && (
                            <div className="mt-0.5 text-xs text-emerald-700">
                              Desc. {formatPercent(item.discountPercent)}% - Neto {formatMoney(item.netSubtotal, itemCurrency)}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2">
                          {partidas.length ? (
                            <div className="space-y-1">
                              {partidas.map((partida, partidaIndex) => (
                                <div key={`${partida.partida}-${partidaIndex}`} className="text-xs text-gray-700">
                                  <span className="font-mono font-semibold">{partida.partida || "-"}</span>
                                  <span> · Cant. {formatQuantity(partida.assignedQuantity)}</span>
                                  {partida.partidaExpirationDate && <span> · Vto. {partida.partidaExpirationDate}</span>}
                                  {partida.stockDepositCode && <span> · Dep. {partida.stockDepositCode}</span>}
                                </div>
                              ))}
                              {canEditPartidas && (
                                <button
                                  type="button"
                                  onClick={onEditPartidas}
                                  className="mt-1 rounded border px-2 py-1 text-xs text-sky-800 hover:bg-sky-50"
                                >
                                  Editar partidas
                                </button>
                              )}
                            </div>
                          ) : (
                            <div className="space-y-1">
                              <span className={`block text-xs ${canOmitPartida ? "text-emerald-700" : "text-amber-700"}`}>
                                {canOmitPartida ? "No requiere partida en Bejerman" : "Sin partidas indicadas"}
                              </span>
                              {canEditPartidas && !canOmitPartida && (
                                <button
                                  type="button"
                                  onClick={onEditPartidas}
                                  className="rounded border px-2 py-1 text-xs text-sky-800 hover:bg-sky-50"
                                >
                                  Cargar partidas
                                </button>
                              )}
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                  {!items.length && (
                    <tr>
                      <td colSpan={isServiceRelease ? 6 : 5} className="px-3 py-8 text-center text-gray-500">
                        Sin artículos.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-2">
            <DetailField label="Comentarios">
              <div className="whitespace-pre-wrap rounded border bg-white p-3 text-sm text-gray-800">{order.rawPedido || "-"}</div>
            </DetailField>
            <DetailField label="Eventos">
              <div className="rounded border bg-white p-3 text-sm text-gray-800">
                {timeline.length ? (
                  <div className="space-y-1">
                    {timeline.map(([label, value]) => (
                      <div key={label} className="flex justify-between gap-3">
                        <span className="text-gray-600">{label}</span>
                        <span className="text-right">{formatDateTime(value)}</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  "-"
                )}
              </div>
            </DetailField>
          </div>
        </div>
      </ResponsiveModalPanel>
    </ResponsiveModalOverlay>
  );
}

function OrderHistoryModal({ open, loading, items, onClose }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <ResponsiveModalOverlay role="dialog" aria-modal="true" onClick={onClose}>
      <ResponsiveModalPanel
        className="max-w-5xl overflow-hidden"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 border-b px-4 py-3 sm:px-5 sm:py-4">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">Historial de pedidos</h2>
            <p className="text-sm text-gray-600">Pedidos entregados o cerrados con remito.</p>
          </div>
          <button type="button" className="rounded p-2 text-gray-500 hover:bg-gray-100 hover:text-gray-900" onClick={onClose} aria-label="Cerrar">
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <div className="max-h-[calc(100dvh-5rem)] overflow-auto">
          <table className="min-w-full text-left text-xs">
            <thead className="bg-gray-50 text-gray-500">
              <tr>
                <th className="px-4 py-2 font-medium">Orden</th>
                <th className="px-4 py-2 font-medium">Cliente</th>
                <th className="px-4 py-2 font-medium">Remito</th>
                <th className="px-4 py-2 font-medium">Estado</th>
                <th className="px-4 py-2 font-medium">Fechas</th>
                <th className="px-4 py-2 font-medium">Artículos</th>
                <th className="px-4 py-2 text-right font-medium">PDF</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {loading && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-gray-500">
                    Cargando...
                  </td>
                </tr>
              )}
              {!loading &&
                items.map((order) => {
                  const articles = deliveryOrderItemsSummary(order);
                  const group = order.bejermanRemitoGroup || {};
                  const remitos = deliveryOrderRemitos(order);
                  return (
                  <tr key={order.id} className="align-top hover:bg-gray-50">
                    <td className="px-4 py-3">
                      <OrderNumberCell value={order.orderNumber} />
                      {order.sourceReference && <div className="mt-1 text-[11px] text-gray-500">{order.sourceReference}</div>}
                    </td>
                    <td className="px-4 py-3">
                      <div>{order.customerName || "-"}</div>
                      {order.bejermanCustomerCode && <div className="text-[11px] text-gray-500">{order.bejermanCustomerCode}</div>}
                    </td>
                    <td className="px-4 py-3">
                      <RemitoDocuments order={order} showLinks={false} />
                      <div className="text-[11px] text-gray-500">
                        {[group.comprobanteTipo, group.operationCode, group.depositCode].filter(Boolean).join(" / ") || "-"}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <StatusChip status={order.status} />
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-gray-600">
                      <div>Remito: {formatDateTime(group.generatedAt || order.preparedAt)}</div>
                      <div className="mt-1">Entrega: {formatDateTime(order.deliveredAt)}</div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-gray-900">{articles.primary}</div>
                      {articles.secondary && <div className="mt-1 max-w-sm text-[11px] text-gray-500">{articles.secondary}</div>}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      <div className="space-y-2 text-left">
                        {remitos.map((remito, index) => (
                          <RemitoDocumentLinks
                            key={remito?.linkId || remito?.id || remito?.groupId || index}
                            remito={remito}
                            includeNumber={remitos.length > 1}
                            emptyLabel="Sin PDF"
                          />
                        ))}
                        {!remitos.length && <span className="text-gray-500">Pendiente</span>}
                      </div>
                    </td>
                  </tr>
                  );
                })}
              {!loading && !items.length && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-gray-500">
                    Todavía no hay pedidos entregados.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </ResponsiveModalPanel>
    </ResponsiveModalOverlay>
  );
}

function NewDeliveryOrderModal({
  open,
  order = null,
  onClose,
  onCreated,
  title = "",
  description = "",
  submitLabel = "",
  formProps = {},
}) {
  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <ResponsiveModalOverlay role="dialog" aria-modal="true" align="center">
      <ResponsiveModalPanel
        scroll={false}
        className="flex max-w-7xl flex-col"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex shrink-0 items-center justify-between gap-3 border-b px-4 py-3 sm:px-5 sm:py-4">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">{title || (order?.id ? "Editar orden de entrega" : "Nueva orden de entrega")}</h2>
            <p className="text-sm text-gray-600">{description || "Clientes, artículos, partidas y comentarios de la entrega."}</p>
          </div>
          <button type="button" className="text-sm text-gray-500 hover:text-gray-900" onClick={onClose}>
            Cerrar
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-auto p-3 sm:p-5">
          <DeliveryOrderCreateForm
            compact
            initialOrder={order}
            submitLabel={submitLabel || (order?.id ? "Guardar cambios" : "Crear entrega")}
            onCancel={onClose}
            onCreated={(created) => {
              if (onCreated) onCreated(created);
              onClose();
            }}
            {...formProps}
          />
        </div>
      </ResponsiveModalPanel>
    </ResponsiveModalOverlay>
  );
}
