/**
 * El texto de los errores de la API, tal como lo lee el operador.
 *
 * DRF devuelve los errores con formas distintas: `{detail}`, una lista de
 * mensajes (`raise ValidationError("...")`) o un objeto por campo. Antes se
 * mostraban con el código HTTP y el JSON crudo, por ejemplo
 * `400 Bad Request: ["Completá el diagnóstico..."]`; acá queda sólo el texto.
 * El código sigue disponible en `error.status` para quien tenga que decidir
 * según él.
 *
 * Vive aparte de `api.js` para poder testearlo con `node --test` sin
 * `import.meta.env`.
 */

const STATUS_MESSAGES = {
  400: "No se pudo completar la solicitud. Revisá los datos e intentá de nuevo.",
  401: "Tu sesión venció. Volvé a iniciar sesión.",
  403: "No tenés permiso para realizar esta acción.",
  404: "No se encontró la información solicitada.",
  409: "Los datos cambiaron mientras tanto. Recargá la página e intentá de nuevo.",
  413: "El archivo es demasiado grande.",
  429: "Hubo demasiados intentos seguidos. Esperá un momento e intentá de nuevo.",
  502: "El servidor no está disponible en este momento. Reintentá en unos minutos.",
  503: "El servidor no está disponible en este momento. Reintentá en unos minutos.",
  504: "El servidor no respondió a tiempo. Reintentá en unos minutos.",
};

// Las claves que DRF y las vistas usan para el mensaje en sí, en orden de preferencia.
const MESSAGE_KEYS = ["detail", "message", "error", "errors"];
const NON_FIELD_KEYS = new Set(["non_field_errors", "__all__"]);
const IGNORED_KEYS = new Set(["code", "status", "status_code"]);

export function looksLikeHtmlResponse(text, contentType = "") {
  const value = String(text || "").trimStart().toLowerCase();
  return String(contentType || "").toLowerCase().includes("html") || value.startsWith("<!doctype") || value.startsWith("<html");
}

function normalizedText(value) {
  return String(value || "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();
}

function fieldLabel(key) {
  if (NON_FIELD_KEYS.has(key)) return "";
  const text = String(key || "")
    .replace(/([a-z\d])([A-Z])/g, "$1 $2")
    .replace(/[_-]+/g, " ")
    .trim()
    .toLowerCase();
  if (!text || /^\d+$/.test(text)) return "";
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
}

// "Nombre repuesto: requerido", salvo que el mensaje ya nombre el campo.
function withFieldLabel(key, text) {
  const label = fieldLabel(key);
  if (!label || normalizedText(text).includes(normalizedText(label))) return text;
  return `${label}: ${text}`;
}

function joinMessages(messages) {
  const unique = [...new Set(messages.map((message) => String(message || "").trim()).filter(Boolean))];
  return unique
    .map((message, index) => (index < unique.length - 1 && !/[.!?…:;]$/.test(message) ? `${message}.` : message))
    .join(" ");
}

/** El texto que trae el cuerpo de un error de DRF, o "" si no trae ninguno. */
export function errorTextFromData(data) {
  if (typeof data === "string") return data.trim();
  if (Array.isArray(data)) return joinMessages(data.map(errorTextFromData));
  if (!data || typeof data !== "object") return "";
  for (const key of MESSAGE_KEYS) {
    const text = errorTextFromData(data[key]);
    if (text) return text;
  }
  return joinMessages(
    Object.entries(data)
      .filter(([key]) => !IGNORED_KEYS.has(key))
      .map(([key, value]) => {
        const text = errorTextFromData(value);
        return text ? withFieldLabel(key, text) : "";
      }),
  );
}

function statusErrorMessage(status) {
  const code = Number(status);
  if (STATUS_MESSAGES[code]) return STATUS_MESSAGES[code];
  if (code >= 500) return "El servidor tuvo un error inesperado. Reintentá en unos minutos.";
  return "No se pudo completar la solicitud.";
}

function parsedBody(data) {
  if (typeof data !== "string" || !/^\s*[[{]/.test(data)) return data;
  try {
    return JSON.parse(data);
  } catch (_) {
    return data;
  }
}

/**
 * El mensaje de una respuesta HTTP fallida. Nunca devuelve el JSON crudo ni
 * una página HTML o una traza: en esos casos, un aviso según el código.
 */
export function apiErrorMessage(status, data, contentType = "") {
  const code = Number(status);
  if ([502, 503, 504].includes(code)) return statusErrorMessage(code);
  const body = parsedBody(data);
  if (typeof body === "string" && (code >= 500 || looksLikeHtmlResponse(body, contentType))) {
    return statusErrorMessage(code);
  }
  return errorTextFromData(body) || statusErrorMessage(code);
}
