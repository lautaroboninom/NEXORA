import test from "node:test";
import assert from "node:assert/strict";
import {
  initialRemitoFilters,
  remitoDateRange,
  remitoFilterError,
  remitoQueryParams,
  updateRemitoFilters,
} from "./remito-search.js";

test("los últimos 30 días incluyen hoy y atraviesan el cambio de año", () => {
  assert.deepEqual(remitoDateRange("30", new Date(2026, 0, 10, 23, 30)), {
    dateFrom: "2025-12-12", dateTo: "2026-01-10",
  });
});

test("los últimos 30 días cuentan correctamente febrero bisiesto", () => {
  assert.deepEqual(remitoDateRange("30", new Date(2024, 2, 1)), {
    dateFrom: "2024-02-01", dateTo: "2024-03-01",
  });
  assert.deepEqual(remitoDateRange("30", new Date(2025, 2, 1)), {
    dateFrom: "2025-01-31", dateTo: "2025-03-01",
  });
});

test("los últimos 90 días atraviesan meses y años sin usar días fijos por mes", () => {
  assert.deepEqual(remitoDateRange("90", new Date(2026, 0, 1)), {
    dateFrom: "2025-10-04", dateTo: "2026-01-01",
  });
});

test("el período anual comienza el primero de enero del año local", () => {
  assert.deepEqual(remitoDateRange("year", new Date(2026, 9, 27, 23, 50)), {
    dateFrom: "2026-01-01", dateTo: "2026-10-27",
  });
});

test("todo el historial no introduce límites de fecha", () => {
  assert.deepEqual(remitoDateRange("all"), { dateFrom: "", dateTo: "" });
});

test("empezar una búsqueda amplía el período sin modificar los filtros originales", () => {
  const current = {
    ...initialRemitoFilters(), period: "30", dateFrom: "2026-09-28", dateTo: "2026-10-27",
    companyKey: "MGBIO", remitoType: "RDA", operationType: "ALQ",
  };
  const next = updateRemitoFilters(current, { search: " RDA R 00001-00026518 " });
  assert.equal(next.period, "all");
  assert.equal(next.dateFrom, "");
  assert.equal(next.dateTo, "");
  assert.equal(next.companyKey, "MGBIO");
  assert.equal(next.remitoType, "RDA");
  assert.equal(next.operationType, "ALQ");
  assert.equal(current.period, "30");
  assert.equal(current.search, "");
});

test("los espacios solos no disparan una búsqueda de todo el historial", () => {
  const current = initialRemitoFilters();
  const next = updateRemitoFilters(current, { search: "   " });
  assert.equal(next.period, "30");
  assert.equal(next.dateFrom, current.dateFrom);
});

test("una búsqueda respeta las fechas personalizadas elegidas", () => {
  const current = { ...initialRemitoFilters(), period: "custom", dateFrom: "2025-01-01", dateTo: "2025-02-28" };
  const next = updateRemitoFilters(current, { search: "Sanatorio" });
  assert.equal(next.period, "custom");
  assert.equal(next.dateFrom, "2025-01-01");
  assert.equal(next.dateTo, "2025-02-28");
});

test("seguir escribiendo respeta un período cambiado después de iniciar la búsqueda", () => {
  const current = { ...initialRemitoFilters(), search: "San", period: "90", dateFrom: "2026-07-30", dateTo: "2026-10-27" };
  const next = updateRemitoFilters(current, { search: "Sanatorio" });
  assert.equal(next.period, "90");
  assert.equal(next.dateFrom, "2026-07-30");
});

test("editar una fecha y pasar a personalizado conserva ambos extremos", () => {
  const current = { ...initialRemitoFilters(), dateFrom: "2026-09-28", dateTo: "2026-10-27" };
  const next = updateRemitoFilters(current, { period: "custom", dateFrom: "2025-01-01", dateTo: current.dateTo });
  assert.equal(next.dateFrom, "2025-01-01");
  assert.equal(next.dateTo, "2026-10-27");
  const endChanged = updateRemitoFilters(next, { period: "custom", dateTo: "2025-12-31", dateFrom: next.dateFrom });
  assert.equal(endChanged.dateFrom, "2025-01-01");
  assert.equal(endChanged.dateTo, "2025-12-31");
});

test("los parámetros permiten buscar remitos antiguos sin un año implícito", () => {
  const filters = { ...initialRemitoFilters(), period: "all", search: "  RDA R 00001-00026518  ", customerCode: "  C001  ", dateFrom: "", dateTo: "" };
  const params = remitoQueryParams({ filters, page: 3, sort: "numero" });
  assert.equal(params.dateScope, "all");
  assert.equal(params.search, "RDA R 00001-00026518");
  assert.equal(params.customerCode, "C001");
  assert.equal(params.page, 3);
  assert.equal(params.pageSize, 25);
  assert.equal(params.sort, "numero");
  assert.equal(params.cache, 1);
  assert.equal(params.refresh, undefined);
  assert.equal("period" in params, false);
});

test("una fecha personalizada abierta no recibe el año actual del servidor", () => {
  const filters = { ...initialRemitoFilters(), period: "custom", dateFrom: "2023-01-01", dateTo: "" };
  const params = remitoQueryParams({ filters, refresh: true });
  assert.equal(params.dateScope, "all");
  assert.equal(params.dateFrom, "2023-01-01");
  assert.equal(params.dateTo, "");
  assert.equal(params.refresh, 1);
  assert.equal(params.sort, "-fecha");
});

test("las consultas recientes conservan sus fechas y no piden historial completo", () => {
  const filters = initialRemitoFilters();
  const params = remitoQueryParams({ filters });
  assert.equal(params.dateScope, undefined);
  assert.equal(params.dateFrom, filters.dateFrom);
  assert.equal(params.dateTo, filters.dateTo);
});

test("la validación rechaza extremos invertidos y permite un solo día o extremos abiertos", () => {
  assert.equal(remitoFilterError({ dateFrom: "2026-10-28", dateTo: "2026-10-27" }), "La fecha desde no puede ser posterior a la fecha hasta.");
  assert.equal(remitoFilterError({ dateFrom: "2026-10-27", dateTo: "2026-10-27" }), "");
  assert.equal(remitoFilterError({ dateFrom: "2026-10-27", dateTo: "" }), "");
  assert.equal(remitoFilterError({ dateFrom: "", dateTo: "2026-10-27" }), "");
});

test("todo el historial exige un número o un cliente para no bajar toda la historia", () => {
  const message = "Para consultar todo el historial, escribí un número de remito o un cliente.";
  const all = { ...initialRemitoFilters(), period: "all", dateFrom: "", dateTo: "" };
  assert.equal(remitoFilterError(all), message);
  assert.equal(remitoFilterError({ ...all, search: "   " }), message);
  assert.equal(remitoFilterError({ ...all, period: "custom" }), message);
  assert.equal(remitoFilterError({ ...all, search: "4404" }), "");
  assert.equal(remitoFilterError({ ...all, customerCode: "PANAS" }), "");
  assert.equal(remitoFilterError({ ...all, period: "custom", dateFrom: "2025-01-01" }), "");
  assert.equal(remitoFilterError(initialRemitoFilters()), "");
});
