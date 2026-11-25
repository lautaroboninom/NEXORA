import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronLeft, ChevronRight, FileSearch, FileText, Loader2, RefreshCw, Search, SlidersHorizontal, X } from "lucide-react";
import { getBillingRemitos } from "../lib/api";
import { formatOrderMoney } from "../lib/delivery-orders";
import { remitoDocumentNumber } from "../lib/remitos";
import { initialRemitoFilters, remitoFilterError, remitoQueryParams, updateRemitoFilters } from "../lib/remito-search";
import useQueryState from "../hooks/useQueryState";
import { DesktopTableWrap, MobileDataCard, MobileDataField, MobileDataList } from "./Responsive.jsx";
import { MobileSortControl, SortableTh } from "./TableSortControls.jsx";

const COMPANIES = [{ value: "SEPID", label: "SEPID SA" }, { value: "MGBIO", label: "MG BIO" }, { value: "TEST", label: "Empresa de prueba" }];
const TYPES = [
  ["RT", "Venta"], ["RTA", "Alquiler"], ["RTN", "Demo"], ["RSS", "Servicio técnico"],
  ["RIS", "Ingreso servicio"], ["RDA", "Retorno alquiler"], ["RDN", "Retorno demo o equipo propio"],
];
const OPERATIONS = [["MC", "Mercadería"], ["REP", "Reparación"], ["ALQ", "Alquiler"], ["DEMO", "Demostración"], ["BUSO", "Venta bien de uso"], ["FAB", "Fabricación"]];
const PERIODS = [["30", "Últimos 30 días"], ["90", "Últimos 90 días"], ["year", "Este año"], ["all", "Todo el historial"], ["custom", "Elegir fechas"]];
const SORT_OPTIONS = [{ value: "numero", label: "Remito" }, { value: "fecha", label: "Fecha" }, { value: "cliente", label: "Cliente" }, { value: "tipo", label: "Tipo" }, { value: "operacion", label: "Operación" }, { value: "total", label: "Total" }];
const EMPTY = { items: [], pagination: { page: 1, total: 0, totalPages: 1 } };
const controlClass = "h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100";

function valueOf(item, keys) {
  for (const key of keys) if (item?.[key] !== undefined && item?.[key] !== null && item?.[key] !== "") return item[key];
  return "";
}

function operationLabel(item) {
  const code = valueOf(item, ["operationCode", "tipoOperacion"]);
  const label = valueOf(item, ["operationLabel", "origin"]);
  return code && label && !String(label).startsWith(code) ? `${code} · ${label}` : label || code || "—";
}

function displayDate(item) {
  const raw = String(valueOf(item, ["date", "issueDate"]));
  const match = raw.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : raw || "—";
}

function EmptyResults({ error, onReset }) {
  return <div className="flex flex-col items-center gap-2 px-4 py-12 text-center">
    <FileSearch className="mb-1 h-9 w-9 text-slate-300" aria-hidden="true" />
    <p className="font-medium text-slate-800">{error ? "No se pudo completar la consulta" : "No encontramos remitos con estos filtros"}</p>
    <p className="max-w-md text-sm text-slate-500">{error ? "Podés volver a consultar con el botón Actualizar." : "Revisá la empresa, ampliá el período o probá con una parte del número o del nombre del cliente."}</p>
    {!error && <button type="button" onClick={onReset} className="mt-1 text-sm font-medium text-blue-700 hover:underline">Limpiar búsqueda y filtros</button>}
  </div>;
}

export default function RemitosBrowser({ onOpenPdf, loadingPdfId, pdfError = "", onQueryChange }) {
  const [filters, setFilters] = useState(initialRemitoFilters);
  const [sort, setSort] = useQueryState("sort_remitos", "-fecha");
  const [query, setQuery] = useState(() => ({ filters, page: 1, refresh: false, revision: 0 }));
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [data, setData] = useState(EMPTY);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [slow, setSlow] = useState(false);
  const requestRef = useRef(null);
  const validationError = remitoFilterError(filters);
  const waiting = query.filters !== filters;
  const busy = loading || waiting || Boolean(validationError);

  function applyFilters(refresh = false) {
    if (remitoFilterError(filters)) return;
    onQueryChange?.();
    setQuery((current) => ({ filters, page: 1, refresh, revision: current.revision + 1 }));
  }

  function changeFilters(patch) {
    requestRef.current?.abort();
    setLoading(false);
    setSlow(false);
    setFilters((current) => updateRemitoFilters(current, patch));
  }

  function resetFilters() {
    requestRef.current?.abort();
    // Conservar la empresa elegida evita una consulta accidental en otra empresa.
    const next = { ...initialRemitoFilters(), companyKey: filters.companyKey };
    setFilters(next);
    onQueryChange?.();
    setQuery((current) => ({ filters: next, page: 1, refresh: false, revision: current.revision + 1 }));
    setAdvancedOpen(false);
  }

  useEffect(() => {
    const controller = new AbortController();
    requestRef.current = controller;
    let active = true;
    setLoading(true);
    setSlow(false);
    setError("");
    const slowTimer = setTimeout(() => { if (active) setSlow(true); }, 5000);
    getBillingRemitos(remitoQueryParams({ ...query, sort }), { signal: controller.signal })
      .then((result) => {
        if (!active || controller.signal.aborted) return;
        setData({ ...result, items: Array.isArray(result?.items) ? result.items : [], pagination: result?.pagination || EMPTY.pagination });
      })
      .catch((err) => {
        if (!active || controller.signal.aborted) return;
        setError(err?.message || "No se pudieron consultar los remitos.");
        setData(EMPTY);
      })
      .finally(() => {
        if (!active || controller.signal.aborted) return;
        clearTimeout(slowTimer);
        setLoading(false);
        setSlow(false);
      });
    return () => { active = false; controller.abort(); clearTimeout(slowTimer); };
  }, [query, sort]);

  const pagination = data.pagination;
  const page = pagination.page || 1;
  const total = pagination.total || 0;
  const pages = pagination.totalPages || 1;
  const advancedCount = [filters.customerCode, filters.remitoType, filters.operationType].filter(Boolean).length;
  const hasFilters = Boolean(filters.search || advancedCount || filters.period !== "30");
  const first = (page - 1) * 25 + 1;
  const last = first + data.items.length - 1;

  function changeSort(value) {
    // Cambiar orden y página en un mismo render genera una sola consulta.
    if (validationError) return;
    onQueryChange?.();
    setSort(value);
    setQuery((current) => ({ ...current, filters, page: 1, refresh: false }));
  }

  function goToPage(nextPage) {
    if (busy || nextPage < 1 || nextPage > pages) return;
    setQuery((current) => ({ ...current, page: nextPage, refresh: false }));
  }

  function pdfButton(item) {
    const id = valueOf(item, ["documentId", "id"]);
    if (!id) return null;
    const isLoading = loadingPdfId === id;
    return <button type="button" onClick={() => onOpenPdf(item, query.filters.companyKey)} disabled={Boolean(loadingPdfId) || busy}
      aria-label={`Abrir PDF de ${remitoDocumentNumber(item)}`}
      className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 disabled:opacity-40">
      {isLoading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <FileText className="h-4 w-4" aria-hidden="true" />}
      {isLoading ? "Preparando…" : "Ver PDF"}
    </button>;
  }

  const status = validationError || (waiting ? "Presioná Enter o Buscar para aplicar la búsqueda y los filtros." : loading ? (slow ? "Bejerman está demorando. Podés cambiar la búsqueda mientras esperamos." : "Buscando remitos…") : error ? "La consulta no se completó." : `${total} ${total === 1 ? "remito encontrado" : "remitos encontrados"}`);

  return <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm" aria-label="Consulta de remitos">
    <form onSubmit={(event) => { event.preventDefault(); applyFilters(); }} className="space-y-4 p-4 sm:p-5">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-[minmax(0,1fr)_180px_180px_auto] xl:items-end">
        <div className="text-sm font-medium text-slate-700 sm:col-span-2 xl:col-span-1">
          <label htmlFor="remito-search">Buscar remito o cliente</label>
          <div className="relative mt-1.5">
            <Search className="pointer-events-none absolute left-3 top-3 h-5 w-5 text-slate-400" aria-hidden="true" />
            <input id="remito-search" type="search" value={filters.search} onChange={(event) => changeFilters({ search: event.target.value })}
              className={`${controlClass} h-12 pl-10 pr-10 text-base`} placeholder="Número de remito, nombre o código del cliente" autoComplete="off" aria-describedby="remito-search-help" />
            {filters.search && <button type="button" onClick={() => changeFilters({ search: "" })} aria-label="Limpiar búsqueda" className="absolute right-1 top-1 flex h-10 w-8 items-center justify-center rounded text-slate-400 hover:text-slate-800"><X className="h-4 w-4" /></button>}
          </div>
        </div>
        <label className="block text-sm font-medium text-slate-700">Empresa
          <select className={`${controlClass} mt-1.5 h-12`} value={filters.companyKey} onChange={(event) => changeFilters({ companyKey: event.target.value })}>
            {COMPANIES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </select>
        </label>
        <label className="block text-sm font-medium text-slate-700">Período
          <select className={`${controlClass} mt-1.5 h-12`} value={filters.period} onChange={(event) => changeFilters({ period: event.target.value })}>
            {PERIODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <button type="submit" disabled={Boolean(validationError)} className="inline-flex h-12 items-center justify-center gap-2 rounded-lg bg-blue-600 px-5 text-sm font-semibold text-white hover:bg-blue-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:opacity-50 sm:col-span-2 xl:col-span-1"><Search className="h-4 w-4" aria-hidden="true" />Buscar</button>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <p id="remito-search-help" className="text-xs text-slate-500">Escribí el número del remito (4404 o RDA R 00001-00026518) o parte del nombre del cliente y presioná Enter. La búsqueda amplía el período a todo el historial, salvo que elijas fechas.</p>
        <button type="button" onClick={() => setAdvancedOpen((open) => !open)} aria-expanded={advancedOpen} aria-controls="remito-advanced-filters"
          className="inline-flex items-center gap-2 rounded-md px-1 py-1 text-sm font-medium text-slate-600 hover:text-blue-700">
          <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />Más filtros{advancedCount > 0 && <span className="rounded-full bg-blue-100 px-1.5 text-xs text-blue-800">{advancedCount}</span>}<ChevronDown className={`h-4 w-4 transition-transform ${advancedOpen ? "rotate-180" : ""}`} aria-hidden="true" />
        </button>
      </div>
      {(advancedOpen || filters.period === "custom") && <div id="remito-advanced-filters" className="grid gap-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-2 xl:grid-cols-5">
        {advancedOpen && <>
          <label className="text-xs font-medium text-slate-600">Código de cliente<input value={filters.customerCode} onChange={(event) => changeFilters({ customerCode: event.target.value })} className={`${controlClass} mt-1`} placeholder="Código exacto en Bejerman" autoComplete="off" /></label>
          <label className="text-xs font-medium text-slate-600">Tipo de remito<select value={filters.remitoType} onChange={(event) => changeFilters({ remitoType: event.target.value })} className={`${controlClass} mt-1`}><option value="">Todos los tipos</option>{TYPES.map(([value, label]) => <option key={value} value={value}>{value} · {label}</option>)}</select></label>
          <label className="text-xs font-medium text-slate-600">Operación<select value={filters.operationType} onChange={(event) => changeFilters({ operationType: event.target.value })} className={`${controlClass} mt-1`}><option value="">Todas las operaciones</option>{OPERATIONS.map(([value, label]) => <option key={value} value={value}>{value} · {label}</option>)}</select></label>
        </>}
        <label className="text-xs font-medium text-slate-600">Desde<input type="date" value={filters.dateFrom} onChange={(event) => changeFilters({ period: "custom", dateTo: filters.dateTo, dateFrom: event.target.value })} className={`${controlClass} mt-1`} /></label>
        <label className="text-xs font-medium text-slate-600">Hasta<input type="date" value={filters.dateTo} onChange={(event) => changeFilters({ period: "custom", dateFrom: filters.dateFrom, dateTo: event.target.value })} className={`${controlClass} mt-1`} /></label>
      </div>}
      {hasFilters && <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600" aria-label="Filtros activos">
        {filters.search.trim() && <span className="max-w-full break-words rounded-md bg-blue-50 px-2 py-1 text-blue-800">Búsqueda: {filters.search.trim()}</span>}
        {filters.customerCode && <span className="rounded-md bg-slate-100 px-2 py-1">Cliente: {filters.customerCode}</span>}
        {filters.remitoType && <span className="rounded-md bg-slate-100 px-2 py-1">Tipo: {filters.remitoType}</span>}
        {filters.operationType && <span className="rounded-md bg-slate-100 px-2 py-1">Operación: {filters.operationType}</span>}
        <span className="rounded-md bg-slate-100 px-2 py-1">{filters.period === "custom" ? `${filters.dateFrom || "Sin inicio"} → ${filters.dateTo || "Sin fin"}` : PERIODS.find(([value]) => value === filters.period)?.[1]}</span>
        <button type="button" onClick={resetFilters} className="inline-flex items-center gap-1 px-1 py-1 font-medium text-blue-700 hover:underline"><X className="h-3 w-3" aria-hidden="true" />Limpiar filtros</button>
      </div>}
    </form>

    <div className="flex flex-wrap items-center justify-between gap-3 border-y border-slate-200 bg-slate-50/70 px-4 py-3 sm:px-5">
      <div role="status" aria-live="polite" className={`flex items-center gap-2 text-sm ${validationError ? "text-red-700" : "text-slate-600"}`}>
        {loading && !waiting && !validationError && <Loader2 className="h-4 w-4 shrink-0 animate-spin text-blue-600" aria-hidden="true" />}
        <span>{status}</span>
        {!busy && !error && data.queriedAt && <span className="hidden text-xs text-slate-400 sm:inline">· Actualizado {new Date(data.queriedAt).toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit" })}</span>}
      </div>
      <button type="button" onClick={() => applyFilters(true)} disabled={loading || Boolean(validationError)} className="inline-flex items-center gap-2 rounded-md px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-blue-700 disabled:opacity-40"><RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />Actualizar</button>
    </div>
    {(error || pdfError) && <p role="alert" className="border-b border-red-100 bg-red-50 px-5 py-3 text-sm text-red-700">{error || pdfError}</p>}
    {data.warning && <p role="status" className="border-b border-amber-100 bg-amber-50 px-5 py-3 text-sm text-amber-800">{data.warning}</p>}

    <div aria-busy={loading} className={busy && data.items.length ? "opacity-50" : ""}>
      <MobileSortControl sort={sort} onSortChange={changeSort} options={SORT_OPTIONS} className="px-4 pt-3" />
      <MobileDataList className="p-3">
        {data.items.map((item, index) => <MobileDataCard key={valueOf(item, ["documentId", "id"]) || index} className="space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-2"><span className="font-semibold text-slate-900">{remitoDocumentNumber(item)}</span><span className="text-xs text-slate-500">{displayDate(item)}</span></div>
          <div className="text-sm font-medium text-slate-800">{valueOf(item, ["customerName", "cliente", "razonSocial"]) || "Cliente sin nombre"}</div>
          <div className="grid grid-cols-2 gap-2"><MobileDataField label="Código" value={valueOf(item, ["bejermanCustomerCode", "customerCode"]) || "—"} /><MobileDataField label="Operación" value={operationLabel(item)} /></div>
          <div className="flex items-center justify-between gap-2"><span className="font-semibold text-slate-800">{formatOrderMoney(valueOf(item, ["totalAmount", "total", "importeTotal", "amount"]))}</span>{pdfButton(item)}</div>
        </MobileDataCard>)}
      </MobileDataList>
      <DesktopTableWrap className="rounded-none border-0">
        <table className="w-full text-sm"><thead><tr>
          <SortableTh field="numero" sort={sort} onSortChange={changeSort}>Remito</SortableTh>
          <SortableTh field="fecha" sort={sort} onSortChange={changeSort}>Fecha</SortableTh>
          <SortableTh field="cliente" sort={sort} onSortChange={changeSort}>Cliente</SortableTh>
          <SortableTh field="tipo" sort={sort} onSortChange={changeSort}>Tipo</SortableTh>
          <SortableTh field="operacion" sort={sort} onSortChange={changeSort}>Operación</SortableTh>
          <SortableTh field="total" sort={sort} onSortChange={changeSort} className="text-right">Total</SortableTh>
          <th className="w-28"><span className="sr-only">Acciones</span></th>
        </tr></thead><tbody>
          {data.items.map((item, index) => <tr key={valueOf(item, ["documentId", "id"]) || index}>
            <td className="whitespace-nowrap font-semibold text-slate-900">{remitoDocumentNumber(item)}</td>
            <td className="whitespace-nowrap text-slate-600">{displayDate(item)}</td>
            <td><div className="font-medium">{valueOf(item, ["customerName", "cliente", "razonSocial"]) || "Cliente sin nombre"}</div><div className="mt-0.5 text-xs text-slate-500">{valueOf(item, ["bejermanCustomerCode", "customerCode"]) || "Sin código"}</div></td>
            <td><span className="whitespace-nowrap rounded-md bg-slate-100 px-2 py-1 text-xs font-medium text-slate-600">{valueOf(item, ["type", "comprobanteTipo"]) || "—"}</span></td>
            <td className="text-slate-600">{operationLabel(item)}</td>
            <td className="whitespace-nowrap text-right tabular-nums">{formatOrderMoney(valueOf(item, ["totalAmount", "total", "importeTotal", "amount"]))}</td>
            <td className="text-right">{pdfButton(item)}</td>
          </tr>)}
        </tbody></table>
      </DesktopTableWrap>
      {!data.items.length && (loading ? <div className="space-y-3 p-5" aria-hidden="true">{[0, 1, 2, 3].map((key) => <div key={key} className="h-10 animate-pulse rounded bg-slate-100 motion-reduce:animate-none" />)}</div> : waiting || validationError ? <div className="px-5 py-12 text-center text-sm text-slate-500">Elegí los filtros y presioná Buscar para consultar los remitos.</div> : <EmptyResults error={error} onReset={resetFilters} />)}
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-4 py-3 text-xs text-slate-500 sm:px-5">
      <span>{busy && total ? "Se muestran los resultados de la consulta anterior" : total ? `${first}–${last} de ${total} remitos` : loading ? "Consultando Bejerman" : waiting ? "Búsqueda pendiente" : "Sin resultados"}</span>
      <div className="flex items-center gap-2"><span className="mr-1">Página {page} de {pages}</span>
        <button type="button" onClick={() => goToPage(page - 1)} disabled={busy || !pagination.hasPreviousPage} aria-label="Página anterior" className="inline-flex h-9 items-center gap-1 rounded-lg border border-slate-200 px-2 hover:bg-slate-50 disabled:opacity-40"><ChevronLeft className="h-4 w-4" aria-hidden="true" />Anterior</button>
        <button type="button" onClick={() => goToPage(page + 1)} disabled={busy || !pagination.hasNextPage} aria-label="Página siguiente" className="inline-flex h-9 items-center gap-1 rounded-lg border border-slate-200 px-2 hover:bg-slate-50 disabled:opacity-40">Siguiente<ChevronRight className="h-4 w-4" aria-hidden="true" /></button>
      </div>
    </div>
  </section>;
}
