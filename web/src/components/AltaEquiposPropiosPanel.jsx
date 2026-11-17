import { useEffect, useMemo, useRef, useState } from "react";
import {
  bejermanLookupErrorMessage,
  getDeviceAltaMasivaArticulos,
  getDeviceAltaMasivaConfig,
  postDeviceAltaMasiva,
  postDeviceAltaMasivaValidar,
  postLeerPlanillaXls,
} from "../lib/api";
import { downloadXlsx, readSpreadsheetFile } from "../lib/spreadsheets.js";
import {
  altaMasivaPayloadRows,
  altaMasivaTextFromCells,
  altaPropiaUnaFila,
  equipoDelAlta,
  equipoTexto,
  looksLikeScientificNotation,
  parseAltaMasivaText,
  removeAltaMasivaLines,
} from "../lib/alta-masiva.js";
import { patrimonialEmailMessage, watchPatrimonialEmail } from "../lib/patrimonialEmail";

// Alta de equipos propios dentro de "Agregar equipo". Quedan en la Estantería de Alquiler, y las
// unidades que están en VAL de la empresa elegida (SEPID o MG BIO) pasan al STL de esa misma empresa
// en un solo lote.
//
// El alta arranca por el artículo de Bejerman, como cuando se busca la referencia de un modelo en el
// catálogo: se escribe el código o parte de la descripción y se elige de la lista, que muestra
// cuántas unidades hay en el depósito de origen. El equipo de NEXORA sale de la asociación guardada
// para ese artículo en esa empresa; si no hay, se indica con tipo, marca y modelo (los campos del
// modal, que llegan como `children`) y la asociación queda guardada al dar de alta.
//
// La empresa no viene elegida: decide en qué catálogo y en qué stock de Bejerman se busca, y la orden
// de entrega del alquiler tiene que ir después con esa misma empresa.
//
// Uno o varios es lo mismo para el backend: una lista de N/S + MG que se valida contra Bejerman antes
// de grabar. "Validar" no graba nada y muestra qué pasa con cada fila; "Dar de alta" se habilita
// recién cuando lo validado es exactamente lo que está en pantalla.

function errorMessage(error, fallback) {
  if (error?.data?.conflict_type === "BEJERMAN_UNAVAILABLE") {
    return bejermanLookupErrorMessage(error, fallback);
  }
  return error?.data?.detail || error?.message || fallback;
}

function plural(count, singular, pluralForm) {
  return `${count} ${count === 1 ? singular : pluralForm}`;
}

// "la empresa, el tipo y el modelo"
function enumerar(items) {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} y ${items[items.length - 1]}`;
}

const mismoCodigo = (a, b) => String(a || "").trim().toUpperCase() === String(b || "").trim().toUpperCase();

export default function AltaEquiposPropiosPanel({
  tipo = "",
  marcaId = null,
  modeloId = "",
  variante = "",
  equipoManualLabel = "",
  onCancel,
  onDone,
  onBusyChange,
  onResultado,
  children,
}) {
  const [config, setConfig] = useState(null);
  const [empresa, setEmpresa] = useState("");
  const [deposito, setDeposito] = useState("VAL");
  const [busqueda, setBusqueda] = useState("");
  const [articulos, setArticulos] = useState({ loading: false, items: [], error: "", buscado: false });
  const [articulo, setArticulo] = useState(null);
  const [manual, setManual] = useState(false);
  const [asociadoIndex, setAsociadoIndex] = useState(null);
  const [modo, setModo] = useState("uno");
  const [serie, setSerie] = useState("");
  const [mg, setMg] = useState("");
  const [texto, setTexto] = useState("");
  const [validacion, setValidacion] = useState(null);
  const [validadoKey, setValidadoKey] = useState("");
  const [validando, setValidando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [importando, setImportando] = useState(false);
  const [error, setError] = useState("");
  const [resultado, setResultado] = useState(null);
  const [aviso, setAviso] = useState({ texto: "", estado: "" });
  const mgRef = useRef(null);

  // El aviso a patrimonio sale por la cola de correos: se muestra el estado real y se sigue
  // consultando hasta que el servidor de correo confirma el envío o el fallo.
  useEffect(() => {
    const inicial = resultado?.aviso_patrimonial;
    if (!inicial) return undefined;
    setAviso({ texto: patrimonialEmailMessage(inicial, { evento: "alta_propios" }), estado: inicial.status || "" });
    return watchPatrimonialEmail(
      inicial,
      (texto, info) => setAviso({ texto, estado: info?.status || "" }),
      { evento: "alta_propios" }
    );
  }, [resultado]);

  useEffect(() => {
    let active = true;
    getDeviceAltaMasivaConfig()
      .then((cfg) => {
        if (!active) return;
        setConfig(cfg || null);
        if (cfg?.deposito_origen) setDeposito(cfg.deposito_origen);
        // Con una sola empresa configurada no hay nada que elegir.
        if (Array.isArray(cfg?.empresas) && cfg.empresas.length === 1) setEmpresa(cfg.empresas[0].key);
      })
      .catch((e) => {
        if (active) setError(errorMessage(e, "No se pudo cargar la configuración del alta de equipos propios."));
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    onBusyChange?.(validando || guardando);
  }, [validando, guardando, onBusyChange]);

  // Cada empresa tiene su catálogo: al cambiarla, el artículo elegido deja de valer.
  useEffect(() => {
    setArticulo(null);
    setManual(false);
    setAsociadoIndex(null);
  }, [empresa]);

  // Búsqueda mientras se escribe. El catálogo y el stock vienen de la cache de Bejerman del servidor,
  // así que tipear no vuelve a bajar nada; sin texto se listan los equipos que hay en el depósito.
  useEffect(() => {
    if (!empresa || articulo) return undefined;
    let active = true;
    setArticulos((prev) => ({ ...prev, loading: true, error: "" }));
    const timer = window.setTimeout(
      () => {
        getDeviceAltaMasivaArticulos({ q: busqueda, empresa, deposito })
          .then((data) => {
            if (!active) return;
            setArticulos({ loading: false, items: Array.isArray(data?.items) ? data.items : [], error: "", buscado: true });
          })
          .catch((e) => {
            if (!active) return;
            setArticulos({
              loading: false,
              items: [],
              error: errorMessage(e, "No se pudo buscar en el catálogo de artículos de Bejerman."),
              buscado: true,
            });
          });
      },
      busqueda ? 300 : 0
    );
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [busqueda, empresa, deposito, articulo]);

  // Con el artículo ya elegido, cambiar el depósito de origen actualiza cuántas unidades tiene ahí.
  useEffect(() => {
    if (!empresa || !articulo || articulo.deposito_consultado === deposito) return undefined;
    let active = true;
    const codigo = articulo.article_code;
    getDeviceAltaMasivaArticulos({ q: codigo, empresa, deposito })
      .then((data) => {
        if (!active) return;
        const igual = (data?.items || []).find((item) => mismoCodigo(item.article_code, codigo));
        setArticulo((prev) =>
          prev && mismoCodigo(prev.article_code, codigo)
            ? { ...prev, stock_origen: igual ? igual.stock_origen : 0, deposito_consultado: deposito }
            : prev
        );
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [empresa, deposito, articulo]);

  const elegirArticulo = (item) => {
    setArticulo({ ...item, deposito_consultado: deposito });
    setManual(false);
    setAsociadoIndex(null);
  };

  const cambiarArticulo = () => {
    setArticulo(null);
    setManual(false);
    setAsociadoIndex(null);
  };

  const varios = modo === "varios";
  const filas = useMemo(
    () => (varios ? parseAltaMasivaText(texto) : altaPropiaUnaFila(serie, mg)),
    [varios, texto, serie, mg]
  );
  const maxFilas = Number(config?.max_filas) || 100;
  const origen = deposito || "VAL";
  const destino = config?.deposito_destino || "STL";
  const empresas = Array.isArray(config?.empresas) ? config.empresas : [];
  const empresaLabel = empresas.find((c) => c.key === empresa)?.label || empresa;
  const modelosAsociados = Array.isArray(articulo?.modelos) ? articulo.modelos : [];
  const seleccion = useMemo(
    () => equipoDelAlta({ articulo, manual, asociadoIndex, tipo, marcaId, modeloId, variante }),
    [articulo, manual, asociadoIndex, tipo, marcaId, modeloId, variante]
  );
  const faltan = [!empresa && "la empresa", ...seleccion.faltan].filter(Boolean);
  const cabeceraCompleta = faltan.length === 0;
  const payload = useMemo(
    () => ({
      empresa,
      stock_deposito: deposito,
      article_code: articulo?.article_code || "",
      article_description: articulo?.nombre || "",
      tipo_equipo: seleccion.equipo?.tipo_equipo || "",
      marca_id: seleccion.equipo?.marca_id || null,
      model_id: seleccion.equipo?.model_id || null,
      variante: seleccion.equipo?.variante || "",
      filas: altaMasivaPayloadRows(filas),
    }),
    [empresa, deposito, articulo?.article_code, articulo?.nombre, seleccion, filas]
  );
  const payloadKey = useMemo(() => JSON.stringify(payload), [payload]);
  const validacionVigente = !!validacion && validadoKey === payloadKey;
  const resumen = validacionVigente ? validacion.resumen : null;
  const cientificas = varios ? filas.filter((fila) => looksLikeScientificNotation(fila.numero_serie)).length : 0;
  const puedeValidar =
    cabeceraCompleta && filas.length > 0 && filas.length <= maxFilas && !validando && !guardando;
  const puedeConfirmar =
    validacionVigente && !!resumen && resumen.total > 0 && resumen.con_error === 0 && !validando && !guardando;
  const ocupado = validando || guardando;

  const validar = async () => {
    if (!puedeValidar) return;
    const key = payloadKey;
    try {
      setValidando(true);
      setError("");
      const data = await postDeviceAltaMasivaValidar(payload);
      setValidacion(data || null);
      setValidadoKey(key);
    } catch (e) {
      setValidacion(null);
      setValidadoKey("");
      setError(errorMessage(e, varios ? "No se pudo validar la lista." : "No se pudo validar el equipo."));
    } finally {
      setValidando(false);
    }
  };

  const confirmar = async () => {
    if (!puedeConfirmar) return;
    const key = payloadKey;
    try {
      setGuardando(true);
      setError("");
      const data = await postDeviceAltaMasiva(payload);
      const hecho = data || { ok: true };
      setResultado(hecho);
      onResultado?.(hecho);
    } catch (e) {
      // Si al confirmar apareció un error nuevo (otro usuario cargó una de las series), el backend
      // devuelve la validación otra vez: se muestra en la tabla y no sólo como un mensaje suelto.
      if (Array.isArray(e?.data?.filas)) {
        setValidacion(e.data);
        setValidadoKey(key);
      }
      setError(errorMessage(e, varios ? "No se pudo dar de alta la lista." : "No se pudo dar de alta el equipo."));
    } finally {
      setGuardando(false);
    }
  };

  const quitarFilasConError = () => {
    if (!validacionVigente) return;
    const lineas = (validacion.filas || [])
      .filter((fila) => (fila.errores || []).length)
      .map((fila) => fila.fila);
    setTexto((prev) => removeAltaMasivaLines(prev, lineas));
  };

  const importarArchivo = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try {
      setImportando(true);
      setError("");
      const cells = await readSpreadsheetFile(file, {
        contexto: "alta_equipos",
        readXls: postLeerPlanillaXls,
      });
      const text = altaMasivaTextFromCells(cells);
      if (!text) {
        setError("El archivo no tiene filas con número de serie y MG.");
        return;
      }
      setTexto(text);
    } catch (e) {
      setError(`No se pudo leer el archivo: ${e?.message || e}`);
    } finally {
      setImportando(false);
    }
  };

  const descargarPlantilla = async () => {
    try {
      await downloadXlsx("alta-equipos-propios.xlsx", [["N/S", "MG"]], {
        sheetName: "Equipos",
        widths: [24, 14],
        textRows: maxFilas,
      });
    } catch (e) {
      setError(`No se pudo generar la plantilla: ${e?.message || e}`);
    }
  };

  const stockLabel = (fila) => {
    if (fila.accion === "transferir") return `${origen} → ${destino}`;
    if (fila.accion === "ya_en_destino") return `Ya en ${destino}`;
    return "-";
  };

  const lote = resultado?.stock_lote || null;

  if (resultado) {
    const creados = Number(resultado.creados) || 0;
    const transferir = Number(resultado.transferir) || 0;
    const yaEnDestino = Number(resultado.ya_en_destino) || 0;
    const equipoAsociado =
      seleccion.modo === "manual" ? equipoManualLabel : equipoTexto(modelosAsociados[asociadoIndex ?? 0]);
    return (
      <div className="space-y-3 text-sm">
        <div className="rounded border border-emerald-300 bg-emerald-50 p-3 text-emerald-900">
          <div className="font-medium">
            {plural(creados, "equipo dado de alta", "equipos dados de alta")}.
          </div>
          <div className="mt-1">
            {transferir > 0
              ? `${plural(transferir, "unidad pasa", "unidades pasan")} de ${lote?.source_deposit || origen} a ${
                  lote?.target_deposit || destino
                } de ${empresaLabel} en un solo lote (${lote?.reference || "-"}).`
              : "No hay stock para mover."}
            {yaEnDestino > 0
              ? ` ${plural(yaEnDestino, "ya estaba", "ya estaban")} en ${destino} de ${empresaLabel}.`
              : ""}
          </div>
          {resultado.mapeo_guardado && (
            <div className="mt-1">
              Quedó guardado que el artículo {resultado.article_code || articulo?.article_code} de {empresaLabel}{" "}
              corresponde a {equipoAsociado || "el equipo elegido"}: la próxima alta de este artículo lo completa
              sola.
            </div>
          )}
        </div>
        {aviso.texto && (
          <div
            className={`rounded border p-2 ${
              ["failed", "error", "sin_destinatarios"].includes(aviso.estado)
                ? "border-amber-300 bg-amber-50 text-amber-900"
                : "border-gray-200 bg-gray-50 text-gray-700"
            }`}
          >
            {aviso.texto}
          </div>
        )}
        <p className="text-gray-600">
          La transferencia corre en segundo plano y se sigue en el panel de Bejerman. Los equipos figuran
          disponibles para alquiler recién cuando termina, y la orden de entrega del alquiler tiene que ir con la
          empresa {empresaLabel}: es donde quedan en {destino}.
        </p>
        <div className="flex justify-end">
          <button
            className="px-3 py-1.5 rounded bg-blue-600 text-white hover:bg-blue-700"
            onClick={() => onDone?.(resultado)}
          >
            Cerrar
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label className="block">
          <div className="text-sm text-gray-700 mb-1">Empresa *</div>
          <select
            className={`border rounded p-2 w-full ${empresa ? "" : "border-amber-400"}`}
            value={empresa}
            onChange={(e) => setEmpresa(e.target.value)}
            disabled={ocupado}
          >
            <option value="">Elegí la empresa</option>
            {empresas.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </select>
        </label>

        <label className="block">
          <div className="text-sm text-gray-700 mb-1">Depósito de origen</div>
          <select
            className="border rounded p-2 w-full"
            value={deposito}
            onChange={(e) => setDeposito(e.target.value)}
            disabled={ocupado}
          >
            {(config?.depositos?.length ? config.depositos : ["VAL"]).map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="text-xs text-gray-600">
        {empresa
          ? `Se buscan en ${origen} de ${empresaLabel} y pasan a ${destino} de ${empresaLabel}, en un solo movimiento.`
          : `Se buscan en ${origen} de la empresa que elijas y pasan a ${destino} de esa misma empresa.`}
      </div>

      <div>
        <div className="text-sm text-gray-700 mb-1">Artículo de Bejerman *</div>
        {!articulo ? (
          <>
            <input
              className="border rounded p-2 w-full"
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
              placeholder={empresa ? "Código o descripción, por ejemplo 1104011 o b30 bmc" : "Elegí la empresa primero"}
              disabled={!empresa || ocupado}
              spellCheck={false}
            />
            {empresa && (
              <>
                <div className="text-xs text-gray-500 mt-1">
                  {busqueda
                    ? "Artículos de equipo que coinciden con lo que escribiste."
                    : `Equipos que hay en ${origen} de ${empresaLabel}. Escribí para buscar cualquier artículo de equipo.`}
                </div>
                {articulos.error && <div className="text-xs text-red-700 mt-1">{articulos.error}</div>}
                <div className="mt-2 border rounded max-h-64 overflow-y-auto divide-y">
                  {articulos.loading && !articulos.items.length && (
                    <div className="p-2 text-sm text-gray-500">Buscando en el catálogo de {empresaLabel}…</div>
                  )}
                  {!articulos.loading && articulos.buscado && !articulos.items.length && !articulos.error && (
                    <div className="p-2 text-sm text-gray-500">
                      {busqueda
                        ? "No hay artículos de equipo que coincidan."
                        : `No hay equipos en ${origen} de ${empresaLabel}.`}
                    </div>
                  )}
                  {articulos.items.map((item) => (
                    <button
                      key={item.article_code}
                      type="button"
                      className="w-full text-left p-2 hover:bg-gray-50 flex items-start justify-between gap-3"
                      onClick={() => elegirArticulo(item)}
                    >
                      <div className="min-w-0">
                        <div className="text-sm">
                          <span className="font-mono font-semibold">{item.article_code}</span> · {item.nombre}
                        </div>
                        {item.detalle && <div className="text-xs text-gray-600">{item.detalle}</div>}
                        <div className="text-xs text-gray-500">
                          {item.modelos?.length
                            ? `En NEXORA: ${item.modelos.map(equipoTexto).join(" / ")}`
                            : "Sin equipo de NEXORA asociado"}
                        </div>
                      </div>
                      <span
                        className={`shrink-0 text-xs px-2 py-0.5 rounded ${
                          item.stock_origen ? "bg-emerald-100 text-emerald-800" : "bg-gray-100 text-gray-600"
                        }`}
                      >
                        {item.stock_origen || 0} en {origen}
                      </span>
                    </button>
                  ))}
                </div>
              </>
            )}
          </>
        ) : (
          <div className="rounded border border-blue-200 bg-blue-50 p-3 space-y-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="text-sm">
                  <span className="font-mono font-semibold">{articulo.article_code}</span> · {articulo.nombre}
                </div>
                {articulo.detalle && <div className="text-xs text-gray-600">{articulo.detalle}</div>}
                <div className={`text-xs mt-0.5 ${articulo.stock_origen ? "text-emerald-800" : "text-amber-700"}`}>
                  {articulo.stock_origen
                    ? `${plural(articulo.stock_origen, "unidad", "unidades")} en ${origen} de ${empresaLabel}.`
                    : `No hay unidades en ${origen} de ${empresaLabel}: sólo se van a poder dar de alta las que ya estén en ${destino}.`}
                </div>
              </div>
              <button
                type="button"
                className="text-sm text-blue-700 underline shrink-0 disabled:opacity-50"
                onClick={cambiarArticulo}
                disabled={ocupado}
              >
                Cambiar
              </button>
            </div>

            <div className="border-t border-blue-200 pt-2">
              <div className="text-xs font-medium text-gray-700 mb-1">Equipo en NEXORA</div>
              {seleccion.modo === "asociado" ? (
                <div className="space-y-1">
                  {modelosAsociados.length === 1 ? (
                    <div className="text-sm">
                      {equipoTexto(modelosAsociados[0])}
                      {!modelosAsociados[0].confirmado && (
                        <span className="text-xs text-gray-500"> (asociación automática)</span>
                      )}
                    </div>
                  ) : (
                    modelosAsociados.map((modelo, index) => (
                      <label key={`${modelo.model_id}-${modelo.variante}`} className="flex items-center gap-2 text-sm">
                        <input
                          type="radio"
                          name="alta-propios-equipo-asociado"
                          checked={asociadoIndex === index}
                          onChange={() => setAsociadoIndex(index)}
                          disabled={ocupado}
                        />
                        {equipoTexto(modelo)}
                        {!modelo.confirmado && <span className="text-xs text-gray-500">(asociación automática)</span>}
                      </label>
                    ))
                  )}
                  <button
                    type="button"
                    className="text-xs text-blue-700 underline disabled:opacity-50"
                    onClick={() => setManual(true)}
                    disabled={ocupado}
                  >
                    Es otro equipo: elegirlo a mano
                  </button>
                </div>
              ) : (
                <div className="space-y-2">
                  <div className="text-xs text-gray-700">
                    {modelosAsociados.length
                      ? `Elegí el equipo a mano. Si ese modelo todavía no tiene artículo asociado en ${empresaLabel}, queda asociado al ${articulo.article_code}.`
                      : `Este artículo todavía no tiene un equipo de NEXORA asociado en ${empresaLabel}. Indicá a cuál corresponde: queda guardado para las próximas altas.`}
                  </div>
                  {children}
                  {modelosAsociados.length > 0 && (
                    <button
                      type="button"
                      className="text-xs text-blue-700 underline disabled:opacity-50"
                      onClick={() => setManual(false)}
                      disabled={ocupado}
                    >
                      Usar el equipo asociado
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-4 text-sm">
        <span className="text-gray-700">Cantidad</span>
        <label className="inline-flex items-center gap-2">
          <input
            type="radio"
            name="alta-propios-modo"
            checked={!varios}
            onChange={() => setModo("uno")}
            disabled={guardando}
          />
          Un equipo
        </label>
        <label className="inline-flex items-center gap-2">
          <input
            type="radio"
            name="alta-propios-modo"
            checked={varios}
            onChange={() => setModo("varios")}
            disabled={guardando}
          />
          Varios (lista de N/S y MG)
        </label>
      </div>

      {!varios ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="block">
            <div className="text-sm text-gray-700 mb-1">Número de serie *</div>
            <input
              className="border rounded p-2 w-full font-mono"
              value={serie}
              onChange={(e) => setSerie(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  mgRef.current?.focus();
                }
              }}
              disabled={guardando}
              spellCheck={false}
            />
          </label>
          <label className="block">
            <div className="text-sm text-gray-700 mb-1">Número interno (MG) *</div>
            <input
              ref={mgRef}
              className="border rounded p-2 w-full"
              value={mg}
              onChange={(e) => setMg(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  validar();
                }
              }}
              placeholder="MG 1234"
              disabled={guardando}
              spellCheck={false}
            />
          </label>
        </div>
      ) : (
        <div>
          <div className="flex flex-wrap items-end justify-between gap-2 mb-1">
            <div className="text-sm text-gray-700">Números de serie y MG *</div>
            <div className="flex items-center gap-3 text-sm">
              <label
                className={`text-blue-700 underline cursor-pointer ${
                  importando || guardando ? "opacity-50 pointer-events-none" : ""
                }`}
              >
                {importando ? "Leyendo archivo…" : "Subir Excel o CSV"}
                <input
                  type="file"
                  accept=".xlsx,.xls,.csv,text/csv"
                  className="hidden"
                  onChange={importarArchivo}
                  disabled={importando || guardando}
                />
              </label>
              <button type="button" className="text-blue-700 underline" onClick={descargarPlantilla}>
                Descargar plantilla
              </button>
            </div>
          </div>
          <textarea
            className="border rounded p-2 w-full font-mono text-sm"
            rows={8}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            placeholder={"Pegá dos columnas desde Excel: N/S y MG\nE21BE708153    MG 9525\nE21BE708154    MG 9526"}
            disabled={guardando}
            spellCheck={false}
          />
          <div className="text-xs text-gray-500 mt-1">
            {plural(filas.length, "fila", "filas")} · máximo {maxFilas} por alta. Una fila por equipo: la serie y su
            MG, separados por tab, punto y coma o coma. Todos del mismo artículo.
          </div>
          {filas.length > maxFilas && (
            <div className="text-xs text-red-600 mt-1">
              La lista pasa el máximo de {maxFilas} equipos: dividila en varias altas.
            </div>
          )}
          {cientificas > 0 && (
            <div className="text-xs text-amber-700 mt-1">
              {plural(cientificas, "serie parece convertida", "series parecen convertidas")} por Excel a notación
              científica (por ejemplo 2,1E+11): esas series ya no son las originales.
            </div>
          )}
        </div>
      )}

      {!cabeceraCompleta && (
        <div className="text-xs text-amber-700">Para validar falta elegir {enumerar(faltan)}.</div>
      )}

      {validacion && !validacionVigente && (
        <div className="text-xs text-amber-700">
          {varios ? "La lista" : "El equipo"} o el artículo cambiaron desde la última validación: volvé a validar.
        </div>
      )}

      {validacionVigente && resumen && (
        <div>
          {varios && (
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2 text-sm">
              <div>
                <span className="font-medium text-emerald-700">
                  {plural(resumen.ok, "fila sin error", "filas sin error")}
                </span>
                {resumen.con_error > 0 && (
                  <span className="font-medium text-red-700"> · {resumen.con_error} con error</span>
                )}
                <span className="text-gray-600">
                  {" "}
                  · {resumen.transferir} de {origen} a {destino}
                </span>
                {resumen.ya_en_destino > 0 && (
                  <span className="text-gray-600">
                    {" "}
                    · {resumen.ya_en_destino} ya en {destino}
                  </span>
                )}
              </div>
              {resumen.con_error > 0 && (
                <button type="button" className="text-sm text-blue-700 underline" onClick={quitarFilasConError}>
                  {resumen.con_error === 1
                    ? "Quitar la fila con error"
                    : `Quitar las ${resumen.con_error} filas con error`}
                </button>
              )}
            </div>
          )}
          <div className="text-xs text-gray-600 mb-1">Stock consultado en Bejerman, empresa {empresaLabel}.</div>
          <div className="border rounded overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-left text-xs text-gray-600">
                <tr>
                  {varios && <th className="px-2 py-1">Fila</th>}
                  <th className="px-2 py-1">N/S</th>
                  <th className="px-2 py-1">MG</th>
                  <th className="px-2 py-1">Stock</th>
                  <th className="px-2 py-1">Estado</th>
                </tr>
              </thead>
              <tbody>
                {(validacion.filas || []).map((fila) => (
                  <tr
                    key={`${fila.fila}-${fila.numero_serie}`}
                    className={`border-t align-top ${fila.errores?.length ? "bg-red-50" : ""}`}
                  >
                    {varios && <td className="px-2 py-1 text-gray-500">{fila.fila}</td>}
                    <td className="px-2 py-1 font-mono">{fila.numero_serie || "-"}</td>
                    <td className="px-2 py-1 whitespace-nowrap">{fila.numero_interno || "-"}</td>
                    <td className="px-2 py-1 whitespace-nowrap">
                      {stockLabel(fila)}
                      {fila.article_code ? <div className="text-xs text-gray-500">Art. {fila.article_code}</div> : null}
                    </td>
                    <td className="px-2 py-1">
                      {fila.errores?.length ? (
                        fila.errores.map((mensaje, i) => (
                          <div key={`e${i}`} className="text-red-700">
                            {mensaje}
                          </div>
                        ))
                      ) : (
                        <div className="text-emerald-700">OK</div>
                      )}
                      {(fila.avisos || []).map((mensaje, i) => (
                        <div key={`a${i}`} className="text-xs text-amber-700">
                          {mensaje}
                        </div>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* El error va junto a los botones: es la respuesta a "Validar" o "Dar de alta", y arriba de todo
          quedaba fuera de la vista con el modal desplazado hasta el final. */}
      {error && <div className="bg-red-100 border border-red-300 text-red-800 rounded p-2 text-sm">{error}</div>}

      <div className="flex flex-wrap items-center justify-end gap-2">
        <button className="px-3 py-1.5 rounded border" onClick={onCancel} disabled={guardando}>
          Cancelar
        </button>
        <button
          className="px-3 py-1.5 rounded border border-blue-600 text-blue-700 hover:bg-blue-50 disabled:opacity-50"
          onClick={validar}
          disabled={!puedeValidar}
        >
          {validando ? "Validando…" : "Validar"}
        </button>
        <button
          className="px-3 py-1.5 rounded bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50"
          onClick={confirmar}
          disabled={!puedeConfirmar}
        >
          {guardando
            ? "Dando de alta…"
            : puedeConfirmar
              ? `Dar de alta ${plural(resumen.ok, "equipo", "equipos")}`
              : "Dar de alta"}
        </button>
      </div>
    </div>
  );
}
