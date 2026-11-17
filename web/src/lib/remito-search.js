export const REMITO_PAGE_SIZE = 25;

function localDate(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

export function remitoDateRange(period, today = new Date()) {
  if (period === "all" || period === "custom") return { dateFrom: "", dateTo: "" };
  const from = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  if (period === "year") from.setMonth(0, 1);
  else from.setDate(from.getDate() - (period === "90" ? 89 : 29));
  return { dateFrom: localDate(from), dateTo: localDate(today) };
}

export function initialRemitoFilters() {
  return {
    companyKey: "SEPID", search: "", customerCode: "", remitoType: "", operationType: "",
    period: "30", ...remitoDateRange("30"),
  };
}

export function updateRemitoFilters(current, patch) {
  const next = { ...current, ...patch };
  // La primera búsqueda amplía el período para encontrar también remitos antiguos.
  if (patch.search?.trim() && !current.search.trim() && current.period !== "custom") {
    next.period = "all";
    Object.assign(next, remitoDateRange("all"));
  }
  if (patch.period && patch.period !== "custom") Object.assign(next, remitoDateRange(patch.period));
  return next;
}

export function remitoQueryParams({ filters, page = 1, sort = "-fecha", refresh = false }) {
  const { period, ...params } = filters;
  return {
    ...params, search: params.search.trim(), customerCode: params.customerCode.trim(),
    dateScope: period === "all" || period === "custom" ? "all" : undefined,
    page, pageSize: REMITO_PAGE_SIZE, sort, cache: 1, refresh: refresh ? 1 : undefined,
  };
}

export function remitoFilterError(filters) {
  if (filters.dateFrom && filters.dateTo && filters.dateFrom > filters.dateTo) {
    return "La fecha desde no puede ser posterior a la fecha hasta.";
  }
  // Sin fechas ni búsqueda habría que bajar de Bejerman todos los remitos de la historia:
  // tarda más de lo que el servidor espera y la consulta termina cortada.
  const unbounded = (filters.period === "all" || filters.period === "custom") && !filters.dateFrom && !filters.dateTo;
  if (unbounded && !filters.search?.trim() && !filters.customerCode?.trim()) {
    return "Para consultar todo el historial, escribí un número de remito o un cliente.";
  }
  return "";
}
