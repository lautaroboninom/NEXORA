// La confirmación de novedades se guarda por usuario en este navegador.
// Un problema de almacenamiento nunca debe bloquear el uso de NEXORA.
function storage() {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch (_) {
    return null;
  }
}

function normalizedId(value) {
  if (typeof value === "number") return Number.isFinite(value) ? String(value) : "";
  return typeof value === "string" ? value.trim() : "";
}

export function releaseNotesStorageKey(userId) {
  const id = normalizedId(userId);
  return id ? `nexora:novedades-vistas:${id}` : null;
}

function readSeenIds(key, store) {
  const raw = normalizedId(store.getItem(key));
  if (!raw) return [];
  // Antes se guardaba un único ID sin JSON. Si parece JSON pero está dañado,
  // no lo interpretamos como un identificador de actualización.
  if (!/^[\[{\"]/.test(raw)) return [raw];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? [...new Set(parsed.map(normalizedId).filter(Boolean))] : [];
  } catch (_) {
    return [];
  }
}

export function readSeenRelease(userId, store = storage(), releases = null) {
  const key = releaseNotesStorageKey(userId);
  if (!key || !store) return null;
  try {
    const seenIds = readSeenIds(key, store);
    if (Array.isArray(releases)) {
      const seen = new Set(seenIds);
      const release = releases.find((item) => seen.has(normalizedId(item?.id)));
      return normalizedId(release?.id) || null;
    }
    return seenIds.at(-1) || null;
  } catch (_) {
    return null;
  }
}

export function markReleaseSeen(userId, releaseId, store = storage()) {
  const key = releaseNotesStorageKey(userId);
  const id = normalizedId(releaseId);
  if (!key || !id || !store) return false;
  try {
    // Una pestaña con una versión anterior no debe borrar la confirmación
    // de otra pestaña que ya está usando una actualización más reciente.
    const seenIds = readSeenIds(key, store);
    if (!seenIds.includes(id)) seenIds.push(id);
    store.setItem(key, JSON.stringify(seenIds));
    return true;
  } catch (_) {
    return false;
  }
}

/**
 * El catálogo llega ordenado desde la actualización más reciente a la más antigua.
 * En la primera visita, o si la versión vista ya no está en el catálogo (también
 * puede pasar al volver a una versión anterior), se muestra solamente la última.
 */
export function pendingReleases(releases, seenId) {
  if (!Array.isArray(releases) || releases.length === 0) return [];
  const id = normalizedId(seenId);
  const seenIndex = id ? releases.findIndex((release) => normalizedId(release?.id) === id) : -1;
  return releases.slice(0, seenIndex < 0 ? 1 : seenIndex);
}
