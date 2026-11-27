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
import SubrubroSelect from "./SubrubroSelect";
import { buscarArticulosBejerman } from "../lib/repuestos-api";
import { equiposSinCubrir, hayEquiposYaAgregados, motivoEquipoCubierto } from "../lib/repuestos-equipos";
import { norm } from "../lib/ui-helpers";
import { normalizarUnidad, UNIDADES } from "../lib/repuestos-unidades";

const Input = (props) => <input {...props} className="border rounded p-2 w-full" />;
const subrubroBejerman = (row) => row?.subrubro
  ? `Subrubro ${row.subrubro}${row.subrubro_nombre ? ` · ${row.subrubro_nombre}` : ""}`
  : "Sin subrubro en Bejerman";
const EMPTY_ADD_FORM = {
  subrubro_codigo: "", nombre: "", tipo_articulo: "nuevo", unidad_medida: "unidad", nro_parte: "", estado: "",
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
  // Valores sugeridos (por ejemplo, desde una solicitud del técnico); se pueden cambiar antes de crear.
  initialSubrubro = "",
  subrubroHint = "",
  initialTipoArticulo = "nuevo",
  // "metro" cuando la solicitud pidió un largo en cm.
  initialUnidad = "unidad",
  initialEquipos = [],
  submitLabel = "Crear repuesto",
  onCreated,
  // Si se pasa, un artículo de Bejerman que ya tiene ficha en NEXORA ofrece usar esa ficha.
  onUseExisting,
  useExistingLabel = "Usar esa ficha",
  onClose,
}) {
  const dialogId = useId();
  const dialogRef = useRef(null);
  const mountedRef = useRef(true);
  const closeRef = useRef(onClose);
  const savingRef = useRef(false);
  const createdRef = useRef(null);
  closeRef.current = onClose;
  const [addForm, setAddForm] = useState(() => ({
    ...EMPTY_ADD_FORM, nombre: initialName, subrubro_codigo: initialSubrubro || "",
    tipo_articulo: initialTipoArticulo === "usado" ? "usado" : "nuevo",
    unidad_medida: normalizarUnidad(initialUnidad),
    estado: initialEquipos.map((line) => String(line || "").trim()).filter(Boolean).join("\n"),
  }));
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
  const [bejermanQuery, setBejermanQuery] = useState(initialName);
  const [bejerman, setBejerman] = useState({ loading: false, error: "", data: null, query: "" });
  const [articulo, setArticulo] = useState(null);
  const [fichaElegida, setFichaElegida] = useState(null);
  // Sólo un repuesto nuevo tiene stock en Bejerman; el usado nunca se vincula.
  const vinculado = canManage && addForm.tipo_articulo === "nuevo" ? articulo : null;
  // Elegir una ficha que ya existe no la usa todavía: se confirma con el botón principal.
  const fichaExistente = canManage && onUseExisting && addForm.tipo_articulo === "nuevo" ? fichaElegida : null;

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  useEffect(() => {
    let alive = true;
    getRepuestosSubrubros()
      .then((rows) => {
        if (!alive) return;
        setSubrubros(rows || []);
        // Un subrubro sugerido que no existe no puede quedar elegido sin verse en la lista.
        setAddForm((form) => (rows || []).some((row) => row.codigo === form.subrubro_codigo) ? form : { ...form, subrubro_codigo: "" });
      })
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
        // Con una lista desplegada, Escape cierra sólo la lista: la maneja el propio campo.
        if (document.activeElement?.getAttribute("aria-expanded") === "true") return;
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

  const addEquipoLines = useMemo(() => parseEquipoLines(addForm.estado), [addForm.estado]);
  // Lo ya agregado, y todo lo que cuelga de ello, deja de ofrecerse: así se ve lo que falta.
  const equipOptionsIndex = useMemo(
    () => equiposSinCubrir(equipOptionsAll, addEquipoLines).map((raw) => ({ raw, norm: normalizeEquipoToken(raw) })),
    [equipOptionsAll, addEquipoLines],
  );
  const addEquipDropdownOpen = equipOpenId === "add";
  const equipOptionsLoadingUi = equipOptionsLoading;
  const addEquipoSuggestionsTop = equipOptionsIndex
    .filter((option) => option.norm.includes(normalizeEquipoToken(addEquipoInput)))
    .slice(0, 200)
    .map((option) => option.raw);
  const addEquipoMatch = equipOptionsIndex.find((option) => option.norm === normalizeEquipoToken(addEquipoInput))?.raw;
  const addEquipoSoloAgregados = !addEquipoSuggestionsTop.length && hayEquiposYaAgregados(equipOptionsAll, addEquipoLines, addEquipoInput);

  function agregarEquipoEscrito() {
    if (!addEquipoInput.trim()) return;
    if (!addEquipoMatch) {
      const escrito = normalizeEquipoToken(addEquipoInput);
      const existente = equipOptionsAll.find((option) => normalizeEquipoToken(option) === escrito);
      setAddEquipoErr((existente && motivoEquipoCubierto(existente, addEquipoLines)) || "Seleccione un equipo de la lista.");
      return;
    }
    addEquipoLineToAdd(addEquipoMatch);
    setEquipOpenId(null);
  }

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

  async function buscarEnBejerman() {
    const texto = bejermanQuery.trim();
    if (texto.length < 2 || bejerman.loading) return;
    setBejerman({ loading: true, error: "", data: null, query: texto });
    try {
      const data = await buscarArticulosBejerman(texto);
      if (mountedRef.current) setBejerman({ loading: false, error: "", data, query: texto });
    } catch (error) {
      if (mountedRef.current) setBejerman({ loading: false, error: error?.message || "No se pudo buscar en Bejerman.", data: null, query: texto });
    }
  }

  async function usarFichaExistente(ficha) {
    if (savingRef.current || !onUseExisting) return;
    savingRef.current = true;
    setAddSaving(true);
    setErr("");
    try {
      await onUseExisting(ficha);
      if (mountedRef.current) onClose?.();
    } catch (error) {
      if (mountedRef.current) setErr(error?.message || "No se pudo usar esa ficha.");
    } finally {
      savingRef.current = false;
      if (mountedRef.current) setAddSaving(false);
    }
  }

  async function saveAdd(event) {
    event.preventDefault();
    if (savingRef.current || createdRef.current) return;
    if (fichaExistente) {
      await usarFichaExistente(fichaExistente);
      return;
    }
    const subrubroCodigo = (addForm.subrubro_codigo || "").trim();
    const nombre = (addForm.nombre || "").trim();
    if (!nombre || (!vinculado && !subrubroCodigo)) {
      setErr(vinculado ? "El nombre es obligatorio." : "El subrubro y el nombre son obligatorios.");
      return;
    }
    // Vinculada, la ficha toma el código y el subrubro del artículo de Bejerman.
    const payload = vinculado
      ? { bejerman_codigo: vinculado.codigo, nombre, tipo_articulo: "nuevo" }
      : { subrubro_codigo: subrubroCodigo, nombre, tipo_articulo: addForm.tipo_articulo || "nuevo", unidad_medida: addForm.unidad_medida || "unidad" };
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
              {vinculado ? (
                <div>
                  <span className="text-xs text-gray-500">Subrubro</span>
                  <div className="rounded border bg-gray-50 p-2 text-sm">{subrubroBejerman(vinculado)}</div>
                  <div className="text-xs text-gray-500 mt-1">
                    La ficha toma el código <span className="font-mono">{vinculado.codigo}</span> y el subrubro del artículo de Bejerman.
                  </div>
                </div>
              ) : <div>
                <label className="text-xs text-gray-500" htmlFor={`${dialogId}-subrubro`}>Subrubro *</label>
                <SubrubroSelect id={`${dialogId}-subrubro`}
                  value={addForm.subrubro_codigo}
                  options={subrubros}
                  placeholder={subrubrosLoading ? "Cargando subrubros..." : "Escribí para buscar un subrubro"}
                  onChange={(codigo) =>
                    setAddForm((s) => ({ ...s, subrubro_codigo: codigo }))
                  }
                />
                {subrubroHint && initialSubrubro && addForm.subrubro_codigo === initialSubrubro && (
                  <div className="text-xs text-blue-800 mt-1">{subrubroHint}</div>
                )}
                <div className="text-xs text-gray-500 mt-1">
                  Se asigna un código provisional de siete dígitos según el subrubro. El código oficial se vincula después para consultar el stock de Bejerman.
                </div>
                {subrubrosLoading && (
                  <div className="text-xs text-gray-500 mt-1">Cargando subrubros...</div>
                )}
                {subrubrosErr && (
                  <div className="text-xs text-red-600 mt-1">{subrubrosErr}</div>
                )}
              </div>}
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
                        : vinculado
                          ? `Queda vinculado con el artículo ${vinculado.codigo} de Bejerman: el stock se lee de allí.`
                          : "Si ya existe en Bejerman, buscalo abajo para vincularlo ahora. Si no, queda pendiente de vincular."}
                    </p>
                  </div>
                  <div>
                    <label className="text-xs text-gray-500" htmlFor={`${dialogId}-unidad`}>Unidad de medida</label>
                    {vinculado ? (
                      <p className="p-2 text-sm">
                        {vinculado.unidad_medida ? UNIDADES[normalizarUnidad(vinculado.unidad_medida)].etiqueta : "Según el artículo"}
                        <span className="block text-xs text-gray-500">La define la clase del artículo en Bejerman.</span>
                      </p>
                    ) : (
                      <select id={`${dialogId}-unidad`} className="border rounded p-2 w-full" value={addForm.unidad_medida}
                        onChange={(e) => setAddForm((s) => ({ ...s, unidad_medida: e.target.value }))}>
                        {Object.entries(UNIDADES).map(([value, unidad]) => <option key={value} value={value}>{unidad.etiqueta}</option>)}
                      </select>
                    )}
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
                  {addForm.tipo_articulo === "nuevo" && (
                    <section className="md:col-span-3 rounded border border-blue-200 bg-blue-50 p-3" aria-labelledby={`${dialogId}-bejerman`}>
                      <h3 id={`${dialogId}-bejerman`} className="text-sm font-medium text-gray-900">Artículo de Bejerman</h3>
                      {fichaExistente ? (
                        <div className="mt-2 flex flex-wrap items-start justify-between gap-2 rounded border border-amber-300 bg-white p-2 text-sm">
                          <div className="min-w-0">
                            Ficha elegida: <span className="font-mono font-medium">{fichaExistente.codigo}</span> · {fichaExistente.nombre}
                            <span className="block text-xs text-amber-800">
                              No se crea una ficha nueva: al confirmar con «{useExistingLabel}» se usa esta y los datos de esta ventana no se guardan.
                            </span>
                          </div>
                          <button type="button" className="text-xs text-red-600 underline" onClick={() => setFichaElegida(null)}>Quitar</button>
                        </div>
                      ) : vinculado ? (
                        <div className="mt-2 flex flex-wrap items-start justify-between gap-2 rounded border bg-white p-2 text-sm">
                          <div className="min-w-0">
                            <span className="font-mono font-medium">{vinculado.codigo}</span> · {vinculado.nombre}
                            <span className="block text-xs text-gray-500">
                              {subrubroBejerman(vinculado)}{vinculado.controla_partida ? " · controla partida" : ""}{vinculado.controla_stock ? "" : " · no controla stock"}
                            </span>
                          </div>
                          <button type="button" className="text-xs text-red-600 underline" onClick={() => setArticulo(null)}>Quitar</button>
                        </div>
                      ) : (
                        <>
                          <p className="mt-1 text-xs text-gray-600">Buscalo por código o descripción: la ficha se crea vinculada y su stock se lee de Bejerman.</p>
                          <div className="mt-2 flex flex-wrap gap-2">
                            <input
                              className="border rounded p-2 flex-1 min-w-[220px] bg-white"
                              aria-label="Código o descripción en Bejerman"
                              placeholder="Código o descripción en Bejerman"
                              value={bejermanQuery}
                              onChange={(e) => setBejermanQuery(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key !== "Enter") return;
                                e.preventDefault();
                                buscarEnBejerman();
                              }}
                            />
                            <button type="button" className="px-3 py-2 border rounded bg-white text-sm disabled:opacity-60"
                              onClick={buscarEnBejerman} disabled={bejerman.loading || bejermanQuery.trim().length < 2}>
                              {bejerman.loading ? "Buscando..." : "Buscar en Bejerman"}
                            </button>
                          </div>
                          {bejerman.loading && <p className="mt-2 text-xs text-gray-500">Leyendo el maestro de Bejerman; tarda unos segundos.</p>}
                          {bejerman.error && <p role="alert" className="mt-2 text-xs text-red-700">{bejerman.error}</p>}
                          {bejerman.data && (bejerman.data.resultados?.length ? (
                            <>
                              {bejerman.data.resultados[0].parecido && (
                                <p className="mt-2 text-xs text-amber-800">Ninguno tiene todas esas palabras: estos son los más parecidos.</p>
                              )}
                              <ul className="mt-2 max-h-56 overflow-auto divide-y rounded border bg-white text-sm">
                                {bejerman.data.resultados.map((row) => {
                                  const ficha = row.ficha;
                                  const puedeUsarla = ficha && onUseExisting && ficha.activo && ficha.tipo_articulo !== "usado";
                                  return (
                                    <li key={row.codigo} className="flex flex-wrap items-center justify-between gap-2 p-2">
                                      <div className="min-w-0">
                                        <span className="font-mono font-medium">{row.codigo}</span> · {row.nombre}
                                        <span className="block text-xs text-gray-500">{subrubroBejerman(row)}</span>
                                        {ficha && (
                                          <span className="block text-xs text-amber-800">
                                            Ya tiene ficha en NEXORA: {ficha.codigo} · {ficha.nombre}{ficha.activo ? "" : " (inhabilitada)"}. No hace falta crear otra.
                                          </span>
                                        )}
                                      </div>
                                      {ficha ? (puedeUsarla && (
                                        <button type="button" className="rounded border border-blue-600 bg-white px-3 py-1 text-xs text-blue-700" onClick={() => { setFichaElegida(ficha); setArticulo(null); setErr(""); }}>
                                          Elegir esta ficha
                                        </button>
                                      )) : (
                                        <button type="button" className="rounded border border-blue-600 bg-white px-3 py-1 text-xs text-blue-700" onClick={() => { setArticulo(row); setFichaElegida(null); setErr(""); }}>
                                          Vincular con este
                                        </button>
                                      )}
                                    </li>
                                  );
                                })}
                              </ul>
                              {bejerman.data.total > bejerman.data.resultados.length && (
                                <p className="mt-1 text-xs text-gray-500">Hay {bejerman.data.total} coincidencias: agregá palabras para acotar.</p>
                              )}
                            </>
                          ) : (
                            <p className="mt-2 text-xs text-amber-800">Ningún artículo de Bejerman coincide con «{bejerman.query}». Si no existe, creá la ficha sin vincular.</p>
                          ))}
                        </>
                      )}
                    </section>
                  )}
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
                            agregarEquipoEscrito();
                          }}
                        />
                        <button
                          className="px-3 py-2 border rounded text-xs disabled:opacity-60"
                          type="button"
                          onClick={agregarEquipoEscrito}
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
                                {addEquipoSoloAgregados
                                  ? "Los equipos que coinciden ya están agregados."
                                  : "Sin resultados"}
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
              {addSaving ? "Guardando..." : fichaExistente ? useExistingLabel : submitLabel}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body,
  );
}
