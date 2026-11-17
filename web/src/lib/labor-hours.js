const hoursFormatter = new Intl.NumberFormat("es-AR", {
  maximumFractionDigits: 2,
  useGrouping: false,
});

export function hoursTextFromMinutes(minutes) {
  return hoursFormatter.format(Number(minutes) / 60);
}

const cents = (value) => Math.round(Number(value) * 100);

// El mismo cálculo del servidor, para mostrar el importe mientras se editan las horas: se
// cobra como mínimo la primera hora; hasta la sexta, el tramo adicional y desde la séptima,
// el tercero, en fracciones proporcionales. Devuelve pesos con centavos, o null.
export function laborAmount(minutes, firstHour, additionalHour, seventhHour) {
  const values = [firstHour, additionalHour, seventhHour ?? additionalHour];
  if (!Number.isInteger(minutes) || minutes <= 0 || values.some((value) => value == null || value === "" || !Number.isFinite(Number(value)))) return null;
  const [first, additional, seventh] = values.map(cents);
  const proportional = Math.min(Math.max(minutes - 60, 0), 300) * additional + Math.max(minutes - 360, 0) * seventh;
  const rounded = Math.floor(proportional / 60) + (2 * (proportional % 60) >= 60 ? 1 : 0);
  return (first + rounded) / 100;
}

export function minutesFromHoursText(value) {
  const text = String(value ?? "").trim();
  if (!/^(?:\d+(?:[.,]\d*)?|[.,]\d+)$/.test(text)) return null;
  const hours = Number(text.replace(",", "."));
  if (!Number.isFinite(hours) || hours > 8760) return null;
  const minutes = Math.round(hours * 60);
  return hours > 0 && minutes === 0 ? null : minutes;
}
