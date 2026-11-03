import test from "node:test";
import assert from "node:assert/strict";
import { apiErrorMessage, errorTextFromData } from "./http-errors.js";

test("muestra el mensaje de una ValidationError sin el código HTTP ni el JSON", () => {
  assert.equal(
    apiErrorMessage(400, ["Completá el diagnóstico y agregá los trabajos o repuestos."], "application/json"),
    "Completá el diagnóstico y agregá los trabajos o repuestos.",
  );
});

test("usa el detail de la respuesta, venga como texto o como lista", () => {
  assert.equal(apiErrorMessage(409, { code: "conflict", detail: "La orden cambió." }), "La orden cambió.");
  assert.equal(apiErrorMessage(400, { detail: ["Falta el cliente."] }), "Falta el cliente.");
  assert.equal(apiErrorMessage(401, { code: "not_authenticated", detail: "Credenciales inválidas" }), "Credenciales inválidas");
});

test("une varios mensajes y nombra el campo cuando el mensaje no lo dice", () => {
  assert.equal(errorTextFromData(["Falta el cliente", "Falta el equipo."]), "Falta el cliente. Falta el equipo.");
  assert.equal(
    errorTextFromData({ nombre_repuesto: ["requerido"], periodicidad_valor: ["debe ser mayor a 0"] }),
    "Nombre repuesto: requerido. Periodicidad valor: debe ser mayor a 0",
  );
  assert.equal(
    errorTextFromData({ alias_interno: ["El alias interno ya existe en otro cliente."] }),
    "El alias interno ya existe en otro cliente.",
  );
  assert.equal(errorTextFromData({ non_field_errors: ["Los importes no coinciden."] }), "Los importes no coinciden.");
  assert.equal(
    errorTextFromData({ items: [{}, { cantidad: ["Debe ser mayor a 0."] }] }),
    "Items: Cantidad: Debe ser mayor a 0.",
  );
});

test("sin un mensaje legible, avisa según el código", () => {
  const serverError = "El servidor tuvo un error inesperado. Reintentá en unos minutos.";
  assert.equal(apiErrorMessage(500, "<!DOCTYPE html><html><body>Server Error</body></html>", "text/html"), serverError);
  assert.equal(apiErrorMessage(500, "Traceback (most recent call last):\n  File ...", "text/plain"), serverError);
  assert.equal(apiErrorMessage(404, "<html><body>Not Found</body></html>", "text/html"), "No se encontró la información solicitada.");
  assert.equal(apiErrorMessage(403, ""), "No tenés permiso para realizar esta acción.");
  assert.equal(apiErrorMessage(400, { code: "invalid" }), "No se pudo completar la solicitud. Revisá los datos e intentá de nuevo.");
  assert.equal(apiErrorMessage(418, null), "No se pudo completar la solicitud.");
});

test("con el servidor caído avisa que no está disponible", () => {
  assert.equal(
    apiErrorMessage(502, "<html><body>Bad Gateway</body></html>", "text/html"),
    "El servidor no está disponible en este momento. Reintentá en unos minutos.",
  );
  assert.equal(apiErrorMessage(504, ""), "El servidor no respondió a tiempo. Reintentá en unos minutos.");
});

test("lee el JSON que llega como texto y respeta el texto plano", () => {
  assert.equal(apiErrorMessage(400, '{"detail":"Falta el cliente."}', "text/plain"), "Falta el cliente.");
  assert.equal(apiErrorMessage(400, "La planilla no tiene encabezados.", "text/plain"), "La planilla no tiene encabezados.");
});
