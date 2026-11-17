import { useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  getMarcas,
  getModelos,
  getRepuestosConfig,
  getRepuestosSubrubros,
  getVariantesPorModelo,
  postRepuesto,
} from "../lib/api";
import { norm } from "../lib/ui-helpers";

const Input = (props) => <input {...props} className="border rounded p-2 w-full" />;
const EMPTY_ADD_FORM = {
  subrubro_codigo: "", nombre: "", tipo_articulo: "nuevo", nro_parte: "", estado: "",
  stock_min: "", multiplicador: "", costo_valor: "", costo_moneda: "USD",
};
const COST_CURRENCY_OPTIONS = [{ value: "USD", label: "U$D" }, { value: "ARS", label: "$" }];
const normalizeEquipoToken = (value) => norm(value).replace(/\s+/g, " ").trim();
const parseEquipoLines = (value) => (value ?? "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean);

function normalizeIntInput(value) {
  const cleaned = String(value ?? "").replace(/[^\d-]/g, "");
  return `${cleaned.startsWith("-") ? "-" : ""}${cleaned.replace(/-/g, "")}`;
}

export default function RepuestoCreateModal({
  canManage = false,
  canEditCost = false,
  initialName = "",
  onCreated,
  onClose,
}) {
  const dialogId = useId();
  const dialogRef = useRef(null);
  const mountedRef = useRef(true);
  const closeRef = useRef(onClose);
  const savingRef = useRef(false);
  const createdRef = useRef(null);
  closeRef.current = onClose;
  const [addForm, setAddForm] = useState(() => ({ ...EMPTY_ADD_FORM, nombre: initialName }));
  const [addSaving, setAddSaving] = useState(false);
  const [created, setCreated] = useState(false);
  const [err, setErr] = useState("");
  const [subrubros, setSubrubros] = useState([]);
  const [subrubrosLoading, setSubrubrosLoading] = useState(true);
  const [subrubrosErr, setSubrubrosErr] = useState("");
  const [config, setConfig] = useState(null);
  const [equipOptionsAll, setEquipOptionsAll] = useState([]);
  const [equipOptionsLoading, setEquipOptionsLoading] = useState(false);
  const [equipOptionsErr, setEquipOptionsErr] = useState("");
  const [equipOpenId, setEquipOpenId] = useState(null);
  const [equipOptionsRequested, setEquipOptionsRequested] = useState(false);
  const [addEquipoInput, setAddEquipoInput] = useState("");
  const [addEquipoErr, setAddEquipoErr] = useState("");

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  useEffect(() => {
    let alive = true;
    getRepuestosSubrubros()
      .then((rows) => { if (alive) setSubrubros(rows || []); })
      .catch((error) => { if (alive) setSubrubrosErr(error?.message || "No se pudieron cargar los subrubros."); })
      .finally(() => { if (alive) setSubrubrosLoading(false); });
    getRepuestosConfig()
      .then((data) => { if (alive) setConfig(data?.config || null); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    const previousFocus = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialogRef.current?.querySelector('[name="nombre"]')?.focus();
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        if (!savingRef.current) closeRef.current?.();
        return;
      }
      if (event.key !== "Tab") return;
      const dialog = dialogRef.current;
      const controls = Array.from(dialog?.querySelectorAll(
        'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'
      ) || []).filter((element) => element.getClientRects().length);
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (!first) {
        event.preventDefault();
        dialog?.focus();
      } else if (!dialog.contains(document.activeElement) || (!event.shiftKey && document.activeElement === last)) {
        event.preventDefault();
        first.focus();
      } else if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown, true);
    return () => {
      document.removeEventListener("keydown", handleKeyDown, true);
      document.body.style.overflow = previousOverflow;
      if (previousFocus?.isConnected) previousFocus.focus();
    };
  }, []);

  useEffect(() => {
    if (!equipOptionsRequested) return;
    let alive = true;
    async function loadEquipOptionsAll() {
      setEquipOptionsLoading(true);
      try {
        const marcas = await getMarcas();
        const allOptions = new Map();
        const addOption = (value) => {
          const cleaned = (value || "").trim();
          const key = normalizeEquipoToken(cleaned);
          if (key && !allOptions.has(key)) allOptions.set(key, cleaned);
        };
        for (const marca of marcas || []) {
          const marcaNombre = (marca?.nombre || marca?.name || "").trim();
          if (!marcaNombre) continue;
          addOption(marcaNombre);
          const modelos = await getModelos(marca.id);
          for (const modelo of Array.isArray(modelos) ? modelos : []) {
            const modeloNombre = (modelo?.nombre || modelo?.name || "").trim();
            if (!modeloNombre) continue;
            addOption(`${marcaNombre} | ${modeloNombre}`);
            const variantes = await getVariantesPorModelo(modelo.id);
            for (const variante of variantes || []) {
              const nombre = (variante?.name || variante?.nombre || "").trim();
              if (nombre) addOption(`${marcaNombre} | ${modeloNombre} | ${nombre}`);
            }
          }
        }
        const sorted = Array.from(allOptions.values()).sort((a, b) => a.localeCompare(b, "es", { sensitivity: "base" }));
        if (alive) {
          setEquipOptionsAll(sorted);
          setEquipOptionsErr("");
        }
      } catch (error) {
        if (alive) setEquipOptionsErr(error?.message || "No se pudieron cargar los equipos.");
      } finally {
        if (alive) setEquipOptionsLoading(false);
      }
    }
    loadEquipOptionsAll();
    return () => { alive = false; };
  }, [equipOptionsRequested]);

  const equipOptionsIndex = useMemo(() => equipOptionsAll.map((raw) => ({ raw, norm: normalizeEquipoToken(raw) })), [equipOptionsAll]);
  const addEquipDropdownOpen = equipOpenId === "add";
  const equipOptionsLoadingUi = equipOptionsLoading;
  const addEquipoSuggestionsTop = equipOptionsIndex
    .filter((option) => option.norm.includes(normalizeEquipoToken(addEquipoInput)))
    .slice(0, 200)
    .map((option) => option.raw);
  const addEquipoMatch = equipOptionsIndex.find((option) => option.norm === normalizeEquipoToken(addEquipoInput))?.raw;
  const addEquipoLines = parseEquipoLines(addForm.estado);

  function addEquipoLineToAdd(value) {
    const nextValue = (value || "").trim();
    if (!nextValue) return;
    setAddForm((previous) => {
      const lines = parseEquipoLines(previous.estado);
      if (!lines.some((line) => normalizeEquipoToken(line) === normalizeEquipoToken(nextValue))) lines.push(nextValue);
      return { ...previous, estado: lines.join("\n") };
    });
    setAddEquipoInput("");
    setAddEquipoErr("");
  }

  function removeAddEquipoLine(value) {
    setAddForm((previous) => ({
      ...previous,
      estado: parseEquipoLines(previous.estado).filter((line) => normalizeEquipoToken(line) !== normalizeEquipoToken(value)).join("\n"),
    }));
  }

  function requestClose() {
    if (!savingRef.current) onClose?.();
  }

  async function saveAdd(event) {
    event.preventDefault();
    if (savingRef.current || createdRef.current) return;
    const subrubroCodigo = (addForm.subrubro_codigo || "").trim();
    const nombre = (addForm.nombre || "").trim();
    if (!subrubroCodigo || !nombre) {
      setErr("El subrubro y el nombre son obligatorios.");
      return;
    }
    const payload = { subrubro_codigo: subrubroCodigo, nombre, tipo_articulo: addForm.tipo_articulo || "nuevo" };
    if (canManage) {
      if (addForm.stock_min !== "") payload.stock_min = addForm.stock_min;
      if (addForm.multiplicador !== "") payload.multiplicador = addForm.multiplicador;
      if (addForm.nro_parte.trim()) payload.nro_parte = addForm.nro_parte.trim();
      const equipos = parseEquipoLines(addForm.estado);
      if (equipos.length) payload.estado = equipos.join("\n");
    }
    if (canEditCost && addForm.costo_valor !== "") {
      payload.costo_valor = addForm.costo_valor;
      payload.costo_moneda = addForm.costo_moneda || "USD";
    }
    savingRef.current = true;
    setAddSaving(true);
    setErr("");
    try {
      const repuesto = await postRepuesto(payload);
      if (!mountedRef.current) return;
      createdRef.current = repuesto;
      setCreated(true);
      await onCreated?.(repuesto);
      if (!mountedRef.current) return;
      onClose?.();
    } catch (error) {
      if (!mountedRef.current) return;
      setErr(createdRef.current
        ? "El repuesto se creó, pero no se pudo actualizar la vista. Cerrá esta ventana y volvé a buscarlo."
        : error?.message || "No se pudo crear el repuesto.");
    } finally {
      savingRef.current = false;
      if (mountedRef.current) setAddSaving(false);
    }
  }

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4" onMouseDown={(event) => {
      if (event.target === event.currentTarget) requestClose();
    }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby={`${dialogId}-title`} aria-busy={addSaving} tabIndex={-1}
        className="w-full max-w-4xl max-h-[90vh] overflow-auto rounded bg-white shadow-xl">
        <div className="flex items-center justify-between border-b p-4">
          <h2 id={`${dialogId}-title`} className="text-lg font-medium">Agregar repuesto</h2>
          <button type="button" className="text-sm text-gray-500 underline disabled:opacity-60" onClick={requestClose} disabled={addSaving}>Cerrar</button>
        </div>
        <form onSubmit={saveAdd} className="p-4" noValidate>
          {err && <div role="alert" className="mb-3 rounded bg-red-100 p-3 text-sm text-red-700">{err}</div>}
          <fieldset disabled={addSaving || created}>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="text-xs text-gray-500" htmlFor={`${dialogId}-subrubro`}>Subrubro *</label>
                <select id={`${dialogId}-subrubro`}
                  className="border rounded p-2 w-full"
                  value={addForm.subrubro_codigo}
                  onChange={(e) =>
                    setAddForm((s) => ({ ...s, subrubro_codigo: e.target.value }))
                  }
                >
                  <option value="">Seleccionar subrubro</option>
                  {subrubros.map((s) => (
                    <option key={s.codigo} value={s.codigo}>
                      {s.codigo} - {s.nombre}
                    </option>
                  ))}
                </select>
                <div className="text-xs text-gray-500 mt-1">
                  Se asigna un código provisional de siete dígitos según el subrubro. El código oficial se vincula después para consultar el stock de Bejerman.
                </div>
                {subrubrosLoading && (
                  <div className="text-xs text-gray-500 mt-1">Cargando subrubros...</div>
                )}
                {subrubrosErr && (
                  <div className="text-xs text-red-600 mt-1">{subrubrosErr}</div>
                )}
              </div>
              <div className="md:col-span-2">
                <label className="text-xs text-gray-500" htmlFor={`${dialogId}-nombre`}>Nombre *</label>
                <Input id={`${dialogId}-nombre`}
                  name="nombre"
                  value={addForm.nombre}
                  onChange={(e) =>
                    setAddForm((s) => ({ ...s, nombre: e.target.value }))
                  }
                />
              </div>
              {canEditCost && (
                <div>
                  <label className="text-xs text-gray-500">Costo (opcional)</label>
                  <div className="flex gap-2">
                    <select
                      className="border rounded p-2"
                      aria-label="Moneda del costo"
                      value={addForm.costo_moneda}
                      onChange={(e) =>
                        setAddForm((s) => ({ ...s, costo_moneda: e.target.value }))
                      }
                    >
                      {COST_CURRENCY_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      step="0.01"
                      className="border rounded p-2 w-full"
                      aria-label="Importe del costo"
                      value={addForm.costo_valor}
                      onChange={(e) =>
                        setAddForm((s) => ({ ...s, costo_valor: e.target.value }))
                      }
                    />
                  </div>
                </div>
              )}
              {canManage && (
                <>
                  <div>
                    <label className="text-xs text-gray-500" htmlFor={`${dialogId}-stock-minimo`}>Stock mínimo</label>
                    <input id={`${dialogId}-stock-minimo`}
                      type="number"
                      step="1"
                      className="border rounded p-2 w-full"
                      value={addForm.stock_min}
                      onChange={(e) =>
                        setAddForm((s) => ({
                          ...s,
                          stock_min: normalizeIntInput(e.target.value),
                        }))
                      }
                    />
                  </div>
                  <div>
                    <label className="text-xs text-gray-500" htmlFor={`${dialogId}-multiplicador`}>Multiplicador</label>
                    <input id={`${dialogId}-multiplicador`}
                      type="number"
                      step="0.01"
                      className="border rounded p-2 w-full"
                      value={addForm.multiplicador}
                      onChange={(e) =>
                        setAddForm((s) => ({ ...s, multiplicador: e.target.value }))
                      }
                      placeholder={
                        config?.multiplicador_general != null
                          ? String(config.multiplicador_general)
                          : ""
                      }
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="text-xs text-gray-500" htmlFor={`${dialogId}-tipo-articulo`}>Tipo de artículo</label>
                    <select id={`${dialogId}-tipo-articulo`}
                      className="border rounded p-2 w-full"
                      value={addForm.tipo_articulo}
                      onChange={(e) =>
                        setAddForm((s) => ({ ...s, tipo_articulo: e.target.value }))
                      }
                    >
                      <option value="nuevo">Nuevo · stock en Bejerman (VAL y SAR)</option>
                      <option value="usado">Usado · stock sólo en NEXORA (Taller)</option>
                    </select>
                    <p className="mt-1 text-xs text-gray-500">
                      {addForm.tipo_articulo === "usado"
                        ? "No se vincula con Bejerman. El stock arranca en 0 y se carga con Registrar conteo en el taller."
                        : "Queda pendiente de vincular hasta asociarle el artículo de Bejerman."}
                    </p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-500" htmlFor={`${dialogId}-numero-parte`}>Número de parte</label>
                    <Input id={`${dialogId}-numero-parte`}
                      value={addForm.nro_parte}
                      onChange={(e) =>
                        setAddForm((s) => ({ ...s, nro_parte: e.target.value }))
                      }
                    />
                  </div>
                  <div className="md:col-span-3">
                    <label className="text-xs text-gray-500" htmlFor={`${dialogId}-equipo`}>
                      Equipo (Marca | Modelo | Variante)
                    </label>
                    <div className="relative">
                      <div className="flex flex-wrap gap-2 items-center">
                        <input
                          className="border rounded p-2 flex-1 min-w-[220px]"
                          placeholder="Escribir para buscar..."
                          id={`${dialogId}-equipo`}
                          value={addEquipoInput}
                          onFocus={() => {
                            setEquipOpenId("add");
                            setEquipOptionsRequested(true);
                          }}
                          onBlur={() => {
                            setTimeout(() => {
                              setEquipOpenId((prev) => (prev === "add" ? null : prev));
                            }, 150);
                          }}
                          onChange={(e) => {
                            const value = e.target.value;
                            setAddEquipoInput(value);
                            setAddEquipoErr("");
                          }}
                          onKeyDown={(e) => {
                            if (e.key !== "Enter") return;
                            e.preventDefault();
                            if (!addEquipoInput.trim()) return;
                            if (!addEquipoMatch) {
                              setAddEquipoErr("Seleccione un equipo de la lista.");
                              return;
                            }
                            addEquipoLineToAdd(addEquipoMatch);
                            setEquipOpenId(null);
                          }}
                        />
                        <button
                          className="px-3 py-2 border rounded text-xs disabled:opacity-60"
                          type="button"
                          onClick={() => {
                            if (!addEquipoInput.trim()) return;
                            if (!addEquipoMatch) {
                              setAddEquipoErr("Seleccione un equipo de la lista.");
                              return;
                            }
                            addEquipoLineToAdd(addEquipoMatch);
                            setEquipOpenId(null);
                          }}
                        >
                          Agregar
                        </button>
                      </div>
                      {addEquipDropdownOpen && (
                        <div
                          className="absolute left-0 right-0 mt-1 bg-white border rounded shadow-lg z-20 max-h-56 overflow-auto"
                          onMouseDown={(e) => e.preventDefault()}
                        >
                          {equipOptionsLoadingUi && (
                            <div className="p-2 text-xs text-gray-500">
                              Cargando equipos...
                            </div>
                          )}
                          {!equipOptionsLoadingUi && equipOptionsErr && (
                            <div className="p-2 text-xs text-red-600">
                              {equipOptionsErr}
                            </div>
                          )}
                          {!equipOptionsLoadingUi &&
                            !equipOptionsErr &&
                            !addEquipoSuggestionsTop.length && (
                              <div className="p-2 text-xs text-gray-500">
                                Sin resultados
                              </div>
                            )}
                          {!equipOptionsLoadingUi &&
                            !equipOptionsErr &&
                            addEquipoSuggestionsTop.map((opt) => (
                              <button
                                key={opt}
                                type="button"
                                className="w-full text-left px-3 py-2 text-sm hover:bg-gray-100"
                                onClick={() => {
                                  addEquipoLineToAdd(opt);
                                  setEquipOpenId(null);
                                }}
                              >
                                {opt}
                              </button>
                            ))}
                        </div>
                      )}
                    </div>
                    {addEquipoErr && (
                      <div className="text-xs text-red-600 mt-1">{addEquipoErr}</div>
                    )}
                    {equipOptionsErr && !equipOptionsLoadingUi && (
                      <div className="text-xs text-red-600 mt-1">{equipOptionsErr}</div>
                    )}
                    <div className="flex flex-wrap gap-2 mt-2">
                      {addEquipoLines.map((line) => (
                        <div
                          key={line}
                          className="flex items-center gap-2 border rounded px-2 py-1 text-xs bg-white"
                        >
                          <span>{line}</span>
                          <button
                            type="button"
                            className="text-red-600 underline"
                            onClick={() => removeAddEquipoLine(line)}
                          >
                            Quitar
                          </button>
                        </div>
                      ))}
                      {!addEquipoLines.length && (
                        <span className="text-xs text-gray-500">
                          Sin equipos asignados
                        </span>
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>
          </fieldset>
          <div className="mt-4 flex justify-end gap-2 border-t pt-4">
            <button className="rounded border px-3 py-2 text-sm disabled:opacity-60" type="button" onClick={requestClose} disabled={addSaving}>
              {created ? "Cerrar" : "Cancelar"}
            </button>
            <button className="rounded bg-blue-600 px-3 py-2 text-sm text-white disabled:opacity-60" type="submit" disabled={addSaving || created || subrubrosLoading}>
              {addSaving ? "Guardando..." : "Crear repuesto"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body,
  );
}
