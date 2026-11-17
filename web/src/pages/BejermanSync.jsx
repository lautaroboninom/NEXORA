import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileText,
  Loader2,
  MapPin,
  Pencil,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  X,
  XCircle,
} from "lucide-react";
import {
  getBejermanArticles,
  getBejermanJobs,
  getBejermanPartidaStock,
  getBejermanPdfOutputSettings,
  getBejermanRemitoProcesses,
  getDeviceEditable,
  patchDeviceEditable,
  postBejermanArticleMapping,
  postBejermanJobCancel,
  postBejermanJobDiagnose,
  postBejermanJobRetry,
  postBejermanRemitoProcessRetry,
  postIngresoConflictoEvidencia,
  postIngresoConflictoResolver,
  putBejermanPdfOutputSettings,
} from "../lib/api";
import { PDF_REPRINT_STEPS, reservePdfWindow, waitForPdfBlob } from "../lib/pdf";
import { remitoDocumentLabel, remitoPdfUnavailableReason, remitoPrintableLabel } from "../lib/remitos";
import { useAuth } from "../context/AuthContext";
import { can, PERMISSION_CODES } from "../lib/permissions";
import {
  formatDateOnly,
  formatDateTime,
  formatOS,
  localDateInputValue,
  parseDateLocal,
} from "../lib/ui-helpers";
import BejermanPdfQueuePanel from "../components/BejermanPdfQueuePanel.jsx";
import DeviceIdentifier from "../components/DeviceIdentifier.jsx";
import { DesktopTableWrap, MobileDataCard, MobileDataField, MobileDataList } from "../components/Responsive.jsx";
import { MobileSortControl, SortableTh } from "../components/TableSortControls.jsx";
import { sortRows } from "../lib/table-sort.js";

const STATUS_LABELS = {
  pending: "En cola",
  running: "Procesando",
  succeeded: "Correcta",
  generated: "Generado",
  failed: "Fallida",
  failed_review: "Revisión requerida",
  blocked: "Bloqueada",
  cancelled: "Descartada",
  // Estados propios de los remitos de orden de entrega.
  reserved: "Reservado",
  sending: "Enviando",
  sent_unknown: "Sin confirmar",
  reconciled: "Asociado",
};

const STATUS_CLASS = {
  pending: "bg-slate-100 text-slate-700 border-slate-200",
  running: "bg-blue-50 text-blue-700 border-blue-200",
  succeeded: "bg-emerald-50 text-emerald-700 border-emerald-200",
  generated: "bg-emerald-50 text-emerald-700 border-emerald-200",
  failed: "bg-rose-50 text-rose-700 border-rose-200",
  failed_review: "bg-orange-50 text-orange-800 border-orange-200",
  blocked: "bg-amber-50 text-amber-800 border-amber-200",
  cancelled: "bg-gray-100 text-gray-600 border-gray-300",
  reserved: "bg-slate-100 text-slate-700 border-slate-200",
  sending: "bg-blue-50 text-blue-700 border-blue-200",
  sent_unknown: "bg-orange-50 text-orange-800 border-orange-200",
  reconciled: "bg-emerald-50 text-emerald-700 border-emerald-200",
};

const TYPE_LABELS = {
  stock_entry_str: "Ingreso STR bloqueado",
  stock_str_to_stl: "STR a STL",
  stock_str_to_stc: "STR a STC",
  stock_str_to_stcl: "STR a STCL",
  stock_to_desguace: "Baja a DES",
  stock_from_desguace: "Alta a STR",
  stock_str_to_val: "STR a VAL",
  stock_val_to_stl: "VAL a STL (alta equipo propio)",
  stock_exit_rts: "Salida RTS bloqueada",
};

const REMITO_SOURCE_LABELS = {
  ingreso: "Ingreso de servicio",
  orden_entrega: "Orden de entrega",
  ingreso_conflicto: "Conflicto de ingreso",
};

const PROCESS_TYPE_LABELS = {
  all: "Todos",
  remito: "Remitos",
  stock: "Stock",
};

const PROCESS_KIND_LABELS = {
  remito: "Remito",
  stock: "Stock",
};

const PROCESS_SORT_OPTIONS = [
  { value: "estado_tipo", label: "Estado / Tipo" },
  { value: "documento", label: "Documento / OS" },
  { value: "referencia", label: "Referencia" },
  { value: "seguimiento", label: "Último intento" },
];

const PROCESS_STATUSES = ["failed_review", "failed", "blocked", "running", "pending", "generated", "succeeded", "cancelled"];

// Cómo mira el panel un operador: lo que tuvo un problema y hay que atender, lo que
// todavía se está moviendo y lo que ya salió bien. El orden de los grupos es también el
// orden de la lista: los problemas arriba. "Descartada" queda afuera: ya la decidió alguien.
const STATUS_GROUPS = [
  { value: "con_problemas", label: "Con problemas", statuses: ["failed_review", "failed", "blocked", "sent_unknown"] },
  { value: "en_curso", label: "En curso", statuses: ["pending", "running", "reserved", "sending"] },
  { value: "correctos", label: "Correctos", statuses: ["succeeded", "generated", "reconciled"] },
];

const STATUS_RANK = Object.fromEntries(
  STATUS_GROUPS.flatMap((group, index) => group.statuses.map((status) => [status, index])),
);

function processStatusRank(status) {
  return STATUS_RANK[status] ?? STATUS_GROUPS.length;
}

/** Estados que abarca el valor del filtro: un grupo o un estado puntual. */
function statusFilterValues(value) {
  const group = STATUS_GROUPS.find((item) => item.value === value);
  if (group) return group.statuses;
  return value ? [value] : [];
}

function sumStatusCounters(counters, statuses) {
  return statuses.reduce((acc, status) => acc + Number(counters?.[status] || 0), 0);
}

const AUTO_REFRESH_MS = 5000;

function normalizeCompanyOption(item) {
  const key = String(item?.key || item?.companyKey || "").trim().toUpperCase();
  if (!key) return null;
  return {
    key,
    label: item?.label || item?.companyLabel || key,
    bejermanCompany: item?.bejermanCompany || "",
    isTest: !!item?.isTest,
  };
}

function pdfSettingsCompanies(data) {
  const fromCompanies = Array.isArray(data?.companies) ? data.companies : [];
  const fromItems = Array.isArray(data?.items) ? data.items : [];
  const byKey = new Map();
  [...fromCompanies, ...fromItems].forEach((item) => {
    const normalized = normalizeCompanyOption(item);
    if (normalized && !byKey.has(normalized.key)) byKey.set(normalized.key, normalized);
  });
  return Array.from(byKey.values());
}

function normalizePdfSettingsForm(data) {
  const items = Array.isArray(data?.items) ? data.items : [];
  return items.map((item) => ({
    companyKey: item.companyKey || "",
    companyLabel: item.companyLabel || item.companyKey || "",
    bejermanCompany: item.bejermanCompany || "",
    remitosDir: item.remitos?.outputDir || "",
    facturasDir: item.facturas?.outputDir || "",
  })).filter((item) => item.companyKey);
}

function payloadText(value) {
  if (!value) return "{}";
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function jobMessage(row) {
  const raw = row?.last_error || "";
  let message = raw;
  const comparable = String(message)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\?/g, "")
    .toLowerCase();
  if (comparable.includes("articulo bejerman para restaurar stock en destino")) {
    message = "No se pudo restaurar stock en destino: falta definir el artículo Bejerman.";
  }
  const payload = row?.response_payload || {};
  const candidates = Array.isArray(payload.candidates) ? payload.candidates : [];
  const diagnostic = payload.stock_restore_diagnostic || null;
  const details = [];
  if (candidates.length > 1 && !message.toLowerCase().includes("candidato")) {
    details.push(`${candidates.length} candidatos posibles`);
  } else if (candidates.length === 0 && message.includes("artículo Bejerman")) {
    details.push("sin candidatos por marca/modelo/variante");
  }
  if (diagnostic?.source_deposit || diagnostic?.target_deposit) {
    details.push(`consultado ${diagnostic.source_deposit || "-"} → ${diagnostic.target_deposit || "-"}`);
  }
  return details.length ? `${message} (${details.join("; ")})` : (message || "Sin errores");
}

function resolutionCandidates(row) {
  const fromResolution = row?.article_resolution?.candidates;
  if (Array.isArray(fromResolution) && fromResolution.length) return fromResolution;
  const payloadCandidates = row?.response_payload?.candidates;
  return Array.isArray(payloadCandidates) ? payloadCandidates : [];
}

function scopeText(row) {
  const ctx = row?.article_resolution?.context || row || {};
  return [ctx.marca, ctx.modelo, ctx.variante].filter(Boolean).join(" ") || "-";
}

function articleMappingOf(row) {
  return row?.article_mapping || row?.article_resolution?.mapping || null;
}

function effectiveArticleCode(row) {
  const mappingCode = (articleMappingOf(row)?.article_code || "").trim();
  return mappingCode || (row?.article_code || "").trim();
}

function effectiveArticleDescription(row) {
  return (articleMappingOf(row)?.article_description || "").trim();
}

function trimValue(value) {
  return String(value || "").trim();
}

function processTypeValue(filters) {
  return filters?.process_type || "all";
}

function processDateMs(value) {
  const parsed = Date.parse(value || "");
  return Number.isFinite(parsed) ? parsed : 0;
}

function processAttemptedAt(row) {
  return row?.attempted_at || row?.updated_at || row?.generated_at || row?.created_at || "";
}

function processCreatedAt(row) {
  return row?.created_at || "";
}

function formatProcessDateTime(value) {
  if (!value) return "-";
  return new Date(value).toLocaleString("es-AR", { dateStyle: "short", timeStyle: "short" });
}

/** "2026-10-01" -> "01/10/2026", sin pasar por Date (que lo correría por la zona horaria). */
function isoDateLabel(value) {
  const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : String(value || "");
}

function stockApiFilters(filters) {
  return {
    status: statusFilterValues(filters.status).join(","),
    sync_type: filters.process_type === "stock" ? filters.sync_type : "",
    company_key: filters.company_key,
    q: filters.q,
    cliente: filters.cliente,
    articulo: filters.articulo,
    history: filters.history ? "1" : "",
  };
}

function remitoApiFilters(filters) {
  return {
    status: statusFilterValues(filters.status).join(","),
    source: filters.process_type === "remito" ? filters.source : "",
    company_key: filters.company_key,
    q: filters.q,
    cliente: filters.cliente,
    history: filters.history ? "1" : "",
  };
}

function candidateBadges(candidate) {
  const flags = candidate?.flags || {};
  const badges = [];
  if (candidate?.score !== undefined) badges.push(`Score ${candidate.score}`);
  if (flags.stock_by_partida === true) badges.push("Stock por partida");
  if (flags.participates_stock === true) badges.push("Participa en stock");
  if (flags.deposit) badges.push(`Depósito ${flags.deposit}`);
  return badges;
}

function ArticleCandidateCard({ candidate, onSelect, selected }) {
  const warnings = Array.isArray(candidate?.warnings) ? candidate.warnings : [];
  const reasons = Array.isArray(candidate?.reasons) ? candidate.reasons : [];
  return (
    <div className={`rounded border bg-white p-3 ${selected ? "border-emerald-500 ring-1 ring-emerald-500" : "border-gray-200"}`}>
      <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <div className="font-mono text-sm font-semibold text-gray-900">{candidate?.article_code || "-"}</div>
          <div className="mt-1 text-sm text-gray-800">{candidate?.article_description || "Sin descripción"}</div>
        </div>
        <button
          type="button"
          className="inline-flex h-8 shrink-0 items-center justify-center gap-1 rounded bg-emerald-700 px-3 text-xs font-medium text-white hover:bg-emerald-800"
          onClick={() => onSelect(candidate)}
        >
          <CheckCircle2 className="h-3.5 w-3.5" />
          Usar este artículo
        </button>
      </div>
      <div className="mt-2 flex flex-wrap gap-1">
        {candidateBadges(candidate).map((badge) => (
          <span key={badge} className="rounded border border-gray-200 bg-gray-50 px-2 py-0.5 text-[11px] text-gray-700">
            {badge}
          </span>
        ))}
      </div>
      {reasons.length > 0 && (
        <div className="mt-2 text-xs text-emerald-800">{reasons.join(" - ")}</div>
      )}
      {warnings.length > 0 && (
        <div className="mt-2 text-xs text-amber-800">{warnings.join(" - ")}</div>
      )}
    </div>
  );
}

function ArticleResolutionPanel({
  row,
  canManage,
  form,
  searchForm,
  searchState,
  onSelectCandidate,
  onUpdateManual,
  onUpdateSearch,
  onSearch,
  onConfirm,
}) {
  if (!canManage || row.status !== "blocked" || row.article_code) return null;
  const suggested = resolutionCandidates(row);
  const searchItems = Array.isArray(searchState?.items) ? searchState.items : [];
  const related = row?.article_resolution?.related_blocked_jobs || searchState?.related_blocked_jobs || 0;
  const selectedCode = (form.article_code || "").trim();
  const selectedDescription = form.article_description || form.selectedCandidate?.article_description || "";

  return (
    <div className="mb-3 rounded border border-gray-200 bg-white p-3">
      <div className="flex flex-col gap-1 md:flex-row md:items-start md:justify-between">
        <div>
          <div className="text-sm font-semibold text-gray-900">Resolver artículo Bejerman</div>
          <div className="text-xs text-gray-600">Aplica a marca + modelo + variante: {scopeText(row)}</div>
        </div>
        <div className="text-xs text-gray-600">{related} jobs relacionados para reabrir</div>
      </div>

      {suggested.length > 0 && (
        <div className="mt-3">
          <div className="mb-2 text-xs font-semibold uppercase text-gray-500">Candidatos sugeridos</div>
          <div className="grid gap-2 xl:grid-cols-2">
            {suggested.slice(0, 6).map((candidate, index) => (
              <ArticleCandidateCard
                key={`${candidate?.article_code || "candidate"}-${index}`}
                candidate={candidate}
                selected={selectedCode && selectedCode === candidate?.article_code}
                onSelect={onSelectCandidate}
              />
            ))}
          </div>
        </div>
      )}

      <div className="mt-3 grid gap-2 md:grid-cols-[1fr_auto]">
        <input
          className="h-9 rounded border border-gray-300 px-2 text-sm"
          value={searchForm.query || ""}
          onChange={(e) => onUpdateSearch(e.target.value)}
          placeholder="Buscar otro artículo por código o descripción"
        />
        <button
          type="button"
          className="inline-flex h-9 items-center justify-center gap-2 rounded border border-gray-300 px-3 text-sm hover:bg-gray-50 disabled:opacity-60"
          onClick={onSearch}
          disabled={searchState?.loading}
        >
          <Search className="h-4 w-4" />
          {searchState?.loading ? "Buscando..." : "Buscar"}
        </button>
      </div>

      {searchState?.error && (
        <div className="mt-2 rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{searchState.error}</div>
      )}

      {searchItems.length > 0 && (
        <div className="mt-3">
          <div className="mb-2 text-xs font-semibold uppercase text-gray-500">Resultados de búsqueda</div>
          <div className="grid gap-2 xl:grid-cols-2">
            {searchItems.map((candidate, index) => (
              <ArticleCandidateCard
                key={`search-${candidate?.article_code || "candidate"}-${index}`}
                candidate={candidate}
                selected={selectedCode && selectedCode === candidate?.article_code}
                onSelect={onSelectCandidate}
              />
            ))}
          </div>
        </div>
      )}

      <div className="mt-3 grid gap-2 md:grid-cols-[180px_1fr]">
        <input
          className="h-9 rounded border border-gray-300 px-2 text-sm"
          value={form.article_code || ""}
          onChange={(e) => onUpdateManual("article_code", e.target.value)}
          placeholder="Código manual"
        />
        <input
          className="h-9 rounded border border-gray-300 px-2 text-sm"
          value={form.article_description || ""}
          onChange={(e) => onUpdateManual("article_description", e.target.value)}
          placeholder="Descripción opcional"
        />
      </div>

      {selectedCode && (
        <div className="mt-3 rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-950">
          <div className="font-semibold">Confirmar mapeo</div>
          <div className="mt-1 text-xs">
            Equipo: {scopeText(row)}. Artículo: <span className="font-mono">{selectedCode}</span>
            {selectedDescription ? ` - ${selectedDescription}` : ""}. Se reabrirán {related} jobs relacionados.
          </div>
          <button
            type="button"
            className="mt-2 inline-flex h-9 items-center justify-center gap-2 rounded bg-emerald-700 px-3 text-sm text-white hover:bg-emerald-800"
            onClick={onConfirm}
          >
            <CheckCircle2 className="h-4 w-4" />
            Confirmar y reabrir
          </button>
        </div>
      )}
    </div>
  );
}

function BejermanEditModal({
  modal,
  onClose,
  onChangeDevice,
  onChangeArticle,
  onChangeSearch,
  onSearch,
  onSelectCandidate,
  onSave,
}) {
  if (!modal) return null;
  const row = modal.row || {};
  const device = modal.device || {};
  const deviceForm = modal.deviceForm || {};
  const articleForm = modal.articleForm || {};
  const searchItems = Array.isArray(modal.searchItems) ? modal.searchItems : [];
  const selectedCode = trimValue(articleForm.article_code);
  const title = scopeText(row);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div className="w-full max-w-4xl max-h-[92vh] overflow-y-auto rounded bg-white shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3 border-b border-gray-200 p-4">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold text-gray-900">Editar equipo Bejerman</h2>
            <div className="mt-1 truncate text-sm text-gray-600">{title}</div>
          </div>
          <button
            type="button"
            className="inline-flex h-8 w-8 items-center justify-center rounded border border-gray-300 hover:bg-gray-50 disabled:opacity-60"
            onClick={onClose}
            disabled={modal.saving}
            aria-label="Cerrar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-4">
          {modal.error && (
            <div className="mb-3 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{modal.error}</div>
          )}

          {modal.loading ? (
            <div className="py-8 text-center text-sm text-gray-500">Cargando equipo...</div>
          ) : (
            <div className="space-y-4">
              <div className="grid gap-3 rounded border border-gray-200 bg-gray-50 p-3 text-sm md:grid-cols-4">
                <div>
                  <div className="text-xs font-medium text-gray-500">Equipo</div>
                  <div className="font-medium text-gray-900">#{row.device_id || device.id || "-"}</div>
                </div>
                <div>
                  <div className="text-xs font-medium text-gray-500">Cliente</div>
                  <div className="truncate text-gray-900">{device.customer_nombre || row.cliente || "-"}</div>
                </div>
                <div>
                  <div className="text-xs font-medium text-gray-500">Marca</div>
                  <div className="truncate text-gray-900">{device.marca || row.marca || "-"}</div>
                </div>
                <div>
                  <div className="text-xs font-medium text-gray-500">Modelo</div>
                  <div className="truncate text-gray-900">{device.modelo || row.modelo || "-"}</div>
                </div>
              </div>

              <div className="grid gap-4 lg:grid-cols-2">
                <div className="rounded border border-gray-200 p-3">
                  <div className="mb-3 text-sm font-semibold text-gray-900">Identificadores</div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="block">
                      <span className="text-xs font-medium text-gray-600">N° serie</span>
                      <input
                        className="mt-1 h-10 w-full rounded border border-gray-300 px-3 text-sm"
                        value={deviceForm.numero_serie || ""}
                        onChange={(e) => onChangeDevice("numero_serie", e.target.value)}
                        disabled={modal.saving}
                      />
                    </label>
                    <label className="block">
                      <span className="text-xs font-medium text-gray-600">N° interno (MG)</span>
                      <input
                        className="mt-1 h-10 w-full rounded border border-gray-300 px-3 text-sm"
                        value={deviceForm.numero_interno || ""}
                        onChange={(e) => onChangeDevice("numero_interno", e.target.value)}
                        disabled={modal.saving}
                      />
                    </label>
                  </div>
                </div>

                <div className="rounded border border-gray-200 p-3">
                  <div className="mb-3 text-sm font-semibold text-gray-900">Artículo Bejerman</div>
                  <div className="grid gap-3 sm:grid-cols-[160px_1fr]">
                    <label className="block">
                      <span className="text-xs font-medium text-gray-600">Código</span>
                      <input
                        className="mt-1 h-10 w-full rounded border border-gray-300 px-3 font-mono text-sm"
                        value={articleForm.article_code || ""}
                        onChange={(e) => onChangeArticle("article_code", e.target.value)}
                        disabled={modal.saving}
                      />
                    </label>
                    <label className="block">
                      <span className="text-xs font-medium text-gray-600">Descripción</span>
                      <input
                        className="mt-1 h-10 w-full rounded border border-gray-300 px-3 text-sm"
                        value={articleForm.article_description || ""}
                        onChange={(e) => onChangeArticle("article_description", e.target.value)}
                        disabled={modal.saving}
                      />
                    </label>
                  </div>
                </div>
              </div>

              <div className="rounded border border-gray-200 p-3">
                <div className="grid gap-2 md:grid-cols-[1fr_auto]">
                  <input
                    className="h-9 rounded border border-gray-300 px-2 text-sm"
                    value={modal.searchQuery || ""}
                    onChange={(e) => onChangeSearch(e.target.value)}
                    placeholder="Buscar artículo por código o descripción"
                    disabled={modal.saving}
                  />
                  <button
                    type="button"
                    className="inline-flex h-9 items-center justify-center gap-2 rounded border border-gray-300 px-3 text-sm hover:bg-gray-50 disabled:opacity-60"
                    onClick={onSearch}
                    disabled={modal.saving || modal.searchLoading}
                  >
                    <Search className="h-4 w-4" />
                    {modal.searchLoading ? "Buscando..." : "Buscar"}
                  </button>
                </div>
                {modal.searchError && (
                  <div className="mt-2 rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{modal.searchError}</div>
                )}
                {modal.searchPerformed && !modal.searchLoading && !modal.searchError && searchItems.length === 0 && (
                  <div className="mt-2 text-xs text-gray-500">No se encontraron artículos para esa búsqueda.</div>
                )}
                {searchItems.length > 0 && (
                  <div className="mt-3 grid gap-2 xl:grid-cols-2">
                    {searchItems.map((candidate, index) => (
                      <ArticleCandidateCard
                        key={`modal-search-${candidate?.article_code || "candidate"}-${index}`}
                        candidate={candidate}
                        selected={selectedCode && selectedCode === candidate?.article_code}
                        onSelect={onSelectCandidate}
                      />
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-gray-200 p-4">
          <button
            type="button"
            className="h-9 rounded border border-gray-300 px-3 text-sm hover:bg-gray-50 disabled:opacity-60"
            onClick={onClose}
            disabled={modal.saving}
          >
            Cancelar
          </button>
          <button
            type="button"
            className="inline-flex h-9 items-center justify-center gap-2 rounded bg-gray-900 px-3 text-sm text-white hover:bg-gray-800 disabled:opacity-60"
            onClick={onSave}
            disabled={modal.loading || modal.saving}
          >
            <Save className="h-4 w-4" />
            {modal.saving ? "Guardando..." : "Guardar"}
          </button>
        </div>
      </div>
    </div>
  );
}

function JobDiagnostic({ row }) {
  const payload = row?.response_payload || {};
  const diagnostic = payload.stock_restore_diagnostic || null;
  if (!diagnostic) return null;
  const sourceCount = Number(diagnostic?.source_record_count || 0);
  const targetCount = Number(diagnostic?.target_record_count || 0);
  return (
    <div className="mb-3 rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
      <div className="grid gap-2 md:grid-cols-3">
        <div>
          <div className="font-semibold uppercase tracking-wide text-amber-700">Partida</div>
          <div className="mt-0.5 font-mono">{diagnostic?.serial || row.numero_serie || "-"}</div>
        </div>
        <div>
          <div className="font-semibold uppercase tracking-wide text-amber-700">Depósitos</div>
          <div className="mt-0.5">{diagnostic ? `${diagnostic.source_deposit || "-"} → ${diagnostic.target_deposit || "-"}` : `${row.source_deposit || "-"} → ${row.target_deposit || "-"}`}</div>
        </div>
        <div>
          <div className="font-semibold uppercase tracking-wide text-amber-700">Stock consultado</div>
          <div className="mt-0.5">Origen: {sourceCount} · Destino: {targetCount}</div>
        </div>
      </div>
      {diagnostic?.article_resolution_error && (
        <div className="mt-2 text-amber-900">{diagnostic.article_resolution_error}</div>
      )}
    </div>
  );
}

function StatusBadge({ status }) {
  return (
    <span className={`inline-flex items-center rounded border px-2 py-0.5 text-xs ${STATUS_CLASS[status] || STATUS_CLASS.pending}`}>
      {STATUS_LABELS[status] || status || "-"}
    </span>
  );
}

// Color del consejo según la clase de falla: verde si se resuelve sola o reintentando, ámbar si
// antes hay que corregir algo, rojo si reintentar puede duplicar un comprobante.
const ADVICE_TONE = {
  transient: "border-emerald-200 bg-emerald-50 text-emerald-900",
  already_done: "border-emerald-200 bg-emerald-50 text-emerald-900",
  needs_data: "border-amber-200 bg-amber-50 text-amber-900",
  check_bejerman: "border-amber-200 bg-amber-50 text-amber-900",
  credentials: "border-amber-200 bg-amber-50 text-amber-900",
  review: "border-amber-200 bg-amber-50 text-amber-900",
  uncertain: "border-rose-200 bg-rose-50 text-rose-900",
};

/** «Qué hacer»: lo que conviene con un proceso que falló, según su último error. */
function RetryAdvice({ advice, className = "" }) {
  if (!advice?.title) return null;
  const tone = ADVICE_TONE[advice.kind] || "border-slate-200 bg-slate-50 text-slate-800";
  return (
    <div className={`rounded border px-2 py-1.5 text-xs leading-snug ${tone} ${className}`.trim()}>
      <span className="font-semibold">{advice.title}.</span> {advice.detail}
    </div>
  );
}

// Reintentar algo que va a volver a fallar no rompe nada, pero tampoco ayuda: el 15/10/2026 un
// RIS se reintentó diez veces contra el mismo rechazo. Se pregunta antes, con el motivo a la vista.
function confirmRetryAgainstAdvice(advice) {
  if (advice?.retry === "pointless") {
    return window.confirm(
      `${advice.title}: ${advice.detail}\n\nReintentar sin cambiar nada va a dar el mismo error. ¿Reintentar igual?`,
    );
  }
  if (advice?.retry === "dangerous") {
    return window.confirm(
      `${advice.title}: ${advice.detail}\n\nReintentar ahora puede duplicar el comprobante en Bejerman. ¿Reintentar igual?`,
    );
  }
  return true;
}

const LOCATION_ROLE_LABELS = { target: "destino", source: "origen" };

function formatStockQuantity(value) {
  if (value === null || value === undefined || value === "") return "-";
  const number = Number(value);
  return Number.isFinite(number) ? number.toLocaleString("es-AR") : String(value);
}

/** Dónde tiene Bejerman la partida: depósito, artículo y cantidad. */
function StockLocationsTable({ locations }) {
  const items = Array.isArray(locations) ? locations : [];
  if (!items.length) return null;
  return (
    <div className="mt-2 overflow-x-auto">
      <table className="w-auto min-w-[20rem] text-left text-xs">
        <thead className="text-[10px] uppercase tracking-wide text-gray-500">
          <tr>
            <th className="py-1 pr-6 font-semibold">Depósito</th>
            <th className="py-1 pr-6 font-semibold">Artículo</th>
            <th className="py-1 pr-3 font-semibold">Cantidad</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item, index) => {
            const deposit = item.deposit || item.deposito || "-";
            const articleCode = item.articleCode || item.article_code || "";
            const articleDescription = item.articleDescription || item.article_description || "";
            return (
              <tr key={`${deposit}-${articleCode}-${index}`} className="border-t border-gray-200/70">
                <td className="py-1 pr-6 font-mono">
                  {deposit}
                  {LOCATION_ROLE_LABELS[item.role] && (
                    <span className="ml-1 rounded bg-white/80 px-1 font-sans text-[10px] text-gray-600">
                      {LOCATION_ROLE_LABELS[item.role]}
                    </span>
                  )}
                </td>
                <td className="py-1 pr-6">
                  <span className="font-mono">{articleCode || "-"}</span>
                  {articleDescription && <span className="ml-1 text-gray-600">{articleDescription}</span>}
                  {item.matchesArticle === false && (
                    <span className="ml-1 text-[10px] font-semibold text-amber-800">otro artículo</span>
                  )}
                </td>
                <td className="py-1 pr-3">{formatStockQuantity(item.quantity)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const DIAGNOSIS_TONE = {
  already_in_target: "border-emerald-200 bg-emerald-50",
  in_source: "border-blue-200 bg-blue-50",
  elsewhere: "border-amber-200 bg-amber-50",
  several: "border-amber-200 bg-amber-50",
  other_article: "border-amber-200 bg-amber-50",
  no_serial: "border-amber-200 bg-amber-50",
  not_in_stock: "border-rose-200 bg-rose-50",
};

/** «Ver en Bejerman»: dónde está el equipo y qué se puede hacer desde acá mismo. */
function JobStockDiagnosisPanel({ row, diagnosis, canManage, busy, onRetry, onMoveFrom, onFixArticle, onDiscard, onEdit }) {
  if (!diagnosis?.verdict) return null;
  const open = row?.status === "failed" || row?.status === "blocked";
  const options = canManage && open && Array.isArray(diagnosis.options) ? diagnosis.options : [];
  const tone = DIAGNOSIS_TONE[diagnosis.verdict] || "border-gray-200 bg-white";
  const checkedAt = diagnosis.checkedAt ? formatProcessDateTime(diagnosis.checkedAt) : "";
  const handlers = {
    retry: () => onRetry(row, { skipConfirm: true }),
    move_from: (option) => onMoveFrom(row, option.deposit),
    fix_article: (option) => onFixArticle(row, option),
    discard: (option) => onDiscard(row, option.reason || ""),
    edit: () => onEdit(row),
  };
  return (
    <div className={`mb-3 rounded border p-3 text-sm text-gray-900 ${tone}`}>
      <div className="flex flex-col gap-1 md:flex-row md:items-start md:justify-between">
        <div className="font-semibold">En Bejerman: {diagnosis.title}</div>
        {checkedAt && <div className="text-xs text-gray-500">Consultado el {checkedAt}</div>}
      </div>
      <div className="mt-1 text-xs leading-relaxed text-gray-800">{diagnosis.detail}</div>
      <StockLocationsTable locations={diagnosis.locations} />
      {options.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {options.map((option) => {
            const handler = handlers[option.action];
            if (!handler) return null;
            const primary = option.action === "retry" || option.action === "move_from" || option.action === "fix_article";
            return (
              <button
                key={`${option.action}-${option.deposit || ""}`}
                type="button"
                className={`inline-flex h-8 items-center justify-center gap-1 rounded border px-3 text-xs font-medium disabled:opacity-50 ${
                  primary
                    ? "border-gray-900 bg-gray-900 text-white hover:bg-gray-800"
                    : "border-gray-300 bg-white text-gray-800 hover:bg-gray-50"
                }`}
                onClick={() => handler(option)}
                disabled={busy}
                title={option.detail}
              >
                {option.label}
              </button>
            );
          })}
        </div>
      )}
      {!open && (
        <div className="mt-2 text-xs text-gray-600">
          La operación ya no está fallida ni bloqueada: esta consulta quedó como registro.
        </div>
      )}
    </div>
  );
}

/** Dónde tiene Bejerman la partida de un remito que rechazó por su stock. */
function PartidaStockPanel({ state }) {
  if (!state) return null;
  if (state.loading) {
    return <div className="mb-3 text-xs text-gray-500">Consultando Bejerman...</div>;
  }
  if (state.error) {
    return (
      <div className="mb-3 rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{state.error}</div>
    );
  }
  const locations = Array.isArray(state.data?.locations) ? state.data.locations : [];
  return (
    <div className="mb-3 rounded border border-gray-200 bg-white p-3 text-sm">
      <div className="flex flex-col gap-1 md:flex-row md:items-start md:justify-between">
        <div className="font-semibold text-gray-900">Partida {state.data?.serial || "-"} en Bejerman</div>
        {state.data?.checkedAt && (
          <div className="text-xs text-gray-500">Consultado el {formatProcessDateTime(state.data.checkedAt)}</div>
        )}
      </div>
      {locations.length ? (
        <StockLocationsTable locations={locations} />
      ) : (
        <div className="mt-1 text-xs text-gray-700">Bejerman no tiene stock de esta partida en ningún depósito.</div>
      )}
    </div>
  );
}

function operationLabel(row) {
  return TYPE_LABELS[row?.sync_type] || row?.sync_type || "-";
}

function companyLabel(row) {
  return row?.company_label || row?.company_key || "-";
}

function depositLabel(row) {
  const source = row?.source_deposit || "-";
  const target = row?.target_deposit || "-";
  return `${source} -> ${target}`;
}

function equipmentLabel(row) {
  return [row?.marca, row?.modelo, row?.variante].filter(Boolean).join(" ") || "-";
}

function ArticleSummary({ row, className = "" }) {
  const mapping = articleMappingOf(row);
  const mappingCode = trimValue(mapping?.article_code);
  const jobCode = trimValue(row?.article_code);
  const articleCode = effectiveArticleCode(row);
  const articleDescription = effectiveArticleDescription(row);

  return (
    <div className={`min-w-0 leading-tight ${className}`.trim()}>
      <div className="font-mono text-sm text-gray-900">{articleCode || "-"}</div>
      {articleDescription && (
        <div className="truncate text-xs text-gray-500" title={articleDescription}>
          {articleDescription}
        </div>
      )}
      {mappingCode && jobCode && mappingCode !== jobCode && (
        <div className="text-[11px] text-amber-700">
          Job: <span className="font-mono">{jobCode}</span>
        </div>
      )}
    </div>
  );
}

function JobActions({
  row,
  canManage,
  onEdit,
  onRetry,
  onCancel,
  onDiagnose,
  retryingJobId,
  diagnosingJobId,
  className = "",
}) {
  const canEdit = canManage && row?.device_id;
  // "En cola" también se puede forzar: si el worker de sincronización no está corriendo, el job
  // queda ahí sin intentos y sin errores, y no hay otra forma de empujarlo.
  const isPending = row?.status === "pending";
  const failedStatus = row?.status === "failed" || row?.status === "blocked";
  const openStatus = isPending || failedStatus;
  // Un job cuyo tipo NEXORA no sabe ejecutar no se destraba reintentando: el
  // backend lo marca y acá se esconde el botón que no puede funcionar.
  const supported = row?.supported_sync_type !== false;
  const unsupportedReason = trimValue(row?.unsupported_reason);
  const canRetry = canManage && openStatus && supported;
  const canCancel = canManage && openStatus && Boolean(onCancel);
  // «Ver en Bejerman» sólo sirve con serie: sin ella no hay partida que buscar.
  const canDiagnose = canManage && failedStatus && supported && Boolean(onDiagnose) && Boolean(trimValue(row?.numero_serie));
  const retrying = retryingJobId === row?.id;
  const diagnosing = diagnosingJobId === row?.id;

  if (!canEdit && !canRetry && !canCancel && !canDiagnose && !unsupportedReason) return null;

  return (
    <div className={`flex flex-wrap items-center gap-2 ${className}`.trim()}>
      {canDiagnose && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50 disabled:opacity-50"
          onClick={() => onDiagnose(row)}
          disabled={diagnosing || retrying}
          title="Consultar en Bejerman dónde está el equipo, sin mover nada"
        >
          <MapPin className={`h-3.5 w-3.5 ${diagnosing ? "animate-pulse" : ""}`} />
          {diagnosing ? "Consultando..." : "Ver en Bejerman"}
        </button>
      )}
      {canEdit && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50"
          onClick={() => onEdit(row)}
          title="Editar equipo y artículo Bejerman"
        >
          <Pencil className="h-3.5 w-3.5" />
          Editar
        </button>
      )}
      {canRetry && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50 disabled:opacity-50"
          onClick={() => onRetry(row)}
          disabled={retrying || diagnosing}
          title={isPending ? "Ejecutar ahora sin esperar al worker" : "Reintentar la operación"}
        >
          <RotateCcw className={`h-3.5 w-3.5 ${retrying ? "animate-spin" : ""}`} />
          {retrying ? "Procesando..." : isPending ? "Procesar ahora" : "Reintentar"}
        </button>
      )}
      {canCancel && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs text-gray-700 hover:bg-gray-50 disabled:opacity-50"
          onClick={() => onCancel(row)}
          disabled={retrying || diagnosing}
          title="Cerrar la operación sin ejecutarla, dejando escrito el motivo"
        >
          <XCircle className="h-3.5 w-3.5" />
          Descartar
        </button>
      )}
      {unsupportedReason && (
        <div className="w-full text-[11px] leading-snug text-amber-800">{unsupportedReason}</div>
      )}
    </div>
  );
}

function remitoMessage(row) {
  if (row?.last_error) return row.last_error;
  if (row?.status === "failed_review") {
    return "La emisión quedó sin confirmación. Verifique si el remito existe en Bejerman antes de volver a emitir.";
  }
  if (row?.status === "generated") {
    return row?.document_mode === "register"
      ? "Remito registrado correctamente."
      : "Remito emitido correctamente.";
  }
  if (row?.status === "running") return "Proceso en ejecución.";
  if (row?.status === "pending") return "Proceso pendiente.";
  return "Sin errores.";
}

function remitoSourceLabel(row) {
  return row?.source_label || REMITO_SOURCE_LABELS[row?.source] || row?.source || "-";
}

function RemitoPdfAction({ row }) {
  const printUrl = row?.print_url || row?.printUrl;
  const pdfUrl = row?.pdf_url || row?.pdfUrl;
  const unavailableReason = remitoPdfUnavailableReason(row);
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  if (!printUrl && !pdfUrl && !unavailableReason) return null;

  const documentLabel = remitoDocumentLabel(row);
  const printableLabel = remitoPrintableLabel(row);
  const fallbackUrl = printUrl || pdfUrl;

  const openPdf = async () => {
    if (loading || (!printUrl && !pdfUrl)) return;
    const reservedWindow = reservePdfWindow({
      title: "Remito - NEXORA",
      heading: `Abriendo ${printableLabel}`,
      message: "Buscando el PDF en Bejerman",
      detail: "Esta pestaña abre la impresión cuando el archivo esté listo.",
      fallbackMessage:
        "NEXORA sigue preparando el PDF del remito. Si esta pestaña no cambia, puede cerrarla y reintentar desde Procesos.",
      steps: PDF_REPRINT_STEPS,
    });
    setLoading(true);
    setStatus("Preparando PDF...");
    setError("");
    try {
      if (pdfUrl) {
        const blob = await waitForPdfBlob(pdfUrl, {
          label: printableLabel,
          reservedWindow,
          onProgress: (progress) => setStatus(progress?.status || "Preparando PDF..."),
        });
        const opened = reservedWindow.openPrintable(blob, {
          title: "Remito - NEXORA",
          documentLabel: printableLabel,
        }).opened;
        if (!opened) {
          reservedWindow.close();
          setError("El PDF está listo, pero el navegador bloqueó la ventana automática. Use Abrir PDF.");
          return;
        }
        setStatus("");
        return;
      }
      const opened = reservedWindow.openUrl(printUrl);
      if (!opened) {
        reservedWindow.close();
        setError("El navegador bloqueó la ventana automática. Use Abrir PDF.");
        return;
      }
      setStatus("");
    } catch (err) {
      reservedWindow.close();
      setError(err?.message || "No se pudo abrir el PDF del remito.");
    } finally {
      setLoading(false);
    }
  };

  if (unavailableReason && !printUrl && !pdfUrl) {
    return (
      <span className="inline-flex h-7 shrink-0 items-center justify-center rounded border border-gray-200 bg-gray-50 px-2 text-xs text-gray-500" title={unavailableReason}>
        Sin PDF
      </span>
    );
  }

  return (
    <div className="flex min-w-0 flex-col items-start gap-1">
      <button
        type="button"
        className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50 disabled:opacity-50"
        onClick={openPdf}
        disabled={loading}
      >
        {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileText className="h-3.5 w-3.5" />}
        {loading ? "Preparando" : "PDF"}
      </button>
      {status && <div className="max-w-[220px] text-[11px] leading-snug text-gray-500">{status}</div>}
      {error && (
        <div className="max-w-[240px] text-[11px] leading-snug text-red-700">
          {error}{" "}
          {fallbackUrl && (
            <a className="font-semibold underline" href={fallbackUrl} target="_blank" rel="noreferrer">
              Abrir PDF
            </a>
          )}
        </div>
      )}
    </div>
  );
}

/**
 * Acciones de un equipo que entró con su orden anterior todavía abierta.
 *
 * Es un pendiente administrativo, no una emisión fallada: el remito ya salió. Lo único que
 * falta es decidir qué pasa con la orden vieja, y para eso primero hay que saber si el equipo
 * había salido. Eso lo contesta Bejerman.
 */
/** "AAAA-MM-DD" local de una fecha del servidor, para un <input type="date">. */
function fechaParaInput(value) {
  if (!value) return "";
  const parsed = parseDateLocal(value);
  return parsed && !Number.isNaN(parsed.getTime()) ? localDateInputValue(parsed) : "";
}

function IngresoConflictActions({ row, onRefresh, className = "" }) {
  const allowed = row?.actions?.resolve_conflict?.allowed !== false;
  const canForce = row?.actions?.force_close?.allowed === true;
  const blockedReason = row?.actions?.resolve_conflict?.blockedReason || "";
  // Sin comprobante, la fecha de salida la pone jefatura: lo único seguro es que el equipo
  // salió después del ingreso viejo y antes de volver a entrar. Se sugiere el reingreso.
  const minSalida = fechaParaInput(row?.conflicting_fecha_ingreso);
  const maxSalida = fechaParaInput(row?.ingreso_fecha_ingreso) || localDateInputValue();
  const [evidence, setEvidence] = useState(null);
  const [loading, setLoading] = useState(false);
  const [resolving, setResolving] = useState(false);
  const [error, setError] = useState("");
  const [manual, setManual] = useState("");
  const [fechaSalida, setFechaSalida] = useState(maxSalida);
  const [notaCierre, setNotaCierre] = useState("");

  const payload = {
    conflict_id: row?.conflict_id || row?.id,
    conflicting_ingreso_id: row?.conflicting_ingreso_id,
    numero_serie: row?.numero_serie || "",
    company_key: row?.company_key || "",
  };

  const buscar = async () => {
    setLoading(true);
    setError("");
    try {
      setEvidence(await postIngresoConflictoEvidencia(payload));
    } catch (err) {
      setEvidence(null);
      setError(err?.data?.detail || err?.message || "No se pudo consultar Bejerman.");
    } finally {
      setLoading(false);
    }
  };

  const cerrar = async (extra = {}) => {
    setResolving(true);
    setError("");
    try {
      await postIngresoConflictoResolver({ ...payload, ...extra });
      onRefresh?.();
    } catch (err) {
      setError(err?.data?.detail || err?.message || "No se pudo cerrar la orden anterior.");
    } finally {
      setResolving(false);
    }
  };

  const forzar = () => {
    if (!fechaSalida) {
      setError("Indique en qué fecha salió el equipo.");
      return;
    }
    const numero = manual.trim();
    const confirmado = window.confirm(
      `Se cerrará la OS ${row?.conflicting_os || ""} como entregada el ${formatDateOnly(fechaSalida)}`
        + `${numero ? ` con el remito ${numero}` : ""}, sin un comprobante de salida verificado en Bejerman. `
        + "¿Desea continuar?",
    );
    if (!confirmado) return;
    const nota = notaCierre.trim();
    cerrar({
      fecha_salida: fechaSalida,
      ...(numero ? { remito_salida: numero } : {}),
      ...(nota ? { motivo: nota } : {}),
    });
  };

  const documents = Array.isArray(evidence?.documents) ? evidence.documents : [];
  const found = evidence?.status === "found" && documents.length > 0;
  const sinPrueba = Boolean(evidence) && !found;

  return (
    <div className={`flex flex-col gap-2 ${className}`.trim()}>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
          onClick={buscar}
          disabled={!allowed || loading || resolving}
          title={blockedReason || "Buscar en Bejerman un RSS o RTA posterior a la orden anterior"}
        >
          <Search className="h-3.5 w-3.5" />
          {loading ? "Consultando..." : "Buscar la salida en Bejerman"}
        </button>
        {found && (
          <button
            type="button"
            className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-emerald-600 bg-white px-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-50"
            onClick={() => cerrar()}
            disabled={!allowed || resolving}
            title="Cerrar la orden anterior usando ese comprobante como respaldo"
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            {resolving ? "Cerrando..." : `Cerrar OS ${row?.conflicting_os || ""}`}
          </button>
        )}
        <Link
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50"
          to={`/ingresos/${row?.conflicting_ingreso_id}?tab=principal`}
          title="Abrir la hoja de servicio de la orden anterior"
        >
          <FileText className="h-3.5 w-3.5" />
          Ver OS {row?.conflicting_os || ""}
        </Link>
      </div>
      {found && (
        <div className="text-xs text-emerald-800">
          {documents.slice(0, 2).map((document, index) => (
            <div key={`${document.remitoNumber || index}`}>
              {document.remitoNumber} · {document.issueDate}
            </div>
          ))}
        </div>
      )}
      {sinPrueba && (
        <div className="flex max-w-[280px] flex-col gap-1">
          <div className="text-xs text-gray-600">
            {evidence.reason || "Bejerman no muestra ningún remito de salida posterior."}
          </div>
          {/* Que la búsqueda por serie no lo encuentre no significa que el equipo no haya
              salido: alcanza con que la serie esté escrita distinto acá y en Bejerman. Si
              la persona tiene el remito, se carga el número y el servidor lo verifica. */}
          <div className="flex flex-wrap items-center gap-1">
            <input
              className="h-7 w-[150px] rounded border border-gray-300 px-2 text-xs"
              placeholder="00004-00004893"
              value={manual}
              onChange={(event) => setManual(event.target.value)}
              disabled={!allowed || resolving}
            />
            <button
              type="button"
              className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-emerald-600 bg-white px-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-50"
              onClick={() => cerrar({ remito_salida: manual.trim() })}
              disabled={!allowed || resolving || !manual.trim()}
              title="Verificar ese número en Bejerman y cerrar la orden anterior con él"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              {resolving ? "Cerrando..." : "Cerrar con este remito"}
            </button>
          </div>
          <div className="text-[11px] leading-snug text-gray-500">
            Si el equipo salió y la búsqueda no lo encuentra, cargue el número del RSS o RTA: se
            verifica contra Bejerman antes de cerrar.
          </div>
          {canForce && (
            <div className="mt-1 flex flex-col gap-1 rounded border border-amber-200 bg-amber-50 p-2">
              <label className="flex flex-col gap-0.5 text-[11px] text-gray-700">
                Fecha en que salió el equipo
                <input
                  type="date"
                  className="h-7 w-[150px] rounded border border-gray-300 bg-white px-2 text-xs"
                  value={fechaSalida}
                  min={minSalida || undefined}
                  max={maxSalida || undefined}
                  onChange={(event) => setFechaSalida(event.target.value)}
                  disabled={resolving}
                />
              </label>
              <input
                className="h-7 w-full rounded border border-gray-300 bg-white px-2 text-xs"
                placeholder="Motivo (opcional)"
                value={notaCierre}
                onChange={(event) => setNotaCierre(event.target.value)}
                disabled={resolving}
              />
              {row?.ingreso_fecha_ingreso && (
                <div className="text-[11px] leading-snug text-gray-500">
                  Si no se sabe cuándo salió, deje la fecha del reingreso.
                </div>
              )}
              <button
                type="button"
                className="inline-flex h-7 w-fit shrink-0 items-center justify-center gap-1 rounded border border-amber-500 bg-white px-2 text-xs font-semibold text-amber-700 hover:bg-amber-50 disabled:cursor-not-allowed disabled:opacity-50"
                onClick={forzar}
                disabled={resolving || !fechaSalida}
                title="Cerrar la orden anterior sin comprobante de salida (queda asentado en el historial)"
              >
                Cerrar sin comprobante
              </button>
            </div>
          )}
        </div>
      )}
      {error && <div className="max-w-[280px] text-xs leading-snug text-rose-700">{error}</div>}
    </div>
  );
}

function RemitoActions({
  row,
  canManage,
  canEditOrders,
  canGenerateRemito,
  onRetry,
  onResolve,
  onRefresh,
  onPartidaStock,
  actionState,
  partidaStockState,
  className = "",
}) {
  if (row?.source === "ingreso_conflicto") {
    return <IngresoConflictActions row={row} onRefresh={onRefresh} className={className} />;
  }
  // Lo que sugiere el consejo cuando reintentar no alcanza: ver la partida en Bejerman o ir a la OS
  // a corregir la serie.
  const adviceAction = row?.retry_advice?.action || "";
  const showPartidaStock = canManage && adviceAction === "partida_stock" && Boolean(onPartidaStock) && Boolean(trimValue(row?.numero_serie));
  const showOpenOs = adviceAction === "open_os" && Boolean(row?.ingreso_id);
  const needsReview = row?.status === "failed_review";
  const reviewState = row?.reviewState || (needsReview ? "requires_verification" : "");
  const actions = row?.actions || {};
  const canRetry = !needsReview && canManage && row?.retryable;
  const printUrl = row?.print_url || row?.printUrl;
  const pdfUrl = row?.pdf_url || row?.pdfUrl;
  const hasPdfState = Boolean(printUrl || pdfUrl || remitoPdfUnavailableReason(row));
  const firstOrderId = row?.orders?.[0]?.id;
  const processId = row?.process_id || `${row?.source || "orden_entrega"}:${row?.id || ""}`;
  const returnTo = `/bejerman?processId=${encodeURIComponent(processId)}`;
  const editHref = firstOrderId
    ? `/ordenes-entrega?orderId=${encodeURIComponent(firstOrderId)}&edit=1&reviewGroupId=${encodeURIComponent(row?.group_id || row?.id || "")}&returnTo=${encodeURIComponent(returnTo)}`
    : "";
  // El backend declara qué acciones existen para este proceso. Cuando las manda, se le
  // cree y punto: adivinar por nuestra cuenta era lo que dibujaba «Verificar» y «Emitir
  // corregido» sobre los remitos de ingreso, que no tienen ni una ni otra — tres botones
  // que llamaban al mismo endpoint y fallaban siempre. Los defaults quedan sólo para un
  // origen que todavía no declare nada.
  const hasDeclaredActions = Boolean(row?.actions);
  const declared = (name, fallback) => (hasDeclaredActions ? Boolean(actions?.[name]?.allowed) : fallback);
  const declaredVisible = (name, fallback) => (hasDeclaredActions ? Boolean(actions?.[name]?.visible) : fallback);
  const verifyAllowed = declared("verify", canManage && needsReview);
  const editAllowed = declared("edit", canEditOrders && ["ready_for_correction", "ready_to_reissue"].includes(reviewState));
  const reissueAllowed = declared("reissue", canManage && canGenerateRemito && reviewState === "ready_to_reissue");
  const resolveAllowed = declared("resolve", canManage && needsReview);
  const showVerify = declaredVisible("verify", needsReview);
  const showEdit = declaredVisible("edit", needsReview);
  const showResolve = declaredVisible("resolve", needsReview);
  const showReissue = declaredVisible("reissue", needsReview);
  const actionLoading = Boolean(actionState?.loading);
  const actionError = trimValue(actionState?.error);
  const verifyBlockedReason = !verifyAllowed ? trimValue(actions?.verify?.blockedReason) : "";
  const hasReviewActions = showVerify || showEdit || showResolve || showReissue;
  if (!canRetry && !hasReviewActions && !hasPdfState && !showPartidaStock && !showOpenOs) return null;
  return (
    <div className={`flex flex-wrap items-center gap-2 ${className}`.trim()}>
      {hasPdfState && <RemitoPdfAction row={row} />}
      {showPartidaStock && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50 disabled:opacity-50"
          onClick={() => onPartidaStock(row)}
          disabled={Boolean(partidaStockState?.loading)}
          title="Consultar en Bejerman dónde está la partida, sin emitir nada"
        >
          <MapPin className={`h-3.5 w-3.5 ${partidaStockState?.loading ? "animate-pulse" : ""}`} />
          {partidaStockState?.loading ? "Consultando..." : "Ver en Bejerman"}
        </button>
      )}
      {showOpenOs && (
        <Link
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50"
          to={`/ingresos/${row.ingreso_id}`}
          title="Abrir la hoja de servicio para corregir los datos del equipo"
        >
          <Pencil className="h-3.5 w-3.5" />
          Abrir la OS
        </Link>
      )}
      {canRetry && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50"
          onClick={() => onRetry(row, "retry")}
          disabled={actionLoading}
          title="Reintentar el proceso"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          {actionLoading && actionState?.action === "retry" ? "Reintentando..." : "Reintentar"}
        </button>
      )}
      {showVerify && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
          onClick={() => onRetry(row, "verify")}
          disabled={!verifyAllowed || actionLoading}
          title={actions?.verify?.blockedReason || "Buscar el comprobante en Bejerman sin emitir"}
        >
          <Search className="h-3.5 w-3.5" />
          {actionLoading && actionState?.action === "verify" ? "Verificando..." : "Verificar en Bejerman"}
        </button>
      )}
      {showEdit && editHref && (editAllowed ? (
        <Link
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50"
          to={editHref}
          title="Abrir la orden, corregirla y regresar a este proceso"
        >
          <Pencil className="h-3.5 w-3.5" />
          Abrir y corregir
        </Link>
      ) : (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs disabled:cursor-not-allowed disabled:opacity-50"
          disabled
          title={actions?.edit?.blockedReason || "Primero debe verificarse que el comprobante no se importó"}
        >
          <Pencil className="h-3.5 w-3.5" />
          Abrir y corregir
        </button>
      ))}
      {showResolve && onResolve && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-gray-300 bg-white px-2 text-xs hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
          onClick={() => onResolve(row)}
          disabled={!resolveAllowed || actionLoading}
          title={actions?.resolve?.blockedReason || "Indicar a mano si el remito existe en Bejerman o si no se emitió"}
        >
          <CheckCircle2 className="h-3.5 w-3.5" />
          Resolver revisión
        </button>
      )}
      {showReissue && (
        <button
          type="button"
          className="inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded border border-orange-300 bg-orange-50 px-2 text-xs text-orange-900 hover:bg-orange-100 disabled:cursor-not-allowed disabled:opacity-50"
          onClick={() => onRetry(row, "reissue_corrected")}
          disabled={!reissueAllowed || actionLoading}
          title={actions?.reissue?.blockedReason || "Requiere confirmación y una nueva verificación antes de emitir"}
        >
          <RotateCcw className="h-3.5 w-3.5" />
          {actionLoading && actionState?.action === "reissue_corrected" ? "Emitiendo..." : "Emitir remito corregido"}
        </button>
      )}
      {actionError && (
        <div className="w-full text-xs leading-relaxed text-red-700" role="alert">{actionError}</div>
      )}
      {!actionError && verifyBlockedReason && (
        <div className="w-full text-xs leading-relaxed text-amber-800">{verifyBlockedReason}</div>
      )}
    </div>
  );
}

function candidateLabel(candidate) {
  const tipo = [trimValue(candidate?.comprobanteTipo), trimValue(candidate?.comprobanteLetra)].filter(Boolean).join(" ");
  const numero = [trimValue(candidate?.comprobantePtoVenta), trimValue(candidate?.comprobanteNumero)].filter(Boolean).join("-");
  return [tipo, numero].filter(Boolean).join(" ") || trimValue(candidate?.remitoNumber) || "-";
}

// El desempate que antes había que hacer por SQL: el operador mira Bejerman y dice
// si el remito existe (y cuál) o si no se emitió. Sin esto, un proceso "en revisión"
// que la verificación no puede cerrar se queda trabado para siempre.
function RemitoReviewResolveModal({ target, onClose, onSubmit }) {
  const [decision, setDecision] = useState("adopt");
  const [numero, setNumero] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const row = target?.row;
  const candidates = useMemo(
    () => (Array.isArray(row?.actions?.resolve?.candidates) ? row.actions.resolve.candidates : []),
    [row],
  );

  useEffect(() => {
    setError("");
    // Con «Verificar en Bejerman» hecho, la resolución llega casi escrita: lo que se encontró
    // —o que no se encontró nada— queda propuesto y el operador sólo confirma.
    const verification = row?.verification || null;
    if (verification && !candidates.length) {
      setDecision("not_emitted");
      setNumero("");
      setReason(
        `Verificado en Bejerman desde NEXORA el ${formatProcessDateTime(verification.at)}: no hay ningún remito `
          + `de ingreso de la serie ${verification.serial || "del equipo"}`
          + `${verification.since ? ` desde el ${isoDateLabel(verification.since)}` : ""}.`,
      );
      return;
    }
    setDecision("adopt");
    // Sin verificación, muchos ingresos ya tienen el número anotado en la OS: se ofrece como
    // sugerencia en vez de un campo vacío.
    setNumero(trimValue(candidates[0]?.comprobanteNumero) || trimValue(row?.actions?.resolve?.suggestedNumber));
    setReason(
      verification && candidates.length === 1
        ? `Verificado en Bejerman desde NEXORA el ${formatProcessDateTime(verification.at)}: está el `
          + `${candidateLabel(candidates[0])} del ${trimValue(candidates[0]?.fechaEmision) || "-"}.`
        : "",
    );
  }, [row?.id, row?.verification, row?.actions?.resolve?.suggestedNumber, candidates]);

  if (!target?.row) return null;

  const submit = async () => {
    const cleanReason = reason.trim();
    if (!cleanReason) {
      setError("Escriba qué verificó en Bejerman: queda asentado en el proceso.");
      return;
    }
    if (decision === "adopt" && !trimValue(numero)) {
      setError("Indique el número de comprobante que Bejerman tiene emitido.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const payload = { action: "resolve", decision, confirm: true, reason: cleanReason };
      if (decision === "adopt") {
        const chosen = candidates.find((item) => trimValue(item?.comprobanteNumero) === trimValue(numero));
        payload.comprobanteNumero = trimValue(numero);
        if (chosen?.comprobantePtoVenta) payload.comprobantePtoVenta = trimValue(chosen.comprobantePtoVenta);
        // En un ingreso, el comprobante encontrado viaja completo («RIS R 00004-…»): con el
        // número solo habría que adivinar el tipo y el punto de venta.
        if (row?.source === "ingreso" && chosen?.remitoNumber) payload.remitoNumber = trimValue(chosen.remitoNumber);
        if (candidates.length && !chosen) payload.allowUnlistedNumber = true;
      }
      await onSubmit(row, payload);
      onClose();
    } catch (e) {
      setError(e?.data?.detail || e?.message || "No se pudo resolver la revisión.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true">
      <div className="w-full max-w-2xl max-h-[92vh] overflow-y-auto rounded bg-white shadow-xl">
        <div className="flex items-start justify-between gap-3 border-b border-gray-200 p-4">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold text-gray-900">Resolver revisión</h2>
            <div className="mt-1 truncate text-sm text-gray-600">{remitoDocumentLabel(row)}</div>
          </div>
          <button
            type="button"
            className="inline-flex h-8 w-8 items-center justify-center rounded border border-gray-300 hover:bg-gray-50 disabled:opacity-60"
            onClick={onClose}
            disabled={saving}
            aria-label="Cerrar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 p-4">
          <div className="rounded border border-amber-200 bg-amber-50 p-3 text-xs leading-relaxed text-amber-900">
            NEXORA no pudo confirmar por su cuenta si este remito llegó a emitirse en Bejerman. Mire el
            comprobante en Bejerman y elija una de las dos opciones: lo que responda acá se aplica tal cual.
          </div>

          {error && <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}

          <label className="flex items-start gap-2 rounded border border-gray-200 p-3 text-sm">
            <input
              type="radio"
              className="mt-1"
              checked={decision === "adopt"}
              onChange={() => setDecision("adopt")}
            />
            <span>
              <span className="font-medium text-gray-900">El remito existe en Bejerman</span>
              <span className="mt-0.5 block text-xs text-gray-600">
                Se adopta ese comprobante y el proceso queda cerrado, sin volver a emitir.
              </span>
            </span>
          </label>

          {decision === "adopt" && (
            <div className="space-y-2 pl-6">
              {candidates.length > 0 ? (
                <>
                  <div className="text-xs font-semibold uppercase text-gray-500">Comprobantes que devolvió Bejerman</div>
                  {candidates.map((candidate) => (
                    <label key={candidateLabel(candidate)} className="flex items-start gap-2 rounded border border-gray-200 p-2 text-sm">
                      <input
                        type="radio"
                        className="mt-1"
                        checked={trimValue(numero) === trimValue(candidate?.comprobanteNumero)}
                        onChange={() => setNumero(trimValue(candidate?.comprobanteNumero))}
                      />
                      <span>
                        <span className="font-mono font-medium text-gray-900">{candidateLabel(candidate)}</span>
                        <span className="mt-0.5 block text-xs text-gray-600">
                          {trimValue(candidate?.fechaEmision) || "sin fecha"}
                          {trimValue(candidate?.mensaje) ? ` · ${trimValue(candidate.mensaje)}` : ""}
                        </span>
                      </span>
                    </label>
                  ))}
                  <div className="pt-1 text-xs text-gray-600">
                    Los que no adopte siguen existiendo en Bejerman: hay que anularlos ahí a mano.
                  </div>
                </>
              ) : null}
              <div>
                <div className="text-xs font-medium text-gray-600">Número de comprobante</div>
                <input
                  className="mt-1 w-full rounded border border-gray-300 px-2 py-1 font-mono text-sm"
                  value={numero}
                  onChange={(e) => setNumero(e.target.value)}
                  placeholder="00004741"
                />
              </div>
            </div>
          )}

          <label className="flex items-start gap-2 rounded border border-gray-200 p-3 text-sm">
            <input
              type="radio"
              className="mt-1"
              checked={decision === "not_emitted"}
              onChange={() => setDecision("not_emitted")}
            />
            <span>
              <span className="font-medium text-gray-900">No se emitió: lo verifiqué en Bejerman</span>
              <span className="mt-0.5 block text-xs text-gray-600">
                Libera las órdenes para corregirlas y volver a emitir el remito.
              </span>
            </span>
          </label>

          <label className="flex items-start gap-2 rounded border border-gray-200 p-3 text-sm">
            <input
              type="radio"
              className="mt-1"
              checked={decision === "duplicate"}
              onChange={() => setDecision("duplicate")}
            />
            <span>
              <span className="font-medium text-gray-900">Es un duplicado: la orden ya quedó con su remito</span>
              <span className="mt-0.5 block text-xs text-gray-600">
                Cierra este proceso sin tocar la orden ni el stock. Si Bejerman quedó con un comprobante
                de más, hay que anularlo ahí.
              </span>
            </span>
          </label>

          <div>
            <div className="text-xs font-medium text-gray-600">Qué verificó en Bejerman</div>
            <textarea
              className="mt-1 w-full rounded border border-gray-300 px-2 py-1 text-sm"
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Ej.: busqué por cliente y fecha en Bejerman; está el RSS 00004-00004741 y anulé el 00004740."
            />
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t border-gray-200 p-4">
          <button
            type="button"
            className="inline-flex h-8 items-center rounded border border-gray-300 bg-white px-3 text-sm hover:bg-gray-50 disabled:opacity-60"
            onClick={onClose}
            disabled={saving}
          >
            Cancelar
          </button>
          <button
            type="button"
            className="inline-flex h-8 items-center rounded border border-orange-300 bg-orange-50 px-3 text-sm text-orange-900 hover:bg-orange-100 disabled:opacity-60"
            onClick={submit}
            disabled={saving}
          >
            {saving ? "Aplicando..." : "Aplicar resolución"}
          </button>
        </div>
      </div>
    </div>
  );
}

function RemitoReference({ row }) {
  const orders = Array.isArray(row?.orders) ? row.orders : [];
  const shown = orders.filter((order) => order?.orderNumber || order?.id).slice(0, 3);
  // Todo proceso que nace de un ingreso (RIS, conflicto de ingreso) se muestra con su OS, así que
  // el link tiene que abrir la hoja de servicio. Antes sólo se contemplaba source === "ingreso" y
  // los conflictos caían en el fallback: mostraban "OS-29673" y llevaban al listado de órdenes de
  // entrega, que no tiene nada que ver con esa referencia.
  if (!shown.length && row?.ingreso_id) {
    return (
      <Link className="font-semibold text-blue-700 hover:underline" to={`/ingresos/${row.ingreso_id}`}>
        {row?.display_id || formatOS(row.ingreso_id, "OS-")}
      </Link>
    );
  }
  if (!shown.length) {
    const label = row?.display_id || row?.group_id || row?.id || "-";
    // Sin OS ni órdenes no hay adónde ir: el listado de entregas sólo aplica a esos procesos.
    if (row?.source !== "orden_entrega") {
      return <span className="font-semibold text-gray-900">{label}</span>;
    }
    return (
      <Link className="font-semibold text-blue-700 hover:underline" to="/ordenes-entrega">
        {label}
      </Link>
    );
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-x-1">
      {shown.map((order, index) => {
        // Una orden de liberación se numera con su propia OS ("OS-29660"), así que el link
        // tiene que abrir la hoja de servicio: mandarlo al listado de órdenes de entrega se
        // lee como un error. El resto (OE-xxxxx) sí va a la orden.
        const target = order.ingresoId
          ? `/ingresos/${order.ingresoId}`
          : order.id
            ? `/ordenes-entrega?orderId=${encodeURIComponent(order.id)}`
            : "/ordenes-entrega";
        return (
          <Fragment key={order.id || order.orderNumber}>
            {index > 0 && <span className="text-gray-400">,</span>}
            <Link className="font-semibold text-blue-700 hover:underline" to={target}>
              {order.orderNumber || order.id}
            </Link>
          </Fragment>
        );
      })}
    </span>
  );
}

function ExpandedRemitoDetail({ row, partidaStock = null }) {
  const orders = Array.isArray(row?.orders) ? row.orders : [];
  const needsReview = row?.status === "failed_review";
  const diagnostic = row?.diagnostic || {};
  const solutions = Array.isArray(diagnostic?.solutions) ? diagnostic.solutions : [];
  const verification = row?.verification || null;
  const verificationCandidates = Array.isArray(row?.actions?.resolve?.candidates) ? row.actions.resolve.candidates : [];
  return (
    <>
      <PartidaStockPanel state={partidaStock} />
      {needsReview && verification && (
        <div className="mb-3 rounded border border-gray-200 bg-white p-3 text-xs leading-relaxed text-gray-800">
          <span className="font-semibold">Verificado en Bejerman el {formatProcessDateTime(verification.at)}:</span>{" "}
          {verificationCandidates.length
            ? `${verificationCandidates.length === 1 ? "apareció" : "aparecieron"} ${verificationCandidates
              .map((candidate) => candidateLabel(candidate))
              .join(", ")}. Use «Resolver revisión» para adoptarlo.`
            : `no hay ningún remito de ingreso de la serie ${verification.serial || "del equipo"}`
              + `${verification.since ? ` desde el ${isoDateLabel(verification.since)}` : ""}. `
              + "Use «Resolver revisión» → «No se emitió» para poder volver a emitirlo."}
        </div>
      )}
      {(row?.last_error || needsReview) && (
        <div className="mb-3 rounded border border-orange-200 bg-orange-50 p-3 text-sm text-orange-950">
          <div className="font-semibold">Qué ocurrió</div>
          <div className="mt-1 whitespace-pre-wrap text-xs leading-relaxed">
            {diagnostic?.explanation || row?.last_error || "Bejerman no confirmó si el remito fue importado."}
          </div>
          {diagnostic?.technicalDetail && (
            <div className="mt-2 rounded border border-orange-200 bg-white/70 px-2 py-1.5 text-xs leading-relaxed">
              <span className="font-semibold">Detalle técnico:</span> {diagnostic.technicalDetail}
            </div>
          )}
          {needsReview && (
            <div className="mt-3">
              <div className="font-semibold">Cómo resolverlo</div>
              <ol className="mt-1 list-decimal space-y-1 pl-5 text-xs leading-relaxed">
                {(solutions.length ? solutions : [
                  "Verificar el comprobante en Bejerman sin emitir.",
                  "Abrir la orden, revisarla y guardar la corrección.",
                  "Confirmar manualmente la reemisión corregida.",
                ]).map((solution) => <li key={solution}>{solution}</li>)}
              </ol>
              {row?.blockedReason && <div className="mt-2 font-medium text-amber-900">Bloqueo actual: {row.blockedReason}</div>}
            </div>
          )}
        </div>
      )}
      {orders.length > 0 && (
        <div className="mb-3">
          <div className="mb-1 text-xs font-semibold uppercase text-gray-500">Órdenes</div>
          <div className="flex flex-wrap gap-2">
            {orders.map((order) => (
              <span key={order.id || order.orderNumber} className="rounded border border-gray-200 bg-white px-2 py-1 text-xs text-gray-700">
                {order.orderNumber || order.id || "-"}
                {order.sourceReference ? ` · ${order.sourceReference}` : ""}
              </span>
            ))}
          </div>
        </div>
      )}
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="min-w-0">
          <div className="mb-1 text-xs font-semibold uppercase text-gray-500">Solicitud técnica</div>
          <pre className="max-h-80 overflow-auto rounded border border-gray-200 bg-white p-3 text-xs">
            {payloadText(row.request_payload)}
          </pre>
        </div>
        <div className="min-w-0">
          <div className="mb-1 text-xs font-semibold uppercase text-gray-500">Respuesta técnica</div>
          <pre className="max-h-80 overflow-auto rounded border border-gray-200 bg-white p-3 text-xs">
            {payloadText(row.response_payload)}
          </pre>
        </div>
      </div>
    </>
  );
}

function ExpandedJobDetail({
  row,
  canManage,
  form,
  searchForm,
  searchState,
  onSelectCandidate,
  onUpdateManual,
  onUpdateSearch,
  onSearch,
  onConfirm,
  diagnosis = null,
  diagnosisBusy = false,
  onRetry,
  onMoveFrom,
  onFixArticle,
  onDiscard,
  onEdit,
}) {
  return (
    <>
      <JobStockDiagnosisPanel
        row={row}
        diagnosis={diagnosis}
        canManage={canManage}
        busy={diagnosisBusy}
        onRetry={onRetry}
        onMoveFrom={onMoveFrom}
        onFixArticle={onFixArticle}
        onDiscard={onDiscard}
        onEdit={onEdit}
      />
      <ArticleResolutionPanel
        row={row}
        canManage={canManage}
        form={form}
        searchForm={searchForm}
        searchState={searchState}
        onSelectCandidate={onSelectCandidate}
        onUpdateManual={onUpdateManual}
        onUpdateSearch={onUpdateSearch}
        onSearch={onSearch}
        onConfirm={onConfirm}
      />
      <JobDiagnostic row={row} />
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="min-w-0">
          <div className="mb-1 text-xs font-semibold uppercase text-gray-500">Request</div>
          <pre className="max-h-80 overflow-auto rounded border border-gray-200 bg-white p-3 text-xs">
            {payloadText(row.request_payload)}
          </pre>
        </div>
        <div className="min-w-0">
          <div className="mb-1 text-xs font-semibold uppercase text-gray-500">Response</div>
          <pre className="max-h-80 overflow-auto rounded border border-gray-200 bg-white p-3 text-xs">
            {payloadText(row.response_payload)}
          </pre>
        </div>
      </div>
    </>
  );
}

function pdfSourceLabel(source) {
  if (source === "db") return "Configurado";
  if (source === "env") return "Env";
  return "Sin configurar";
}

function pdfFieldMeta(settings, companyKey, field) {
  const item = (settings?.items || []).find((row) => row.companyKey === companyKey);
  return item?.[field] || {};
}

function PdfOutputSettingsPanel({
  settings,
  form,
  selectedCompanyKey,
  canManage,
  loading,
  saving,
  error,
  message,
  onSelectCompany,
  onChange,
  onReload,
  onSave,
}) {
  const mounts = Array.isArray(settings?.windowsPathMounts) ? settings.windowsPathMounts : [];
  const companies = form.length ? form : pdfSettingsCompanies(settings);
  const selectedRow = form.find((row) => row.companyKey === selectedCompanyKey) || form[0] || null;
  const remitos = selectedRow ? pdfFieldMeta(settings, selectedRow.companyKey, "remitos") : {};
  const facturas = selectedRow ? pdfFieldMeta(settings, selectedRow.companyKey, "facturas") : {};

  return (
    <section className="mt-4 rounded border border-gray-200 bg-white p-3">
      <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
        <div>
          <h2 className="text-base font-semibold text-gray-900">Ubicación de PDFs</h2>
          <div className="mt-1 flex flex-wrap gap-2 text-xs text-gray-500">
            {mounts.map((mount) => (
              <span
                key={mount.drive}
                className={`rounded border px-2 py-0.5 ${mount.mounted ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-amber-200 bg-amber-50 text-amber-800"}`}
              >
                {mount.drive}: {mount.mounted ? "montado" : "sin montar"}
              </span>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="inline-flex h-9 items-center justify-center gap-2 rounded border border-gray-300 px-3 text-sm hover:bg-gray-50 disabled:opacity-60"
            onClick={onReload}
            disabled={loading || saving}
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Actualizar
          </button>
          {canManage && (
            <button
              type="button"
              className="inline-flex h-9 items-center justify-center gap-2 rounded bg-gray-900 px-3 text-sm text-white hover:bg-gray-800 disabled:opacity-60"
              onClick={onSave}
              disabled={loading || saving || !selectedRow}
            >
              <Save className="h-4 w-4" />
              {saving ? "Guardando..." : "Guardar"}
            </button>
          )}
        </div>
      </div>

      {error && <div className="mt-3 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}
      {message && <div className="mt-3 rounded border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{message}</div>}

      <div className="mt-3 grid gap-3 lg:grid-cols-[minmax(220px,320px)_1fr]">
        <label className="block">
          <span className="text-xs font-medium text-gray-600">Empresa</span>
          <select
            className="mt-1 h-10 w-full rounded border border-gray-300 px-2 text-sm disabled:bg-gray-50"
            value={selectedRow?.companyKey || ""}
            onChange={(event) => onSelectCompany(event.target.value)}
            disabled={loading || saving || companies.length === 0}
          >
            {companies.length === 0 && <option value="">Sin empresas disponibles</option>}
            {companies.map((company) => (
              <option key={company.companyKey || company.key} value={company.companyKey || company.key}>
                {company.companyLabel || company.label || company.companyKey || company.key}
              </option>
            ))}
          </select>
          {selectedRow?.bejermanCompany && (
            <div className="mt-1 text-xs text-gray-500">Código Bejerman: {selectedRow.bejermanCompany}</div>
          )}
        </label>

        {selectedRow ? (
          <div className="grid gap-3 lg:grid-cols-2">
            <label className="block">
              <span className="text-xs font-medium text-gray-600">Remitos</span>
              <input
                className="mt-1 h-10 w-full rounded border border-gray-300 px-3 text-sm disabled:bg-gray-50"
                value={selectedRow.remitosDir}
                onChange={(event) => onChange(selectedRow.companyKey, "remitosDir", event.target.value)}
                placeholder="Z:\\..."
                disabled={!canManage || saving}
              />
              <PdfOutputStatus meta={remitos} />
            </label>
            <label className="block">
              <span className="text-xs font-medium text-gray-600">Facturas</span>
              <input
                className="mt-1 h-10 w-full rounded border border-gray-300 px-3 text-sm disabled:bg-gray-50"
                value={selectedRow.facturasDir}
                onChange={(event) => onChange(selectedRow.companyKey, "facturasDir", event.target.value)}
                placeholder="Z:\\..."
                disabled={!canManage || saving}
              />
              <PdfOutputStatus meta={facturas} />
            </label>
          </div>
        ) : (
          <div className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
            No hay empresas Bejerman disponibles para configurar.
          </div>
        )}
      </div>
    </section>
  );
}

function PdfOutputStatus({ meta }) {
  const validationError = meta?.validationError || "";
  if (validationError) {
    return <div className="mt-1 break-words text-xs text-red-700">{validationError}</div>;
  }
  const source = meta?.source || "none";
  const effectiveDir = meta?.effectiveDir || "";
  return (
    <div className="mt-1 break-words text-xs text-gray-500">
      {pdfSourceLabel(source)}
      {effectiveDir ? `: ${effectiveDir}` : ""}
    </div>
  );
}

export default function BejermanSync() {
  const { user } = useAuth();
  const location = useLocation();
  const canManage = can(user, PERMISSION_CODES.ACTION_BEJERMAN_SYNC_MANAGE);
  const canEditOrders = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_ASSIGN_ARTICLES);
  const canGenerateRemito = can(user, PERMISSION_CODES.ACTION_DELIVERY_ORDER_GENERATE_BEJERMAN_REMITO);
  // Los avisos por mail linkean acá ya filtrados (p. ej. ?source=ingreso_conflicto). Sin leer
  // la query, el jefe caía en la lista completa y tenía que volver a buscar el caso a mano.
  const initialQuery = new URLSearchParams(window.location.search);
  const [filters, setFilters] = useState({
    process_type: initialQuery.get("process_type") || (initialQuery.get("source") ? "remito" : "all"),
    status: initialQuery.get("status") || "",
    sync_type: "",
    source: initialQuery.get("source") || "",
    company_key: "",
    q: "",
    cliente: "",
    articulo: "",
    history: false,
  });
  const [rows, setRows] = useState([]);
  const [counters, setCounters] = useState({});
  const [remitoRows, setRemitoRows] = useState([]);
  const [remitoCounters, setRemitoCounters] = useState({});
  const [loading, setLoading] = useState(false);
  const [autoRefreshing, setAutoRefreshing] = useState(false);
  const [remitoLoading, setRemitoLoading] = useState(false);
  const [remitoAutoRefreshing, setRemitoAutoRefreshing] = useState(false);
  const [err, setErr] = useState("");
  const [remitoErr, setRemitoErr] = useState("");
  const [remitoActionState, setRemitoActionState] = useState({});
  const [resolveTarget, setResolveTarget] = useState(null);
  const [retryingJobId, setRetryingJobId] = useState(null);
  const [diagnosingJobId, setDiagnosingJobId] = useState(null);
  // Resultado de «Ver en Bejerman» de esta sesión, por job. El último también queda guardado en
  // el job (response_payload.diagnosis) y es lo que se muestra si acá no hay uno más nuevo.
  const [diagnoses, setDiagnoses] = useState({});
  const [partidaStocks, setPartidaStocks] = useState({});
  const [msg, setMsg] = useState("");
  const [expanded, setExpanded] = useState({});
  const [remitoExpanded, setRemitoExpanded] = useState({});
  const [processSort, setProcessSort] = useState("");
  const [mappingForms, setMappingForms] = useState({});
  const [articleSearchForms, setArticleSearchForms] = useState({});
  const [articleSearchState, setArticleSearchState] = useState({});
  const [editModal, setEditModal] = useState(null);
  const [pdfSettings, setPdfSettings] = useState(null);
  const [pdfSettingsForm, setPdfSettingsForm] = useState([]);
  const [selectedPdfCompanyKey, setSelectedPdfCompanyKey] = useState("");
  const [pdfSettingsLoading, setPdfSettingsLoading] = useState(false);
  const [pdfSettingsSaving, setPdfSettingsSaving] = useState(false);
  const [pdfSettingsError, setPdfSettingsError] = useState("");
  const [pdfSettingsMessage, setPdfSettingsMessage] = useState("");
  const filtersRef = useRef(filters);
  const rowsRef = useRef(rows);
  const remitoRowsRef = useRef(remitoRows);
  const editModalRef = useRef(editModal);
  const editSearchSeqRef = useRef(0);
  const loadingRef = useRef(false);
  const remitoLoadingRef = useRef(false);
  const autoRefreshPausedRef = useRef(false);

  useEffect(() => {
    filtersRef.current = filters;
  }, [filters]);

  useEffect(() => {
    rowsRef.current = rows;
  }, [rows]);

  useEffect(() => {
    remitoRowsRef.current = remitoRows;
  }, [remitoRows]);

  useEffect(() => {
    const processId = new URLSearchParams(location.search).get("processId");
    if (!processId || !remitoRows.length) return;
    const row = remitoRows.find((item) => (item.process_id || `${item.source}:${item.id}`) === processId);
    if (!row) return;
    const key = `remito:${row.process_id || `${row.source}:${row.id}`}`;
    setRemitoExpanded((current) => ({ ...current, [key]: true }));
  }, [location.search, remitoRows]);

  useEffect(() => {
    editModalRef.current = editModal;
  }, [editModal]);

  const pauseAutoRefresh = useCallback(() => {
    autoRefreshPausedRef.current = true;
  }, []);

  const resumeAutoRefresh = useCallback(() => {
    autoRefreshPausedRef.current = false;
  }, []);

  const handleQueuePointerEnter = useCallback((event) => {
    if (event.pointerType !== "touch") pauseAutoRefresh();
  }, [pauseAutoRefresh]);

  const handleQueuePointerLeave = useCallback((event) => {
    if (event.pointerType !== "touch") resumeAutoRefresh();
  }, [resumeAutoRefresh]);

  const handleQueueBlur = useCallback((event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) {
      resumeAutoRefresh();
    }
  }, [resumeAutoRefresh]);

  const shouldSkipAutoRefresh = useCallback(() => (
    document.visibilityState === "hidden" ||
    autoRefreshPausedRef.current ||
    !!editModalRef.current
  ), []);

  const load = useCallback(async ({ silent = false } = {}) => {
    if (processTypeValue(filtersRef.current) === "remito") {
      setRows([]);
      setCounters({});
      setErr("");
      return;
    }
    if (loadingRef.current) return;
    loadingRef.current = true;
    if (silent) {
      setAutoRefreshing(true);
    } else {
      setLoading(true);
      setErr("");
    }
    try {
      const data = await getBejermanJobs(stockApiFilters(filtersRef.current));
      const nextRows = Array.isArray(data?.items) ? data.items : [];
      setRows((currentRows) => {
        if (!silent || currentRows.length === 0) return nextRows;
        const nextById = new Map(nextRows.map((row) => [row.id, row]));
        const keptRows = currentRows.map((row) => nextById.get(row.id)).filter(Boolean);
        const keptIds = new Set(keptRows.map((row) => row.id));
        const newRows = nextRows.filter((row) => !keptIds.has(row.id));
        return [...keptRows, ...newRows];
      });
      setCounters(data?.counters || {});
      setErr("");
    } catch (e) {
      if (!silent || rowsRef.current.length === 0) {
        setErr(e?.message || "No se pudo cargar la cola Bejerman.");
      }
    } finally {
      loadingRef.current = false;
      if (silent) {
        setAutoRefreshing(false);
      } else {
        setLoading(false);
      }
    }
  }, []);

  const loadRemitos = useCallback(async ({ silent = false } = {}) => {
    if (processTypeValue(filtersRef.current) === "stock") {
      setRemitoRows([]);
      setRemitoCounters({});
      setRemitoErr("");
      return;
    }
    if (remitoLoadingRef.current) return;
    remitoLoadingRef.current = true;
    if (silent) {
      setRemitoAutoRefreshing(true);
    } else {
      setRemitoLoading(true);
      setRemitoErr("");
    }
    try {
      const data = await getBejermanRemitoProcesses(remitoApiFilters(filtersRef.current));
      const nextRows = Array.isArray(data?.items) ? data.items : [];
      setRemitoRows((currentRows) => {
        if (!silent || currentRows.length === 0) return nextRows;
        const nextById = new Map(nextRows.map((row) => [row.process_id || `${row.source}:${row.id}`, row]));
        const keptRows = currentRows.map((row) => nextById.get(row.process_id || `${row.source}:${row.id}`)).filter(Boolean);
        const keptIds = new Set(keptRows.map((row) => row.process_id || `${row.source}:${row.id}`));
        const newRows = nextRows.filter((row) => !keptIds.has(row.process_id || `${row.source}:${row.id}`));
        return [...keptRows, ...newRows];
      });
      setRemitoCounters(data?.counters || {});
      setRemitoErr("");
    } catch (e) {
      if (!silent || remitoRowsRef.current.length === 0) {
        setRemitoErr(e?.message || "No se pudieron cargar los remitos Bejerman.");
      }
    } finally {
      remitoLoadingRef.current = false;
      if (silent) {
        setRemitoAutoRefreshing(false);
      } else {
        setRemitoLoading(false);
      }
    }
  }, []);

  const loadPdfSettings = useCallback(async () => {
    setPdfSettingsLoading(true);
    setPdfSettingsError("");
    try {
      const data = await getBejermanPdfOutputSettings();
      const nextForm = normalizePdfSettingsForm(data);
      setPdfSettings(data || null);
      setPdfSettingsForm(nextForm);
      setSelectedPdfCompanyKey((current) => (
        nextForm.some((row) => row.companyKey === current)
          ? current
          : (nextForm[0]?.companyKey || "")
      ));
      setPdfSettingsMessage("");
    } catch (e) {
      setPdfSettingsError(e?.message || "No se pudo cargar la ubicación de PDFs.");
    } finally {
      setPdfSettingsLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    loadRemitos();
  }, [loadRemitos]);

  useEffect(() => {
    loadPdfSettings();
  }, [loadPdfSettings]);

  useEffect(() => {
    const refresh = () => {
      if (shouldSkipAutoRefresh()) return;
      load({ silent: true });
      loadRemitos({ silent: true });
    };
    const intervalId = window.setInterval(refresh, AUTO_REFRESH_MS);
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") refresh();
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      window.clearInterval(intervalId);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [load, loadRemitos, shouldSkipAutoRefresh]);

  // Los contadores vienen sin el filtro de estado aplicado: cuentan todos los estados.
  const processCounters = useMemo(() => {
    const type = processTypeValue(filters);
    const next = {};
    const add = (source) => {
      Object.entries(source || {}).forEach(([status, value]) => {
        next[status] = (next[status] || 0) + Number(value || 0);
      });
    };
    if (type !== "remito") add(counters);
    if (type !== "stock") add(remitoCounters);
    return next;
  }, [counters, filters, remitoCounters]);
  const allProcessCount = sumStatusCounters(processCounters, Object.keys(processCounters));
  const activeStatuses = statusFilterValues(filters.status);
  const processTotal = activeStatuses.length
    ? sumStatusCounters(processCounters, activeStatuses)
    : allProcessCount;
  const processRows = useMemo(() => {
    const type = processTypeValue(filters);
    const stockRows = type === "remito"
      ? []
      : rows.map((row) => ({
          kind: "stock",
          key: `stock:${row.id}`,
          row,
          sortAt: processAttemptedAt(row),
        }));
    const remitoProcessRows = type === "stock"
      ? []
      : remitoRows.map((row) => ({
          kind: "remito",
          key: `remito:${row.process_id || `${row.source}:${row.id}`}`,
          row,
          sortAt: processAttemptedAt(row),
        }));
    return [...stockRows, ...remitoProcessRows].sort((a, b) => {
      // Lo que tuvo un problema va arriba aunque sea viejo: es lo que hay que atender.
      const byStatus = processStatusRank(a.row?.status) - processStatusRank(b.row?.status);
      if (byStatus) return byStatus;
      const byDate = processDateMs(b.sortAt) - processDateMs(a.sortAt);
      if (byDate) return byDate;
      return String(b.key).localeCompare(String(a.key));
    });
  }, [filters, rows, remitoRows]);
  const displayProcessRows = useMemo(
    () => sortRows(processRows, processSort, {
      estado_tipo: {
        getValue: (item) => [
          processStatusRank(item.row?.status),
          STATUS_LABELS[item.row?.status] || item.row?.status || "",
          PROCESS_KIND_LABELS[item.kind] || "",
          companyLabel(item.row),
        ].join(" "),
      },
      documento: {
        getValue: (item) => item.kind === "remito"
          ? remitoDocumentLabel(item.row)
          : `${item.row?.ingreso_id || ""} ${equipmentLabel(item.row)}`,
      },
      referencia: {
        getValue: (item) => item.kind === "remito"
          ? `${item.row?.source_reference || ""} ${item.row?.customer_name || item.row?.cliente || ""}`
          : `${item.row?.numero_serie || ""} ${item.row?.numero_interno || ""} ${item.row?.article_code || ""}`,
      },
      seguimiento: { getValue: (item) => processAttemptedAt(item.row), type: "date" },
    }),
    [processRows, processSort],
  );
  const processLoading = (
    (processTypeValue(filters) !== "remito" && loading) ||
    (processTypeValue(filters) !== "stock" && remitoLoading)
  );
  const refreshing = loading || autoRefreshing || remitoLoading || remitoAutoRefreshing;
  const companyOptions = useMemo(() => {
    const byKey = new Map();
    pdfSettingsCompanies(pdfSettings).forEach((company) => {
      byKey.set(company.key, company);
    });
    [...rows, ...remitoRows].forEach((row) => {
      const key = String(row?.company_key || "").trim().toUpperCase();
      if (key && !byKey.has(key)) {
        byKey.set(key, {
          key,
          label: row?.company_label || key,
          bejermanCompany: "",
          isTest: false,
        });
      }
    });
    return Array.from(byKey.values());
  }, [pdfSettings, rows, remitoRows]);

  const updateFilter = (key, value) => {
    setFilters((prev) => {
      const next = { ...prev, [key]: value };
      if (key === "process_type") {
        if (value !== "stock") next.sync_type = "";
        if (value !== "remito") next.source = "";
        if (value === "remito") next.articulo = "";
      }
      return next;
    });
  };

  const updatePdfSetting = (companyKey, key, value) => {
    setPdfSettingsForm((prev) => prev.map((row) => (
      row.companyKey === companyKey ? { ...row, [key]: value } : row
    )));
    setPdfSettingsMessage("");
  };

  const savePdfSettings = async () => {
    if (!canManage || pdfSettingsSaving) return;
    setPdfSettingsSaving(true);
    setPdfSettingsError("");
    setPdfSettingsMessage("");
    try {
      const data = await putBejermanPdfOutputSettings({
        items: pdfSettingsForm.map((row) => ({
          companyKey: row.companyKey,
          remitosDir: row.remitosDir,
          facturasDir: row.facturasDir,
        })),
      });
      setPdfSettings(data || null);
      setPdfSettingsForm(normalizePdfSettingsForm(data));
      setPdfSettingsMessage("Ubicación de PDFs guardada.");
    } catch (e) {
      setPdfSettingsError(e?.message || "No se pudo guardar la ubicación de PDFs.");
    } finally {
      setPdfSettingsSaving(false);
    }
  };

  const retry = async (row, { moveFrom = "", fixArticle = null, skipConfirm = false } = {}) => {
    const jobId = row?.id;
    if (!jobId) return;
    if (moveFrom) {
      const confirmado = window.confirm(
        `Se va a cambiar el origen de la operación #${jobId} de ${row.source_deposit || "-"} a ${moveFrom} y reintentarla: `
          + `el equipo sale de ${moveFrom} y entra en ${row.target_deposit || "-"}. `
          + "Antes de mover nada se vuelve a confirmar en Bejerman que el equipo está ahí. ¿Continuar?",
      );
      if (!confirmado) return;
    } else if (fixArticle) {
      const confirmado = window.confirm(
        `Se va a corregir en Bejerman la partida ${row.numero_serie || ""} en ${fixArticle.deposit || "-"}: `
          + `sale como artículo ${fixArticle.fromArticle || "-"} y entra como ${fixArticle.toArticle || "-"}. `
          + "Después se reintenta la operación.\n\n"
          + "Úselo sólo si el equipo es de verdad el artículo que tiene confirmado en NEXORA. ¿Continuar?",
      );
      if (!confirmado) return;
    } else if (!skipConfirm && !confirmRetryAgainstAdvice(row?.retry_advice)) {
      return;
    }
    setErr("");
    setMsg("");
    // El backend procesa el job dentro del request, así que esto puede tardar unos segundos.
    setRetryingJobId(jobId);
    try {
      const payload = moveFrom ? { move_from: moveFrom } : fixArticle ? { fix_article: true } : {};
      const updated = await postBejermanJobRetry(jobId, payload);
      const status = String(updated?.status || "").trim();
      if (status === "succeeded") setMsg("La operación se sincronizó con Bejerman.");
      else if (updated?.last_error) setErr(updated.last_error);
      else if (status === "pending") setMsg("La operación quedó encolada para reintentar.");
      await load();
    } catch (e) {
      setErr(e?.data?.detail || e?.message || "No se pudo reintentar la operación.");
    } finally {
      setRetryingJobId(null);
    }
  };

  // «Ver en Bejerman»: sólo lee. Abre el detalle de la fila, que es donde se ve el resultado y
  // las salidas que ofrece (dar por hecha, mover desde donde está, descartar).
  const diagnose = async (row) => {
    if (!row?.id) return;
    setErr("");
    setMsg("");
    setDiagnosingJobId(row.id);
    try {
      const result = await postBejermanJobDiagnose(row.id);
      setDiagnoses((prev) => ({ ...prev, [row.id]: result }));
      setExpanded((prev) => ({ ...prev, [row.id]: true }));
    } catch (e) {
      setErr(e?.data?.detail || e?.message || "No se pudo consultar Bejerman.");
    } finally {
      setDiagnosingJobId(null);
    }
  };

  // Mismo «Ver en Bejerman» para los remitos que Bejerman rechaza por el stock de la partida.
  const lookupPartidaStock = async (row) => {
    const key = row?.process_id || `${row?.source}:${row?.id}`;
    const serial = trimValue(row?.numero_serie);
    if (!serial) return;
    setPartidaStocks((prev) => ({ ...prev, [key]: { loading: true } }));
    setRemitoExpanded((prev) => ({ ...prev, [`remito:${key}`]: true }));
    try {
      const data = await getBejermanPartidaStock({ serial, company_key: row?.company_key || "" });
      setPartidaStocks((prev) => ({ ...prev, [key]: { data } }));
    } catch (e) {
      setPartidaStocks((prev) => ({
        ...prev,
        [key]: { error: e?.data?.detail || e?.message || "No se pudo consultar Bejerman." },
      }));
    }
  };

  // Descartar pide el motivo y lo guarda: un job cerrado sin explicación es
  // indistinguible de un movimiento de stock que se perdió. Desde «Ver en Bejerman» el motivo
  // llega propuesto con lo que se consultó.
  const cancelJob = async (row, suggestedReason = "") => {
    if (!row?.id) return;
    const reason = window.prompt(
      `Se va a cerrar la operación #${row.id} sin ejecutarla.

` +
        "Escriba por qué (queda asentado en el historial):",
      suggestedReason || "",
    );
    if (reason === null) return;
    if (!reason.trim()) {
      setErr("Escriba el motivo por el que se descarta la operación.");
      return;
    }
    setErr("");
    setMsg("");
    setRetryingJobId(row.id);
    try {
      await postBejermanJobCancel(row.id, reason.trim());
      setMsg("La operación quedó cerrada como descartada.");
      await load();
    } catch (e) {
      setErr(e?.message || "No se pudo descartar la operación.");
    } finally {
      setRetryingJobId(null);
    }
  };

  const retryRemito = async (row, action = "retry", extraPayload = null) => {
    if (!row?.source || !row?.id) return;
    const actionKey = row.process_id || `${row.source}:${row.id}`;
    if (action === "reissue_corrected") {
      const confirmed = window.confirm(
        `Se volverá a verificar Bejerman y, únicamente si el RT no existe, se emitirá el remito corregido para ${remitoDocumentLabel(row)}. ¿Desea continuar?`,
      );
      if (!confirmed) return;
    }
    if (action === "retry" && !confirmRetryAgainstAdvice(row?.retry_advice)) return;
    setRemitoErr("");
    setMsg("");
    setRemitoActionState((prev) => ({
      ...prev,
      [actionKey]: { loading: true, action, error: "" },
    }));
    try {
      const response = await postBejermanRemitoProcessRetry(
        row.source,
        row.id,
        extraPayload
          ? { action, ...extraPayload }
          : action === "reissue_corrected"
          ? { action, confirm: true }
          : { action },
      );
      if (action === "resolve") {
        const mensajePorDecision = {
          adopt: `Se adoptó el comprobante indicado para ${remitoDocumentLabel(row)}.`,
          duplicate: `${remitoDocumentLabel(row)} se cerró como duplicado.`,
        };
        // «No se emitió» puede volver como adopción: antes de aceptarlo, NEXORA mira
        // Bejerman otra vez y, si el remito sí entró con el sello del proceso, lo carga.
        const adoptadoEnLugarDeNoEmitido = Boolean(response?.result?.notEmittedRejected);
        setMsg(
          adoptadoEnLugarDeNoEmitido
            ? `${remitoDocumentLabel(row)}: no se marcó como no emitido porque Bejerman tiene el remito ${response.result.remitoNumber || ""} con el sello de este proceso. Quedó cargado en la orden.`
            : mensajePorDecision[extraPayload?.decision]
              || `${remitoDocumentLabel(row)} quedó habilitado para corregir y reemitir.`,
        );
      } else if (action === "verify" && row.source === "ingreso") {
        const found = Array.isArray(response?.result?.candidates) ? response.result.candidates : [];
        setMsg(
          found.length
            ? `Bejerman tiene ${found.length === 1 ? "un remito" : `${found.length} remitos`} de ingreso de esta serie para ${remitoDocumentLabel(row)}: use «Resolver revisión» para adoptarlo.`
            : `No hay ningún remito de ingreso de esta serie en Bejerman para ${remitoDocumentLabel(row)}: use «Resolver revisión» → «No se emitió» para poder volver a emitirlo.`,
        );
        setRemitoExpanded((prev) => ({ ...prev, [`remito:${actionKey}`]: true }));
      } else if (action === "verify") {
        setMsg(`Se verificó ${remitoDocumentLabel(row)} en Bejerman. Revise el nuevo estado antes de continuar.`);
      } else if (action === "reissue_corrected") {
        setMsg(`Se emitió el remito corregido para ${remitoDocumentLabel(row)}.`);
      } else {
        setMsg(`Proceso de remito ${remitoDocumentLabel(row)} reintentado.`);
      }
    } catch (e) {
      const actionError = e?.data?.detail || e?.message || "No se pudo reintentar el remito.";
      setRemitoErr(actionError);
      setRemitoActionState((prev) => ({
        ...prev,
        [actionKey]: { loading: false, action, error: actionError },
      }));
      // El modal de resolución muestra el error donde el operador está mirando; para
      // eso necesita que la falla le llegue y no muera acá.
      if (extraPayload) throw e;
    } finally {
      await loadRemitos();
      setRemitoActionState((prev) => ({
        ...prev,
        [actionKey]: { ...(prev[actionKey] || {}), loading: false, action },
      }));
    }
  };

  const openEditModal = async (row) => {
    if (!row?.id || !row?.device_id) return;
    setErr("");
    setMsg("");
    const initialArticle = {
      article_code: effectiveArticleCode(row),
      article_description: effectiveArticleDescription(row),
    };
    const fallbackDevice = {
      id: row.device_id,
      numero_serie: row.numero_serie || "",
      numero_interno: row.numero_interno || "",
      customer_nombre: row.cliente || "",
      marca: row.marca || "",
      modelo: row.modelo || "",
      variante: row.variante || "",
    };
    setEditModal({
      row,
      loading: true,
      saving: false,
      error: "",
      device: fallbackDevice,
      initialDevice: {
        numero_serie: fallbackDevice.numero_serie,
        numero_interno: fallbackDevice.numero_interno,
      },
      deviceForm: {
        numero_serie: fallbackDevice.numero_serie,
        numero_interno: fallbackDevice.numero_interno,
      },
      initialArticle,
      articleForm: initialArticle,
      searchQuery: "",
      searchLoading: false,
      searchError: "",
      searchItems: [],
      searchPerformed: false,
    });
    try {
      const data = await getDeviceEditable(row.device_id);
      const device = data?.device || fallbackDevice;
      const initialDevice = {
        numero_serie: device.numero_serie || "",
        numero_interno: device.numero_interno || "",
      };
      setEditModal((prev) => (
        prev?.row?.id === row.id
          ? {
              ...prev,
              loading: false,
              device,
              initialDevice,
              deviceForm: initialDevice,
            }
          : prev
      ));
    } catch (e) {
      setEditModal((prev) => (
        prev?.row?.id === row.id
          ? {
              ...prev,
              loading: false,
              error: e?.message || "No se pudo cargar el equipo.",
            }
          : prev
      ));
    }
  };

  const updateEditDevice = (key, value) => {
    setEditModal((prev) => prev ? ({
      ...prev,
      deviceForm: { ...(prev.deviceForm || {}), [key]: value },
    }) : prev);
  };

  const updateEditArticle = (key, value) => {
    setEditModal((prev) => prev ? ({
      ...prev,
      articleForm: { ...(prev.articleForm || {}), [key]: value },
    }) : prev);
  };

  const updateModalSearch = (query) => {
    setEditModal((prev) => prev ? ({ ...prev, searchQuery: query }) : prev);
  };

  const searchModalArticles = async () => {
    const modal = editModal;
    const jobId = trimValue(modal?.row?.id);
    if (!jobId) return;
    const query = trimValue(modal.searchQuery);
    const requestId = ++editSearchSeqRef.current;
    let timeoutId = null;
    setEditModal((prev) => (
      trimValue(prev?.row?.id) === jobId
        ? {
            ...prev,
            searchLoading: true,
            searchError: "",
            searchPerformed: false,
          }
        : prev
    ));
    let searchItems = [];
    let searchError = "";
    let searchPerformed = false;
    try {
      const timeout = new Promise((_, reject) => {
        timeoutId = window.setTimeout(() => {
          reject(new Error("La búsqueda tardó demasiado. Probá de nuevo."));
        }, 60000);
      });
      const data = await Promise.race([
        getBejermanArticles({ job_id: jobId, q: query }),
        timeout,
      ]);
      searchItems = Array.isArray(data?.items) ? data.items : [];
      searchPerformed = true;
    } catch (e) {
      searchError = e?.message || "No se pudo buscar artículos Bejerman.";
    } finally {
      if (timeoutId !== null) window.clearTimeout(timeoutId);
      if (editSearchSeqRef.current !== requestId) return;
      setEditModal((prev) => (
        prev
          ? {
              ...prev,
              searchLoading: false,
              searchItems,
              searchError,
              searchPerformed,
            }
          : prev
      ));
    }
  };

  const selectModalCandidate = (candidate) => {
    setEditModal((prev) => prev ? ({
      ...prev,
      articleForm: {
        ...(prev.articleForm || {}),
        article_code: candidate?.article_code || "",
        article_description: candidate?.article_description || "",
      },
    }) : prev);
  };

  const saveEditModal = async () => {
    const modal = editModal;
    if (!modal?.row) return;
    const deviceId = modal.row.device_id;
    const deviceForm = modal.deviceForm || {};
    const initialDevice = modal.initialDevice || {};
    const articleForm = modal.articleForm || {};
    const initialArticle = modal.initialArticle || {};
    const nextArticleCode = trimValue(articleForm.article_code);
    const nextArticleDescription = trimValue(articleForm.article_description);
    const articleChanged =
      nextArticleCode !== trimValue(initialArticle.article_code) ||
      nextArticleDescription !== trimValue(initialArticle.article_description);
    const devicePayload = {};
    if (trimValue(deviceForm.numero_serie) !== trimValue(initialDevice.numero_serie)) {
      devicePayload.numero_serie = trimValue(deviceForm.numero_serie);
    }
    if (trimValue(deviceForm.numero_interno) !== trimValue(initialDevice.numero_interno)) {
      devicePayload.numero_interno = trimValue(deviceForm.numero_interno);
    }

    if (!Object.keys(devicePayload).length && !articleChanged) {
      setEditModal((prev) => prev ? ({ ...prev, error: "No hay cambios para guardar." }) : prev);
      return;
    }
    if (articleChanged && !nextArticleCode) {
      setEditModal((prev) => prev ? ({ ...prev, error: "El código de artículo Bejerman no puede quedar vacío." }) : prev);
      return;
    }

    setEditModal((prev) => prev ? ({ ...prev, saving: true, error: "" }) : prev);
    try {
      let articleResult = null;
      if (Object.keys(devicePayload).length) {
        await patchDeviceEditable(deviceId, devicePayload);
      }
      if (articleChanged) {
        articleResult = await postBejermanArticleMapping({
          job_id: modal.row.id,
          article_code: nextArticleCode,
          article_description: nextArticleDescription,
        });
      }
      setEditModal(null);
      const reopened = Number(articleResult?.reopened_jobs || 0);
      const details = reopened > 0 ? ` Jobs reabiertos: ${reopened}.` : "";
      setMsg(`Cambios guardados.${details}`);
      await load();
    } catch (e) {
      setEditModal((prev) => prev ? ({
        ...prev,
        saving: false,
        error: e?.message || "No se pudieron guardar los cambios.",
      }) : prev);
    }
  };

  const updateMappingForm = (jobId, key, value) => {
    setMappingForms((prev) => ({
      ...prev,
      [jobId]: {
        ...(prev[jobId] || {}),
        [key]: value,
        ...(key === "article_code" ? { selectedCandidate: null } : {}),
      },
    }));
  };

  const selectCandidate = (jobId, candidate) => {
    setErr("");
    setMsg("");
    setMappingForms((prev) => ({
      ...prev,
      [jobId]: {
        ...(prev[jobId] || {}),
        article_code: candidate?.article_code || "",
        article_description: candidate?.article_description || "",
        selectedCandidate: candidate,
      },
    }));
  };

  const updateArticleSearch = (jobId, query) => {
    setArticleSearchForms((prev) => ({
      ...prev,
      [jobId]: { ...(prev[jobId] || {}), query },
    }));
  };

  const searchArticles = async (job) => {
    const query = (articleSearchForms[job.id]?.query || "").trim();
    setErr("");
    setMsg("");
    setArticleSearchState((prev) => ({
      ...prev,
      [job.id]: {
        ...(prev[job.id] || {}),
        loading: true,
        error: "",
      },
    }));
    try {
      const data = await getBejermanArticles({ job_id: job.id, q: query });
      setArticleSearchState((prev) => ({
        ...prev,
        [job.id]: {
          loading: false,
          error: "",
          items: Array.isArray(data?.items) ? data.items : [],
          related_blocked_jobs: data?.related_blocked_jobs || 0,
        },
      }));
    } catch (e) {
      setArticleSearchState((prev) => ({
        ...prev,
        [job.id]: {
          ...(prev[job.id] || {}),
          loading: false,
          error: e?.message || "No se pudo buscar artículos Bejerman.",
        },
      }));
    }
  };

  const confirmMapping = async (job) => {
    const form = mappingForms[job.id] || {};
    const articleCode = (form.article_code || "").trim();
    if (!articleCode) {
      setErr("Ingrese o seleccione un código de artículo Bejerman.");
      return;
    }
    setErr("");
    setMsg("");
    const articleDescription = (
      form.article_description
      || form.selectedCandidate?.article_description
      || ""
    ).trim();
    try {
      const result = await postBejermanArticleMapping({
        job_id: job.id,
        article_code: articleCode,
        article_description: articleDescription,
      });
      setMappingForms((prev) => ({ ...prev, [job.id]: {} }));
      setArticleSearchState((prev) => ({ ...prev, [job.id]: {} }));
      setMsg(`Artículo Bejerman ${articleCode} aplicado a ${scopeText(job)}. Jobs reabiertos: ${Number(result?.reopened_jobs || 0)}.`);
      await load();
    } catch (e) {
      setErr(e?.message || "No se pudo confirmar el artículo.");
    }
  };

  const renderExpandedDetail = (row) => {
    const form = mappingForms[row.id] || {};
    const searchForm = articleSearchForms[row.id] || {};
    const searchState = articleSearchState[row.id] || {};

    return (
      <ExpandedJobDetail
        row={row}
        canManage={canManage}
        form={form}
        searchForm={searchForm}
        searchState={searchState}
        onSelectCandidate={(candidate) => selectCandidate(row.id, candidate)}
        onUpdateManual={(key, value) => updateMappingForm(row.id, key, value)}
        onUpdateSearch={(query) => updateArticleSearch(row.id, query)}
        onSearch={() => searchArticles(row)}
        onConfirm={() => confirmMapping(row)}
        diagnosis={diagnoses[row.id] || row?.response_payload?.diagnosis || null}
        diagnosisBusy={retryingJobId === row.id || diagnosingJobId === row.id}
        onRetry={retry}
        onMoveFrom={(target, deposit) => retry(target, { moveFrom: deposit })}
        onFixArticle={(target, option) => retry(target, { fixArticle: option })}
        onDiscard={cancelJob}
        onEdit={openEditModal}
      />
    );
  };

  const toggleProcessExpanded = (kind, key, isOpen) => {
    if (kind === "remito") {
      setRemitoExpanded((prev) => ({ ...prev, [key]: !isOpen }));
      return;
    }
    setExpanded((prev) => ({ ...prev, [key]: !isOpen }));
  };

  const renderProcessMobileCard = (process) => {
    const { kind, key, row } = process;
    const isRemito = kind === "remito";
    const openKey = isRemito ? key : row.id;
    const isOpen = isRemito ? !!remitoExpanded[openKey] : !!expanded[openKey];
    const message = isRemito ? remitoMessage(row) : jobMessage(row);
    const attemptedAt = processAttemptedAt(row);
    const createdAt = processCreatedAt(row);

    return (
      <MobileDataCard key={key} className="space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={row.status} />
              <span className="text-xs font-medium text-gray-600">{PROCESS_KIND_LABELS[kind]}</span>
              <span className="text-xs text-gray-500">{isRemito ? remitoSourceLabel(row) : operationLabel(row)}</span>
            </div>
            {isRemito ? (
              <>
                <div className="mt-2 font-semibold text-gray-900">{remitoDocumentLabel(row)}</div>
                <div className="mt-1"><RemitoReference row={row} /></div>
                <div className="text-xs text-gray-500">{row.customer_name || row.cliente || "-"}</div>
              </>
            ) : (
              <>
                <Link className="mt-2 inline-flex font-semibold text-blue-700 hover:underline" to={`/ingresos/${row.ingreso_id}`}>
                  {formatOS(row.ingreso_id)}
                </Link>
                <div className="mt-1 font-medium text-gray-900">{equipmentLabel(row)}</div>
                <div className="text-xs text-gray-500">{row.cliente || "-"}</div>
              </>
            )}
          </div>
          <button
            type="button"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded border border-gray-200 bg-white hover:bg-gray-50"
            onClick={() => toggleProcessExpanded(kind, openKey, isOpen)}
            aria-label={isOpen ? "Ocultar detalle" : "Ver detalle"}
          >
            {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
          </button>
        </div>

        <div className="grid grid-cols-1 gap-2 min-[420px]:grid-cols-2">
          <MobileDataField label="Empresa" value={companyLabel(row)} />
          <MobileDataField label={isRemito ? "Origen" : "Operación"} value={isRemito ? remitoSourceLabel(row) : operationLabel(row)} />
          <MobileDataField label="Intentos" value={row.attempts ?? 0} />
          <MobileDataField label="Creado" value={formatProcessDateTime(createdAt)} />
          <MobileDataField label="Último intento" value={formatProcessDateTime(attemptedAt)} />
          {isRemito ? (
            <>
              <MobileDataField label="Equipo" value={row.equipment_label || "-"} />
              <MobileDataField label="Serie" value={row.numero_serie || "-"} />
            </>
          ) : (
            <>
              <MobileDataField label="Depósitos" value={depositLabel(row)} />
              <MobileDataField label="Serie">
                <DeviceIdentifier row={row} />
              </MobileDataField>
              <MobileDataField label="Artículo">
                <ArticleSummary row={row} />
              </MobileDataField>
            </>
          )}
          <MobileDataField label="Último mensaje" className="min-[420px]:col-span-2" valueClassName="text-xs leading-relaxed text-gray-700">
            {message}
          </MobileDataField>
        </div>

        <RetryAdvice advice={row.retry_advice} />

        {isRemito ? (
          <RemitoActions
            row={row}
            canManage={canManage}
            canEditOrders={canEditOrders}
            canGenerateRemito={canGenerateRemito}
            onRetry={retryRemito}
            onResolve={(target) => setResolveTarget({ row: target })}
            onRefresh={() => loadRemitos()}
            onPartidaStock={lookupPartidaStock}
            actionState={remitoActionState[row.process_id || `${row.source}:${row.id}`]}
            partidaStockState={partidaStocks[row.process_id || `${row.source}:${row.id}`]}
          />
        ) : (
          <JobActions
            row={row}
            canManage={canManage}
            onEdit={openEditModal}
            onRetry={retry}
            onCancel={cancelJob}
            onDiagnose={diagnose}
            retryingJobId={retryingJobId}
            diagnosingJobId={diagnosingJobId}
          />
        )}

        {isOpen && (
          <div className="rounded border border-gray-200 bg-gray-50 p-3">
            {isRemito ? (
              <ExpandedRemitoDetail
                row={row}
                partidaStock={partidaStocks[row.process_id || `${row.source}:${row.id}`]}
              />
            ) : (
              renderExpandedDetail(row)
            )}
          </div>
        )}
      </MobileDataCard>
    );
  };

  const renderProcessDesktopRow = (process) => {
    const { kind, key, row } = process;
    const isRemito = kind === "remito";
    const openKey = isRemito ? key : row.id;
    const isOpen = isRemito ? !!remitoExpanded[openKey] : !!expanded[openKey];
    const message = isRemito ? remitoMessage(row) : jobMessage(row);
    const attemptedAt = processAttemptedAt(row);
    const createdAt = processCreatedAt(row);

    return (
      <Fragment key={key}>
        <tr className="border-t border-gray-100 align-top hover:bg-gray-50">
          <td className="px-2 py-2">
            <button
              type="button"
              className="inline-flex h-7 w-7 items-center justify-center rounded border border-gray-200 bg-white hover:bg-gray-50"
              onClick={() => toggleProcessExpanded(kind, openKey, isOpen)}
              aria-label={isOpen ? "Ocultar detalle" : "Ver detalle"}
            >
              {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
            </button>
          </td>
          <td className="px-3 py-2">
            <StatusBadge status={row.status} />
            <div className="mt-1.5 font-medium leading-tight text-gray-900">{PROCESS_KIND_LABELS[kind]}</div>
            <div className="mt-1 text-xs text-gray-500">{companyLabel(row)}</div>
            <div className="text-xs leading-tight text-gray-500">
              {isRemito ? remitoSourceLabel(row) : `${operationLabel(row)} · ${depositLabel(row)}`}
            </div>
          </td>
          <td className="px-3 py-2">
            {isRemito ? (
              <>
                <div className="break-words font-semibold leading-tight text-gray-900">{remitoDocumentLabel(row)}</div>
                <div className="mt-1 text-xs text-gray-500">{row.operation_label || "-"}</div>
                <div className="text-xs leading-tight text-gray-500">
                  {[row.comprobante_tipo, row.comprobante_pto_venta, row.comprobante_numero].map(trimValue).filter(Boolean).join(" · ")}
                </div>
              </>
            ) : (
              <>
                <Link className="font-semibold text-blue-700 hover:underline" to={`/ingresos/${row.ingreso_id}`}>
                  {formatOS(row.ingreso_id)}
                </Link>
                <div className="mt-1 break-words font-medium leading-tight text-gray-900">{equipmentLabel(row)}</div>
                <div className="text-xs leading-tight text-gray-500">{row.cliente || "-"}</div>
              </>
            )}
          </td>
          <td className="px-3 py-2">
            {isRemito ? (
              <>
                <RemitoReference row={row} />
                <div className="mt-1 break-words font-medium leading-tight text-gray-900">{row.equipment_label || "-"}</div>
                <div className="text-xs leading-tight text-gray-500">{row.customer_name || row.cliente || "-"}</div>
              </>
            ) : (
              <div className="min-w-0">
                <div className="text-[10px] font-semibold uppercase leading-tight text-gray-500">Serie</div>
                <div className="break-all leading-tight">
                  <DeviceIdentifier row={row} />
                </div>
                <div className="mt-2 text-[10px] font-semibold uppercase leading-tight text-gray-500">Artículo</div>
                <ArticleSummary row={row} />
              </div>
            )}
          </td>
          <td className="px-3 py-2">
            <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-500">
              <span>Intentos: {row.attempts ?? 0}</span>
              <span>Creado: {formatProcessDateTime(createdAt)}</span>
              <span>Último intento: {formatProcessDateTime(attemptedAt)}</span>
            </div>
            <div className="mt-1.5 line-clamp-3 text-xs leading-snug text-gray-700" title={message}>
              {message}
            </div>
            <RetryAdvice advice={row.retry_advice} className="mt-1.5" />
          </td>
          <td className="px-3 py-2">
            {isRemito ? (
              <RemitoActions
                row={row}
                canManage={canManage}
                canEditOrders={canEditOrders}
                canGenerateRemito={canGenerateRemito}
                onRetry={retryRemito}
                onResolve={(target) => setResolveTarget({ row: target })}
                onRefresh={() => loadRemitos()}
                onPartidaStock={lookupPartidaStock}
                actionState={remitoActionState[row.process_id || `${row.source}:${row.id}`]}
                partidaStockState={partidaStocks[row.process_id || `${row.source}:${row.id}`]}
                className="justify-end"
              />
            ) : (
              <JobActions
                row={row}
                canManage={canManage}
                onEdit={openEditModal}
                onRetry={retry}
                onCancel={cancelJob}
                onDiagnose={diagnose}
                retryingJobId={retryingJobId}
                diagnosingJobId={diagnosingJobId}
                className="justify-end"
              />
            )}
          </td>
        </tr>
        {isOpen && (
          <tr className="border-t border-gray-100 bg-gray-50/60">
            <td colSpan={6} className="p-3">
              {isRemito ? (
                <ExpandedRemitoDetail
                  row={row}
                  partidaStock={partidaStocks[row.process_id || `${row.source}:${row.id}`]}
                />
              ) : (
                renderExpandedDetail(row)
              )}
            </td>
          </tr>
        )}
      </Fragment>
    );
  };

  return (
    <div className="mx-auto w-full max-w-screen-2xl p-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <h1 className="text-2xl font-bold">Bejerman</h1>
          <p className="text-sm text-gray-600">Remitos, operaciones de stock y cola de sincronización.</p>
        </div>
        <button
          type="button"
          className="inline-flex h-10 items-center gap-2 rounded border border-gray-300 px-3 text-sm hover:bg-gray-50 disabled:opacity-60"
          onClick={() => {
            load();
            loadRemitos();
          }}
          disabled={loading || remitoLoading}
        >
          <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
          Actualizar
        </button>
      </div>

      <BejermanPdfQueuePanel canManage={canManage} />

      <PdfOutputSettingsPanel
        settings={pdfSettings}
        form={pdfSettingsForm}
        selectedCompanyKey={selectedPdfCompanyKey}
        canManage={canManage}
        loading={pdfSettingsLoading}
        saving={pdfSettingsSaving}
        error={pdfSettingsError}
        message={pdfSettingsMessage}
        onSelectCompany={setSelectedPdfCompanyKey}
        onChange={updatePdfSetting}
        onReload={loadPdfSettings}
        onSave={savePdfSettings}
      />

      <section className="mt-4">
        <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">Procesos en Bejerman</h2>
            <p className="text-sm text-gray-600">Remitos y movimientos de stock enviados a Bejerman.</p>
          </div>
          <button
            type="button"
            className="inline-flex h-9 items-center justify-center gap-2 rounded border border-gray-300 px-3 text-sm hover:bg-gray-50 disabled:opacity-60"
            onClick={() => {
              load();
              loadRemitos();
            }}
            disabled={processLoading}
          >
            <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
            Actualizar procesos
          </button>
        </div>

        <div className="mt-3 grid gap-2 sm:grid-cols-3 lg:grid-cols-7">
          {PROCESS_STATUSES.map((status) => (
            <button
              key={status}
              type="button"
              onClick={() => updateFilter("status", filters.status === status ? "" : status)}
              className={`rounded border px-3 py-2 text-left text-sm ${activeStatuses.includes(status) ? "border-gray-900 bg-gray-50" : "border-gray-200 bg-white hover:bg-gray-50"}`}
            >
              <div className="text-xs text-gray-500">{STATUS_LABELS[status]}</div>
              <div className="text-xl font-semibold">{Number(processCounters?.[status] || 0)}</div>
            </button>
          ))}
          <div className="rounded border border-gray-200 px-3 py-2 text-sm">
            <div className="text-xs text-gray-500">Total filtrado</div>
            <div className="text-xl font-semibold">{processTotal}</div>
          </div>
        </div>

        <div className="mt-3 rounded border border-gray-200 bg-white p-3">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            <select
              className="h-10 min-w-0 rounded border border-gray-300 px-2 text-sm"
              value={filters.process_type}
              onChange={(e) => updateFilter("process_type", e.target.value)}
            >
              {Object.entries(PROCESS_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
            <select
              className="h-10 min-w-0 rounded border border-gray-300 px-2 text-sm"
              value={filters.status}
              onChange={(e) => updateFilter("status", e.target.value)}
            >
              <option value="">Todos los estados ({allProcessCount})</option>
              <optgroup label="Agrupados">
                {STATUS_GROUPS.map((group) => (
                  <option key={group.value} value={group.value}>
                    {group.label} ({sumStatusCounters(processCounters, group.statuses)})
                  </option>
                ))}
              </optgroup>
              <optgroup label="Un estado">
                {PROCESS_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {STATUS_LABELS[status]} ({Number(processCounters?.[status] || 0)})
                  </option>
                ))}
              </optgroup>
            </select>
            {filters.process_type === "remito" ? (
              <select
                className="h-10 min-w-0 rounded border border-gray-300 px-2 text-sm"
                value={filters.source}
                onChange={(e) => updateFilter("source", e.target.value)}
              >
                <option value="">Orígenes de remito</option>
                {Object.entries(REMITO_SOURCE_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            ) : filters.process_type === "stock" ? (
              <select
                className="h-10 min-w-0 rounded border border-gray-300 px-2 text-sm"
                value={filters.sync_type}
                onChange={(e) => updateFilter("sync_type", e.target.value)}
              >
                <option value="">Operaciones de stock</option>
                {Object.entries(TYPE_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            ) : (
              <select className="h-10 min-w-0 rounded border border-gray-300 px-2 text-sm text-gray-500" value="" disabled>
                <option value="">Subtipo</option>
              </select>
            )}
            <select
              className="h-10 min-w-0 rounded border border-gray-300 px-2 text-sm"
              value={filters.company_key}
              onChange={(e) => updateFilter("company_key", e.target.value)}
            >
              <option value="">Empresas</option>
              {companyOptions.map((company) => (
                <option key={company.key} value={company.key}>{company.label}</option>
              ))}
            </select>
          </div>
          <div className="mt-2 grid gap-2 lg:grid-cols-[minmax(260px,1fr)_minmax(150px,200px)_minmax(150px,180px)_auto]">
            <input
              className="h-10 min-w-0 rounded border border-gray-300 px-3 text-sm"
              value={filters.q}
              onChange={(e) => updateFilter("q", e.target.value)}
              placeholder="Buscar por OS, remito, orden, serie, cliente o error"
            />
            <input
              className="h-10 min-w-0 rounded border border-gray-300 px-3 text-sm"
              value={filters.cliente}
              onChange={(e) => updateFilter("cliente", e.target.value)}
              placeholder="Cliente"
            />
            <input
              className="h-10 min-w-0 rounded border border-gray-300 px-3 text-sm disabled:bg-gray-50"
              value={filters.articulo}
              onChange={(e) => updateFilter("articulo", e.target.value)}
              placeholder="Artículo"
              disabled={filters.process_type === "remito"}
            />
            <button
              type="button"
              className="inline-flex h-10 w-full items-center justify-center gap-2 rounded bg-gray-900 px-4 text-sm text-white hover:bg-gray-800 disabled:opacity-60 lg:w-auto"
              onClick={() => {
                load();
                loadRemitos();
              }}
              disabled={processLoading}
            >
              <Search className="h-4 w-4" />
              Filtrar
            </button>
          </div>
          <label className="mt-2 flex items-center gap-2 text-sm text-gray-700">
            <input
              type="checkbox"
              checked={filters.history}
              onChange={(e) => updateFilter("history", e.target.checked)}
            />
            Ver histórico (incluir procesos exitosos de más de 7 días y fallidos de órdenes ya cerradas)
          </label>
        </div>

        {filters.process_type !== "remito" && err && <div className="mt-3 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">{err}</div>}
        {filters.process_type !== "stock" && remitoErr && <div className="mt-3 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">{remitoErr}</div>}
        {msg && <div className="mt-3 rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}

        <div
          onPointerEnter={handleQueuePointerEnter}
          onPointerLeave={handleQueuePointerLeave}
          onFocusCapture={pauseAutoRefresh}
          onBlurCapture={handleQueueBlur}
        >
          <MobileSortControl
            sort={processSort}
            onSortChange={setProcessSort}
            options={PROCESS_SORT_OPTIONS}
            className="mt-4"
          />
          <MobileDataList className="mt-4">
            {processLoading && processRows.length === 0 && (
              <MobileDataCard className="text-center text-gray-500">Cargando procesos...</MobileDataCard>
            )}
            {!processLoading && processRows.length === 0 && (
              <MobileDataCard className="text-center text-gray-500">Sin procesos.</MobileDataCard>
            )}
            {displayProcessRows.map(renderProcessMobileCard)}
          </MobileDataList>

          <DesktopTableWrap className="mt-4 rounded border border-gray-200 bg-white">
            <table className="w-full table-fixed text-sm">
              <thead className="bg-gray-50 text-left text-xs uppercase text-gray-500">
                <tr>
                  <th className="w-10 px-2 py-2"></th>
                  <SortableTh field="estado_tipo" sort={processSort} onSortChange={setProcessSort} className="w-[170px] px-3 py-2">Estado / Tipo</SortableTh>
                  <SortableTh field="documento" sort={processSort} onSortChange={setProcessSort} className="w-[24%] px-3 py-2">Documento / OS</SortableTh>
                  <SortableTh field="referencia" sort={processSort} onSortChange={setProcessSort} className="w-[26%] px-3 py-2">Referencia</SortableTh>
                  <SortableTh field="seguimiento" sort={processSort} onSortChange={setProcessSort} className="px-3 py-2">Seguimiento</SortableTh>
                  <th className="w-[130px] px-3 py-2 text-right">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {processLoading && processRows.length === 0 && (
                  <tr>
                    <td colSpan={6} className="p-4 text-center text-gray-500">Cargando procesos...</td>
                  </tr>
                )}
                {!processLoading && processRows.length === 0 && (
                  <tr>
                    <td colSpan={6} className="p-4 text-center text-gray-500">Sin procesos.</td>
                  </tr>
                )}
                {displayProcessRows.map(renderProcessDesktopRow)}
              </tbody>
            </table>
          </DesktopTableWrap>
        </div>
      </section>


      <BejermanEditModal
        modal={editModal}
        onClose={() => setEditModal((prev) => (prev?.saving ? prev : null))}
        onChangeDevice={updateEditDevice}
        onChangeArticle={updateEditArticle}
        onChangeSearch={updateModalSearch}
        onSearch={searchModalArticles}
        onSelectCandidate={selectModalCandidate}
        onSave={saveEditModal}
      />
      <RemitoReviewResolveModal
        target={resolveTarget}
        onClose={() => setResolveTarget(null)}
        onSubmit={(row, payload) => retryRemito(row, "resolve", payload)}
      />
    </div>
  );
}
