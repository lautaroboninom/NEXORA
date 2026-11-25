import test from "node:test";
import assert from "node:assert/strict";
import {
  equipmentIdentityKey,
  equipmentKeyOf,
  findDuplicateEquipmentIndex,
  findStagedEquipmentIndex,
  withReingresoConfirmado,
  normalizeEquipmentType,
  existingEquipmentContext,
  withoutExistingEquipment,
  withEquipmentIdentifier,
  equipmentTypeForIngreso,
  equipmentPayloadForIngreso,
  equipmentTypeOptions,
  equipmentLookupMatches,
  equipmentTypeResetMode,
  clienteDelRemitoFijo,
  mismoCliente,
  avisoClienteDistintoDelRemito,
} from "./ingreso-equipos.js";

const equipo = ({ serial = "", interno = "", tipo = "", id = "x" } = {}) => ({
  id,
  payload: { equipo: { numero_serie: serial, numero_interno: interno } },
  editor: { tipoSel: tipo },
});

test("el CPAP y su humidificador comparten serie pero no son el mismo equipo", () => {
  const cpap = equipo({ id: "1", serial: "y662125150133", tipo: "CPAP" });
  const humidificador = equipo({ id: "2", serial: "y662125150133", tipo: "Calentador humidificador" });

  assert.notEqual(equipmentIdentityKey(cpap), equipmentIdentityKey(humidificador));
  assert.equal(findDuplicateEquipmentIndex([cpap], humidificador), -1);
});

test("la serie compartida distingue cualquier tipo de equipo en el remito y en el bloqueo", () => {
  const tipos = ["Monitor multiparamétrico", "Bomba de infusión", "Concentrador de oxígeno"];
  const lista = tipos.map((tipo, index) => equipo({ id: String(index), serial: "SN-123", tipo }));

  assert.equal(new Set(lista.map(equipmentIdentityKey)).size, tipos.length);
  for (let index = 0; index < tipos.length; index += 1) {
    const candidate = equipo({ id: "nuevo", serial: "sn123", tipo: tipos[index] });
    assert.equal(findDuplicateEquipmentIndex(lista, candidate), index);
    assert.equal(findDuplicateEquipmentIndex(lista.filter((_, i) => i !== index), candidate), -1);
    assert.equal(equipmentIdentityKey(candidate), equipmentKeyOf({ numero_serie: "SN-123", tipo_equipo: tipos[index] }));
  }
});

test("el mismo equipo cargado dos veces sí se detecta, aunque cambie el formato de la serie", () => {
  const primero = equipo({ id: "1", serial: "y662125150133", tipo: "CPAP" });
  const repetido = equipo({ id: "2", serial: " Y6621-2515 0133 ", tipo: "cpap" });

  assert.equal(findDuplicateEquipmentIndex([primero], repetido), 0);
});

test("editar un equipo ya cargado no choca contra sí mismo", () => {
  const cargado = equipo({ id: "1", serial: "SN-1", tipo: "CPAP" });
  const editado = equipo({ id: "1", serial: "SN-1", tipo: "CPAP" });

  assert.equal(findDuplicateEquipmentIndex([cargado], editado), -1);
});

test("sin serie, la identidad usa el número interno", () => {
  const mg = equipo({ id: "1", interno: "MG 0123", tipo: "Concentrador" });
  const mismoMg = equipo({ id: "2", interno: "mg0123", tipo: "Concentrador" });
  const otroTipo = equipo({ id: "3", interno: "MG 0123", tipo: "Humidificador" });

  assert.equal(findDuplicateEquipmentIndex([mg], mismoMg), 0);
  assert.equal(findDuplicateEquipmentIndex([mg], otroTipo), -1);
});

test("un equipo sin identificador no bloquea la carga de otros", () => {
  const sinDatos = equipo({ id: "1", tipo: "CPAP" });
  const otroSinDatos = equipo({ id: "2", tipo: "CPAP" });

  assert.equal(equipmentIdentityKey(sinDatos), "");
  assert.equal(findDuplicateEquipmentIndex([sinDatos], otroSinDatos), -1);
});

test("el índice devuelto sirve para nombrar el equipo que choca", () => {
  const lista = [
    equipo({ id: "1", serial: "SN-A", tipo: "CPAP" }),
    equipo({ id: "2", serial: "SN-B", tipo: "CPAP" }),
    equipo({ id: "3", serial: "SN-C", tipo: "CPAP" }),
  ];

  assert.equal(findDuplicateEquipmentIndex(lista, equipo({ id: "4", serial: "SN-C", tipo: "CPAP" })), 2);
});

test("el tipo del payload manda sobre el del selector", () => {
  // El backend estampa en el equipo el tipo del modelo elegido, no el del selector: si el
  // operador dejó el selector en CPAP pero eligió un modelo de humidificador, la identidad
  // que vale es la del modelo.
  const item = {
    id: "1",
    payload: { equipo: { numero_serie: "SN-1", tipo_equipo: "Calentador humidificador" } },
    editor: { tipoSel: "CPAP" },
  };
  const cpap = equipo({ id: "2", serial: "SN-1", tipo: "CPAP" });

  assert.equal(findDuplicateEquipmentIndex([item], cpap), -1);
});

test("el humidificador ve al CPAP que ya está en la lista, pero no al revés que a sí mismo", () => {
  const cpap = equipo({ id: "1", serial: "SN-9", tipo: "CPAP" });
  const lista = [cpap];

  assert.equal(findStagedEquipmentIndex(lista, { numero_serie: "sn9", tipo_equipo: "cpap" }), 0);
  assert.equal(findStagedEquipmentIndex(lista, { numero_serie: "SN-9", tipo_equipo: "Calentador humidificador" }), -1);
  assert.equal(findStagedEquipmentIndex(lista, { numero_serie: "SN-9", tipo_equipo: "CPAP" }, { skipItemId: "1" }), -1);
});

test("la clave del bloqueo 'ya ingresado hoy' sigue al equipo que hay en pantalla", () => {
  // El aviso lo dispara el autocompletado sobre el equipo de la base; tiene que seguir
  // valiendo si el operador escribe la serie de otra forma, y caerse si cambia el tipo.
  const bloqueo = equipmentKeyOf({ numero_serie: "S12BEA05013", tipo_equipo: "Concentrador de oxígeno" });

  assert.equal(
    equipmentKeyOf({ numero_serie: " s12bea-05013 ", tipo_equipo: "concentrador de oxígeno" }),
    bloqueo,
  );
  assert.notEqual(
    equipmentKeyOf({ numero_serie: "S12BEA05013", tipo_equipo: "Calentador humidificador" }),
    bloqueo,
  );
  assert.notEqual(equipmentKeyOf({ numero_serie: "S12BEA05014", tipo_equipo: "Concentrador de oxígeno" }), bloqueo);
});

test("sin número no hay clave: el bloqueo no puede quedarse pegado a un formulario vacío", () => {
  assert.equal(equipmentKeyOf({ tipo_equipo: "CPAP" }), "");
  assert.equal(equipmentKeyOf({}), "");
  assert.equal(equipmentKeyOf(), "");
});

test("la identidad de la lista y la clave suelta son la misma cuenta", () => {
  const item = {
    id: "1",
    payload: { equipo: { numero_serie: "SN-1", tipo_equipo: "CPAP" } },
  };

  assert.equal(equipmentIdentityKey(item), equipmentKeyOf({ numero_serie: "sn1", tipo_equipo: "cpap" }));
});

test("la confirmación de 'salió y volvió' viaja sólo en el equipo confirmado", () => {
  // El caso del 19/10/2026: el CPAP y su calentador comparten serie. Confirmar el reingreso de
  // uno no puede confirmar el del otro, que tiene su propia OS abierta.
  const cpap = { equipo: { numero_serie: "Y662125180022", tipo_equipo: "Auto CPAP" }, motivo: "reparacion" };
  const calentador = { equipo: { numero_serie: "Y662125180022", tipo_equipo: "Calentador humidificador" } };
  const confirmados = {
    [equipmentKeyOf({ numero_serie: "y662125180022", tipo_equipo: "auto cpap" })]: 29880,
  };

  assert.equal(withReingresoConfirmado(cpap, confirmados).equipo.reingreso_os_abierta_confirmada, 29880);
  assert.equal(withReingresoConfirmado(cpap, confirmados).motivo, "reparacion");
  assert.equal("reingreso_os_abierta_confirmada" in withReingresoConfirmado(calentador, confirmados).equipo, false);
});

test("una confirmación que ya no corresponde se saca, y el payload guardado no se toca", () => {
  const guardado = {
    equipo: { numero_serie: "SN-1", tipo_equipo: "CPAP", reingreso_os_abierta_confirmada: 123 },
  };

  const enviado = withReingresoConfirmado(guardado, {});

  assert.equal("reingreso_os_abierta_confirmada" in enviado.equipo, false);
  assert.equal(guardado.equipo.reingreso_os_abierta_confirmada, 123);
  assert.equal(withReingresoConfirmado({ motivo: "x" }, {}).motivo, "x");
});

test("sin serie, la confirmación sigue al número interno", () => {
  const mg = { equipo: { numero_serie: "", numero_interno: "mg 7359", tipo_equipo: "Concentrador" } };
  const confirmados = {
    [equipmentKeyOf({ numero_interno: "MG 7359", tipo_equipo: "Concentrador" })]: 28719,
  };

  assert.equal(withReingresoConfirmado(mg, confirmados).equipo.reingreso_os_abierta_confirmada, 28719);
});

const existingMonitor = () => {
  const device = {
    id: 17095, marca_id: 8, model_id: 93, tipo_equipo: "Monitor multiparamétrico",
    numero_serie: "M15B11090004", numero_interno: "MG 3358",
  };
  return {
    marca_id: "8", modelo_id: "93", numero_serie: device.numero_serie,
    numero_interno: device.numero_interno, garantia: false,
    ...existingEquipmentContext(device),
  };
};

test("un equipo elegido conserva su ID y tipo histórico aunque el modelo tenga otro texto", () => {
  const equipment = existingMonitor();
  const models = [{ id: 93, tipo_equipo: "multiparametrico" }];
  const payload = equipmentPayloadForIngreso(equipment, models, "Monitor multiparamétrico");
  assert.equal(payload.device_id, 17095);
  assert.equal(payload.tipo_equipo, "Monitor multiparamétrico");
  assert.equal("device_context" in payload, false);
  assert.equal(equipmentPayloadForIngreso(JSON.parse(JSON.stringify(equipment)), models, "Monitor multiparamétrico").device_id, 17095);
});

test("la referencia existente tolera cambios de formato de serie o MG, y se pierde ante otro identificador", () => {
  const equipment = existingMonitor();
  assert.equal(withEquipmentIdentifier(equipment, "numero_serie", " m15b-1109 0004 ").device_id, 17095);
  assert.equal(withEquipmentIdentifier(equipment, "numero_interno", "mg3358").device_id, 17095);
  assert.equal(withEquipmentIdentifier(equipment, "numero_serie", "M15B11090005").device_id, undefined);
  assert.equal(withEquipmentIdentifier(equipment, "numero_interno", "MG 3359").device_id, undefined);
  assert.equal(withEquipmentIdentifier(equipment, "numero_serie", "").device_context, undefined);
});

test("elegir otro modelo deja visible el cambio para que la API valide la ficha existente", () => {
  const equipment = { ...existingMonitor(), modelo_id: "94" };
  const payload = equipmentPayloadForIngreso(equipment, [{ id: 94, tipo_equipo: "Bomba de infusión" }], "Monitor multiparamétrico");
  assert.equal(payload.device_id, 17095);
  assert.equal(payload.modelo_id, 94);
  assert.equal(payload.tipo_equipo, "Bomba de infusión");
});

test("declarar un accesorio con igual serie elimina la referencia al equipo principal", () => {
  const equipment = withoutExistingEquipment(existingMonitor());
  const payload = equipmentPayloadForIngreso({ ...equipment, modelo_id: "94", numero_interno: "" }, [
    { id: 94, tipo_equipo: "Calentador humidificador" },
  ], "Calentador humidificador", true);
  assert.equal(payload.device_id, undefined);
  assert.equal(payload.numero_serie, "M15B11090004");
  assert.equal(payload.otro_equipo_mismo_ns, true);
  assert.equal(payload.tipo_equipo, "Calentador humidificador");
});

test("tildes, capitalización y espacios no cambian la identidad; tipos diferentes sí", () => {
  assert.equal(normalizeEquipmentType("  MONITOR   MULTIPARAMÉTRICO  "), "monitor multiparametrico");
  const first = equipo({ id: "a", serial: "M15B11090004", tipo: "Monitor multiparamétrico" });
  const second = equipo({ id: "b", serial: "M15B11090004", tipo: "MONITOR  MULTIPARAMETRICO" });
  assert.equal(findDuplicateEquipmentIndex([first], second), 0);
  assert.notEqual(normalizeEquipmentType("Monitor multiparamétrico"), normalizeEquipmentType("multiparametrico"));
  assert.equal(equipmentTypeForIngreso(existingMonitor(), [], "MONITOR MULTIPARAMETRICO"), "Monitor multiparamétrico");
});

test("el selector incluye el tipo histórico exacto y no duplica variantes ortográficas", () => {
  assert.deepEqual(equipmentTypeOptions(["MONITOR MULTIPARAMETRICO", "CPAP"], "Monitor multiparamétrico"), ["Monitor multiparamétrico", "CPAP"]);
});

test("una respuesta de búsqueda sólo se aplica si sigue vigente el código y el campo consultado", () => {
  const request = { source: "serie", code: "M15B11090004" };
  assert.equal(equipmentLookupMatches(request, { source: "serie", equipo: { numero_serie: "m15b-1109 0004" } }), true);
  assert.equal(equipmentLookupMatches(request, { source: "serie", equipo: { numero_serie: "M15B11090005" } }), false);
  assert.equal(equipmentLookupMatches(request, { source: "interno", equipo: { numero_serie: request.code } }), false);
  assert.equal(equipmentLookupMatches(request, { source: "serie", equipo: { numero_serie: "" } }), false);
});

test("seleccionar la misma ficha dos veces no evade el control con distinto texto de tipo", () => {
  const first = { id: "a", payload: { equipo: { device_id: 17095, numero_serie: "M15B11090004", tipo_equipo: "Monitor multiparamétrico" } } };
  const duplicate = { id: "b", payload: { equipo: { device_id: 17095, numero_serie: "M15B11090004", tipo_equipo: "multiparametrico" } } };
  assert.equal(findDuplicateEquipmentIndex([first], duplicate), 0);
  assert.equal(findStagedEquipmentIndex([first], { id: 17095, numero_serie: "M15B11090004", tipo_equipo: "multiparametrico" }), 0);
});

test("la precarga QR espera el tipo nuevo sin borrar la marca del render anterior", () => {
  const qrType = "Monitor multiparamétrico";
  assert.equal(equipmentTypeResetMode("", qrType), "wait");
  assert.equal(equipmentTypeResetMode(qrType, qrType), "preserve");
  // React puede repetir el efecto antes de que otra interacción cambie el tipo.
  assert.equal(equipmentTypeResetMode(qrType, qrType), "preserve");
  assert.equal(equipmentTypeResetMode("MONITOR MULTIPARAMETRICO", qrType), "preserve");
});

test("restaurar un renglón del lote conserva su tipo y cambiarlo a mano reinicia la selección", () => {
  assert.equal(equipmentTypeResetMode("CPAP", "Calentador humidificador"), "wait");
  assert.equal(equipmentTypeResetMode("Calentador humidificador", "Calentador humidificador"), "preserve");
  assert.equal(equipmentTypeResetMode("CPAP", null), "reset");
  assert.equal(equipmentTypeResetMode("", null), "reset");
});

const SIMPLE = { id: 1598, razon_social: "SIMPLE SALUD SA", cod_empresa: "SIMPLE" };
const SIED = { id: 194, razon_social: "SIED SERVICIO INTEGRAL DOMICILIARIO SRL", cod_empresa: "SIED" };

test("con equipos cargados, el cliente del remito queda fijo (OS 29957, 16/11/2026)", () => {
  // El MG 1490, alquilado a SIMPLE SALUD, ya está en la lista; el operador busca el S 1403,
  // cuya ficha estaba a nombre de SIED. Antes el cliente del remito pasaba a SIED sin aviso.
  const mg1490 = equipo({ id: "1", interno: "MG 1490", serial: "5136295", tipo: "Concentrador de oxígeno" });
  assert.equal(clienteDelRemitoFijo([mg1490], SIMPLE), true);

  const aviso = avisoClienteDistintoDelRemito(SIMPLE, SIED);
  assert.match(aviso, /a nombre de SIED SERVICIO INTEGRAL DOMICILIARIO SRL/);
  assert.match(aviso, /es para SIMPLE SALUD SA/);
  assert.match(aviso, /no se cambió/);
});

test("al revés, el equipo alquilado a otro cliente se avisa como alquiler", () => {
  const aviso = avisoClienteDistintoDelRemito(SIED, SIMPLE, { alquilado: true });
  assert.match(aviso, /figura alquilado a SIMPLE SALUD SA/);
  assert.match(aviso, /es para SIED SERVICIO INTEGRAL DOMICILIARIO SRL/);
  assert.match(aviso, /otro, a nombre de\s+SIMPLE SALUD SA/);
});

test("sin equipos en la lista, o editando el único, el autocompletado sigue proponiendo el cliente", () => {
  const unico = equipo({ id: "1", serial: "SN-1", tipo: "CPAP" });
  assert.equal(clienteDelRemitoFijo([], SIMPLE), false);
  assert.equal(clienteDelRemitoFijo([unico], SIMPLE, { editingItemId: "1" }), false);
  assert.equal(clienteDelRemitoFijo([unico], { id: null, razon_social: "", cod_empresa: "" }), false);
});

test("el mismo cliente no genera aviso, aunque venga escrito distinto", () => {
  assert.equal(mismoCliente(SIMPLE, { id: 1598, razon_social: "otro texto" }), true);
  assert.equal(mismoCliente(SIMPLE, { razon_social: "Simple  Salud S.A." }), true);
  assert.equal(mismoCliente(SIMPLE, SIED), false);
  assert.equal(mismoCliente({ razon_social: "SIMPLE SALUD SA" }, { razon_social: "simple salud sa" }), true);
  assert.equal(mismoCliente({ cod_empresa: "SIMPLE" }, { cod_empresa: "simple" }), true);
  assert.equal(avisoClienteDistintoDelRemito(SIMPLE, { id: 1598, razon_social: "SIMPLE SALUD SA" }), "");
  assert.equal(avisoClienteDistintoDelRemito(SIMPLE, { id: null, razon_social: "", cod_empresa: "" }), "");
});
