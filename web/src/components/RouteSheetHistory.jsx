import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { getRouteSheetHistory, getRouteStopHistory } from "../lib/api";
import { formatDateOnly } from "../lib/ui-helpers";

const PAGE_SIZE = 25;
const EMPTY_FILTERS = { dateFrom: "", dateTo: "", status: "", q: "" };

const STATUS_LABELS = {
  pendiente: "Pendiente",
  completado: "Completada",
  pospuesto: "Reprogramada",
  cancelado: "Cancelada",
};

const STATUS_CLASSES = {
  pendiente: "border-amber-200 bg-amber-50 text-amber-900",
  completado: "border-emerald-200 bg-emerald-50 text-emerald-900",
  pospuesto: "border-sky-200 bg-sky-50 text-sky-900",
  cancelado: "border-gray-200 bg-gray-100 text-gray-700",
};

const EVENT_LABELS = {
  route_stop_created: "Parada agendada",
  route_stop_updated: "Parada editada",
  route_stop_postponed: "Parada reprogramada",
  route_stop_completed: "Parada completada",
  route_stop_delivery_order_delivered: "Entrega registrada en la orden",
  route_stop_cancelled: "Parada cancelada",
  route_stop_reordered: "Posición en la ruta actualizada",
};

const MOVEMENT_DATE_FORMAT = new Intl.DateTimeFormat("es-AR", {
  dateStyle: "short",
  timeStyle: "short",
  timeZone: "America/Argentina/Buenos_Aires",
});

const inputClass = "mt-1 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900";
const buttonClass = "inline-flex items-center justify-center gap-2 rounded-md border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50";

function MovementTime({ value }) {
  if (!value) return "Sin fecha registrada";
  return <time dateTime={value}>{MOVEMENT_DATE_FORMAT.format(new Date(value))}</time>;
}

function actorLabel(name, userId) {
  if (name) return name;
  return userId ? `Usuario #${userId}` : "Sin usuario registrado";
}

function StatusLabels({ stop }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      <span className={`rounded-full border px-2 py-0.5 text-xs font-medium ${STATUS_CLASSES[stop.status] || STATUS_CLASSES.pendiente}`}>
        {STATUS_LABELS[stop.status] || stop.status}
      </span>
      {stop.postponedAt && stop.status !== "pospuesto" && (
        <span className="rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 text-xs font-medium text-sky-900">
          Reprogramada
        </span>
      )}
    </div>
  );
}

function StopOutcome({ stop }) {
  if (stop.status === "completado") {
    return (
      <p className="text-sm text-gray-600">
        <MovementTime value={stop.completedAt} />
        <span className="block">{actorLabel(stop.completedByName, stop.completedByUserId)}</span>
      </p>
    );
  }
  if (stop.status === "cancelado") {
    return (
      <p className="text-sm text-gray-600">
        <MovementTime value={stop.cancelledAt} />
        <span className="block">{actorLabel(stop.cancelledByName, stop.cancelledByUserId)}</span>
      </p>
    );
  }
  return null;
}

function StopSummary({ stop }) {
  const orderNumber = stop.deliveryOrder?.sourceReference || stop.deliveryOrder?.orderNumber;
  const remitoNumber = stop.deliveryOrder?.remitoNumber;
  return (
    <div className="min-w-0 break-words">
      <p className="font-semibold text-gray-900">{stop.placeName || stop.deliveryOrder?.customerName || "Sin lugar"}</p>
      {stop.task && <p className="mt-1 whitespace-pre-wrap text-sm text-gray-700">{stop.task}</p>}
      {stop.address && <p className="mt-1 text-sm text-gray-500">{stop.address}</p>}
      {(orderNumber || remitoNumber) && (
        <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-sm font-medium text-indigo-700">
          {orderNumber && <span>{orderNumber}</span>}
          {remitoNumber && <span>Remito {remitoNumber}</span>}
        </div>
      )}
    </div>
  );
}

function HistoryStop({ stop, onOpen }) {
  return (
    <li className="grid gap-3 px-4 py-3 sm:grid-cols-[minmax(0,1.8fr)_minmax(7rem,1fr)_minmax(0,1.2fr)_auto] sm:items-start">
      <StopSummary stop={stop} />
      <div>
        <p className="text-xs font-medium text-gray-500">Programada</p>
        <time dateTime={stop.routeDate} className="text-sm text-gray-900">{formatDateOnly(stop.routeDate)}</time>
      </div>
      <div className="space-y-1">
        <StatusLabels stop={stop} />
        <StopOutcome stop={stop} />
      </div>
      <button
        type="button"
        className={`${buttonClass} justify-self-start`}
        onClick={() => onOpen(stop.id)}
        aria-label={`Ver detalle de ${stop.placeName || stop.deliveryOrder?.customerName || "la parada"}`}
      >
        Ver detalle
      </button>
    </li>
  );
}

function HistoryDetail({ stop, events }) {
  return (
    <div className="space-y-4">
      <div className="grid gap-3 rounded-md border border-gray-200 bg-white p-4 sm:grid-cols-[minmax(0,2fr)_1fr_1fr]">
        <StopSummary stop={stop} />
        <div>
          <p className="text-xs font-medium text-gray-500">Programada</p>
          <time dateTime={stop.routeDate} className="text-sm text-gray-900">{formatDateOnly(stop.routeDate)}</time>
        </div>
        <div className="space-y-1">
          <StatusLabels stop={stop} />
          <StopOutcome stop={stop} />
        </div>
      </div>
      <section aria-labelledby="route-history-events" className="overflow-hidden rounded-md border border-gray-200 bg-white">
        <h2 id="route-history-events" className="border-b border-gray-200 px-4 py-3 font-semibold text-gray-900">Movimientos</h2>
        {events.length ? (
          <ol className="divide-y divide-gray-100">
            {events.map((event) => (
              <li key={event.id} className="px-4 py-3">
                <p className="text-sm font-medium text-gray-900">{EVENT_LABELS[event.eventType] || "Movimiento registrado"}</p>
                <p className="mt-0.5 text-sm text-gray-600">
                  <MovementTime value={event.createdAt} /> · {actorLabel(event.actorName, event.actorUserId)}
                </p>
                {event.metadata?.fromRouteDate && event.metadata?.toRouteDate && (
                  <p className="mt-1 text-sm text-gray-800">
                    Del {formatDateOnly(event.metadata.fromRouteDate)} al {formatDateOnly(event.metadata.toRouteDate)}
                  </p>
                )}
                {event.note && <p className="mt-1 whitespace-pre-wrap break-words text-sm text-gray-700">{event.note}</p>}
              </li>
            ))}
          </ol>
        ) : (
          <p className="px-4 py-5 text-sm text-gray-500">No hay movimientos registrados para esta parada.</p>
        )}
      </section>
    </div>
  );
}

export default function RouteSheetHistory({ onBack }) {
  const [draft, setDraft] = useState(EMPTY_FILTERS);
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [list, setList] = useState({ loading: true });
  const [stopId, setStopId] = useState("");
  const [detail, setDetail] = useState({ loading: true });
  const heading = useRef(null);

  useEffect(() => {
    let active = true;
    setList({ loading: true });
    getRouteSheetHistory({ ...filters, page, pageSize: PAGE_SIZE })
      .then((data) => {
        if (active) setList({ data });
      })
      .catch((error) => {
        if (active) setList({ error: error?.message || "No se pudo cargar el historial de Hoja de ruta." });
      });
    return () => { active = false; };
  }, [filters, page]);

  useEffect(() => {
    if (!stopId) return;
    let active = true;
    setDetail({ loading: true });
    getRouteStopHistory(stopId)
      .then((data) => {
        if (active) setDetail({ data });
      })
      .catch((error) => {
        if (active) setDetail({ error: error?.message || "No se pudo cargar el detalle de la parada." });
      });
    return () => { active = false; };
  }, [stopId]);

  useEffect(() => {
    heading.current?.focus();
  }, [stopId]);

  const updateDraft = (name) => (event) => {
    setDraft((current) => ({ ...current, [name]: event.target.value }));
  };

  const submitFilters = (event) => {
    event.preventDefault();
    setPage(1);
    setFilters({ ...draft, q: draft.q.trim() });
  };

  const resetFilters = () => {
    setDraft(EMPTY_FILTERS);
    setPage(1);
    setFilters(EMPTY_FILTERS);
  };

  const openDetail = (id) => {
    setDetail({ loading: true });
    setStopId(id);
  };

  const result = stopId ? detail : list;
  const items = list.data?.items || [];
  const currentPage = list.data?.page || page;
  const total = list.data?.total || 0;
  const pageCount = Math.max(1, Math.ceil(total / (list.data?.pageSize || PAGE_SIZE)));

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-4 px-3 py-4 md:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 ref={heading} tabIndex={-1} className="text-xl font-semibold text-gray-900 outline-none">
          {stopId ? "Detalle de la parada" : "Historial de Hoja de ruta"}
        </h1>
        <button type="button" className={buttonClass} onClick={stopId ? () => setStopId("") : onBack}>
          <ArrowLeft size={16} aria-hidden="true" />
          {stopId ? "Volver al historial" : "Volver a la agenda"}
        </button>
      </div>

      {!stopId && (
        <form onSubmit={submitFilters} className="grid gap-3 rounded-md border border-gray-200 bg-white p-4 md:grid-cols-2 xl:grid-cols-[auto_1fr_1fr_auto] xl:items-end">
          <fieldset>
            <legend className="text-sm font-medium text-gray-900">Fecha programada</legend>
            <div className="grid grid-cols-2 gap-2">
              <label className="text-xs text-gray-600">
                Desde
                <input className={inputClass} type="date" value={draft.dateFrom} max={draft.dateTo || undefined} onChange={updateDraft("dateFrom")} />
              </label>
              <label className="text-xs text-gray-600">
                Hasta
                <input className={inputClass} type="date" value={draft.dateTo} min={draft.dateFrom || undefined} onChange={updateDraft("dateTo")} />
              </label>
            </div>
          </fieldset>
          <label className="self-end text-sm font-medium text-gray-900">
            Estado
            <select className={inputClass} value={draft.status} onChange={updateDraft("status")}>
              <option value="">Todos</option>
              <option value="pendiente">Pendientes</option>
              <option value="completado">Completadas</option>
              <option value="cancelado">Canceladas</option>
              <option value="reprogramada">Reprogramadas</option>
            </select>
          </label>
          <label className="self-end text-sm font-medium text-gray-900">
            Buscar paradas
            <input className={inputClass} type="search" value={draft.q} onChange={updateDraft("q")} placeholder="Cliente, tarea, dirección, orden o remito" />
          </label>
          <div className="flex flex-wrap items-center gap-2 self-end">
            <button type="submit" className="inline-flex items-center justify-center gap-2 rounded-md bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-700">
              <Search size={16} aria-hidden="true" />
              Buscar
            </button>
            <button type="button" className={buttonClass} onClick={resetFilters}>Limpiar filtros</button>
          </div>
        </form>
      )}

      {result.error && <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{result.error}</div>}
      {result.loading && <p role="status" className="rounded-md border border-gray-200 bg-white p-4 text-sm text-gray-600">Cargando…</p>}

      {stopId && detail.data && <HistoryDetail stop={detail.data.stop} events={detail.data.events || []} />}

      {!stopId && list.data && (
        <section aria-label="Resultados del historial" className="overflow-hidden rounded-md border border-gray-200 bg-white">
          <p aria-live="polite" className="border-b border-gray-200 px-4 py-3 text-sm font-medium text-gray-700">
            {total} {total === 1 ? "parada" : "paradas"}
          </p>
          {items.length ? (
            <ul className="divide-y divide-gray-100">
              {items.map((stop) => <HistoryStop key={stop.id} stop={stop} onOpen={openDetail} />)}
            </ul>
          ) : (
            <p className="px-4 py-5 text-sm text-gray-500">No se encontraron paradas con esos filtros.</p>
          )}
          {pageCount > 1 && (
            <nav aria-label="Paginación del historial" className="flex flex-wrap items-center justify-between gap-2 border-t border-gray-200 px-4 py-3">
              <button type="button" className={buttonClass} onClick={() => setPage(currentPage - 1)} disabled={currentPage <= 1}>
                <ChevronLeft size={16} aria-hidden="true" />
                Anterior
              </button>
              <span className="text-sm text-gray-700">Página {currentPage} de {pageCount}</span>
              <button type="button" className={buttonClass} onClick={() => setPage(currentPage + 1)} disabled={currentPage >= pageCount}>
                Siguiente
                <ChevronRight size={16} aria-hidden="true" />
              </button>
            </nav>
          )}
        </section>
      )}
    </div>
  );
}
