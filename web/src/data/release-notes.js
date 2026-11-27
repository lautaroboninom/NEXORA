// Agregar cada actualización al principio, con un ID nuevo. No reutilizar IDs.
// El mensaje viaja con la versión instalada y se muestra después de iniciar sesión.
export const RELEASE_NOTES = [
  {
    id: "2026.11.27.2",
    date: "2026-11-27",
    title: "Trazabilidad y seguimiento de mantenimientos preventivos",
    intro: "La agenda identifica vencimientos y planes sin fecha. La hoja de servicio permite confirmar qué tareas preventivas se completaron en una OS, y las visitas institucionales dejan seguimientos cuando algún equipo queda pendiente.",
    sections: [
      {
        title: "En la hoja de servicio",
        items: [
          "Con una OS terminada y trabajo realizado registrado, se puede asociar la tarea a una obligación del plan preventivo del equipo.",
          "El registro conserva la OS, la fecha y la evidencia de trabajo; se puede decidir por obligación si también se actualiza su próximo vencimiento.",
          "Diagnosticar una orden o corregir su fecha de servicio ya no adelanta el calendario preventivo por sí solo.",
        ],
      },
      {
        title: "En Instituciones",
        items: [
          "Al finalizar una visita, los equipos pendientes o que no se pudieron revisar aparecen en Seguimientos pendientes.",
          "Cada seguimiento se puede asignar, programar y resolver. Un resultado OK queda registrado como cumplimiento preventivo.",
        ],
      },
      {
        title: "En Equipos y los avisos",
        items: [
          "Cuando un repuesto no tiene fecha, la agenda mantiene visible el vencimiento del control general del equipo.",
          "Los planes que todavía no tienen fecha aparecen como «Sin fecha» para facilitar su revisión.",
          "Los contadores reflejan el total de la agenda aunque se aplique un filtro por estado.",
          "Al editar un plan se conservan las observaciones ya cargadas.",
          "Los vencimientos del tablero consideran también la fecha individual de cada repuesto.",
          "Los correos de vencidos y próximos respetan la preferencia de cada tipo de aviso y se envían por separado.",
        ],
      },
    ],
  },
  {
    id: "2026.11.27.1",
    date: "2026-11-27",
    title: "Repuestos que se miden por largo: carga en centímetros",
    intro: "Los repuestos que se compran por metro, como las tubuladuras, se cargan en centímetros en la orden de servicio. El presupuesto y los comprobantes muestran el largo usado.",
    sections: [
      {
        title: "En el diagnóstico",
        items: [
          "Al elegir un repuesto que se mide por largo, la cantidad se indica en centímetros. Mientras falte el largo, la carga no se guarda ni se puede enviar a presupuestar.",
          "Si ese repuesto ya está en la lista, se corrige el largo en su renglón en lugar de sumar una unidad.",
          "Al solicitar el alta de un repuesto que no está en el catálogo, podés pedirlo por unidades o por centímetros de largo.",
        ],
      },
      {
        title: "Al resolver una solicitud de alta",
        items: [
          "La solicitud muestra lo que pidió el técnico. Si vinculás un repuesto que se mide por largo y la solicitud venía en unidades, indicá cuántos centímetros se agregan a la orden.",
          "Al crear un repuesto nuevo se elige su unidad de medida: unidades, metros o kilos.",
        ],
      },
      {
        title: "En el presupuesto, el catálogo y los comprobantes",
        items: [
          "El presupuesto, la orden de salida y el aviso a Cobranzas muestran el largo, por ejemplo «7 cm». El precio de estos repuestos es por metro.",
          "En Repuestos, el stock de estos artículos se muestra en metros, igual que en Bejerman.",
        ],
      },
    ],
  },
  {
    id: "2026.11.26.2",
    date: "2026-11-26",
    title: "Bajas de alquiler: el equipo se descuenta de la cuenta del cliente",
    intro: "Cuando se emite o se registra la devolución de un equipo alquilado (RDA), la consulta de equipos alquilados por cliente lo descuenta y el equipo deja de figurar en poder del cliente.",
    sections: [
      {
        title: "Al emitir o registrar un RDA",
        items: [
          "Los RDA del talonario manual que se registran desde «Nuevo ingreso» ahora actualizan el stock igual que los emitidos. Antes quedaban registrados sin stock y la consulta de Cobranzas no los contaba.",
          "El remito usa la misma descripción con la que el equipo salió en alquiler, aunque la ficha del equipo nombre el modelo de otra forma. No hace falta hacer nada distinto.",
          "Si en ese momento no se puede consultar el remito de alquiler en Bejerman, el RDA no se emite y aparece un aviso para reintentar en unos minutos. Así se evita una devolución que no descuente el equipo.",
        ],
      },
    ],
  },
  {
    id: "2026.11.26.1",
    date: "2026-11-26",
    title: "Devoluciones de demo: regreso a Ventas",
    intro: "Los equipos que vuelven de una demo o ingresan con RDN son propios y ya no aparecen en «Listos para liberar» ni en «Listos para retiro».",
    sections: [
      {
        title: "Al terminar la revisión técnica",
        items: [
          "Al marcar «Reparado» o «Controlado sin defecto», aparece un aviso para llevar el equipo al sector Ventas y dejarlo disponible para una nueva demo o para su venta.",
          "Si el equipo fue reparado, el presupuesto pendiente sigue en «Pendientes de presupuesto». Si quedó «Controlado sin defecto», no aparece en esa cola.",
          "Cuando se registra una venta, el equipo continúa por el circuito de entrega al comprador.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.10",
    date: "2026-11-25",
    title: "Estado obligatorio de las fajas al ingresar un equipo",
    intro: "Al ingresar un equipo, tenés que elegir si las fajas están «OK» o «Abiertas». Ninguna opción aparece preseleccionada.",
    sections: [
      {
        title: "En Equipos en remito",
        items: [
          "Elegí «OK» o «Abiertas» antes de agregar cada equipo a la lista. La emisión del remito también exige que cada equipo tenga una opción elegida.",
          "La lista muestra el estado seleccionado para que puedas revisarlo antes de emitir o registrar el remito.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.9",
    date: "2026-11-25",
    title: "Lotes y números de serie en la carga técnica",
    intro: "Los técnicos pueden registrar la identificación de cada repuesto que cambian para conservar su trazabilidad junto con la reparación.",
    sections: [
      {
        title: "En Repuestos cambiados",
        items: [
          "Cada repuesto tiene un campo «Lote o N.º de serie». Se puede completar siempre que haga falta.",
          "Si el repuesto controla lote o número de serie, el dato es obligatorio antes de marcarlo como instalado.",
          "La identificación queda incluida en los trabajos realizados de la orden.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.8",
    date: "2026-11-25",
    title: "Remitos de venta a consumidores finales",
    intro: "Los remitos de las órdenes de entrega para clientes consumidores finales ya se emiten. Antes Bejerman los rechazaba con el aviso «Se ha superado el Máximo para Ajustar diferencias».",
    sections: [
      {
        title: "En Órdenes de entrega",
        items: [
          "Si una orden quedó con ese aviso, tocá «Reintentar» y el remito se emite.",
          "El total del remito y de la factura no cambia: el precio de cada renglón figura con el IVA incluido, como ya pasaba con los clientes exentos y monotributistas.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.7",
    date: "2026-11-25",
    title: "Equipos con ficha que no se podían ingresar",
    intro: "Algunos equipos que ya tenían ficha no se podían ingresar: la validación del remito decía que los datos no coincidían aunque se hubieran autocompletado. Eso ya no pasa, y cuando algo realmente no coincide, el aviso dice qué es.",
    sections: [
      {
        title: "En Nuevo ingreso",
        items: [
          "Un equipo autocompletado desde su ficha se valida sin trabas, aunque su modelo figure en el catálogo con otro tipo de equipo o con otra marca. Pasaba, por ejemplo, con CPAP cuyo modelo está cargado como humidificador.",
          "Un equipo que ya tiene ficha se reconoce por su número de serie y su modelo aunque se cargue sin número interno, en lugar de crear una ficha repetida.",
          "Cuando un dato no coincide con la ficha, el aviso muestra cuál es y qué dice la ficha. Por ejemplo: «Modelo: la ficha dice CPAP G1 y en este ingreso se eligió otro modelo».",
          "El aviso explica cómo seguir, tiene un botón para abrir la ficha del equipo y ya no muestra nombres técnicos.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.6",
    date: "2026-11-25",
    title: "Elegí qué trabajos se cobran en el presupuesto",
    intro: "En el cobro por trabajos ahora tildás qué se cobra y le ponés el precio a cada trabajo. Las órdenes sin falla se presupuestan en la misma pantalla que una reparación.",
    sections: [
      {
        title: "Cobro por trabajos",
        items: [
          "Cada trabajo realizado tiene una casilla: si la tildás, se cobra con el precio que escribas; si no, figura sin cargo.",
          "Si no tildás ningún trabajo, el presupuesto cobra solo los repuestos.",
          "En una reparación, de entrada se cobran todos los trabajos, como hasta ahora.",
        ],
      },
      {
        title: "Órdenes sin falla (controlado sin defecto)",
        items: [
          "La pestaña Presupuesto ya no cambia: se ven las dos formas de cobro, por horas y por trabajos, como en cualquier reparación.",
          "El cobro por trabajos suma el renglón «Diagnóstico y limpieza» con la tarifa general, tildado de entrada. Podés cambiarle el importe para esa orden o destildarlo para no cobrarlo.",
          "Si además se hizo una calibración, un mantenimiento preventivo u otro trabajo, tildalo y ponele el precio.",
        ],
      },
      {
        title: "Bonificar reparación",
        items: [
          "La opción está en la sección Mano de obra, arriba de las formas de cobro. Si el equipo tiene garantía de fábrica o de reparación, lo indica ahí mismo.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.5",
    date: "2026-11-25",
    title: "Listas de sugerencias más claras",
    intro: "Las listas que se despliegan al escribir en un campo ahora se ven igual en todo el sistema: claras, legibles y con el texto completo.",
    sections: [
      {
        title: "Dónde se nota",
        items: [
          "Partidas del presupuesto, clientes, marcas, accesorios, proveedores, equipos compatibles y puestos de Bejerman muestran una lista blanca debajo del campo, en lugar del globo oscuro que recortaba el texto.",
          "La flecha al costado del campo abre la lista completa aunque ya haya algo cargado. Podés elegir con el mouse o con las flechas del teclado y Enter.",
          "En las partidas se ve debajo de cada código cuál es la más antigua, su fecha y lo disponible.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.4",
    date: "2026-11-25",
    title: "Buscador al vincular un repuesto con Bejerman",
    intro: "Para vincular un repuesto con su artículo de Bejerman ya no hace falta saber el código exacto: podés buscarlo por código o por descripción.",
    sections: [
      {
        title: "En Repuestos",
        items: [
          "En «Vincular artículo de Bejerman» aparece el buscador, que arranca con el nombre del repuesto. Elegí el artículo de la lista y se completa el código.",
          "Si un artículo ya está vinculado a otra ficha, la lista lo avisa y no permite elegirlo.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.3",
    date: "2026-11-25",
    title: "Costo actualizado de los repuestos en el presupuesto",
    intro: "Si cambiaste el costo de un repuesto después de cargarlo en un presupuesto, ahora podés traer el costo nuevo sin volver a elegir el artículo.",
    sections: [
      {
        title: "En la pestaña Presupuesto",
        items: [
          "Debajo del costo unitario de cada repuesto aparece «Usar costo actual»: toma el costo que tiene hoy el repuesto y recalcula el precio con su multiplicador.",
          "Los presupuestos ya cargados conservan su costo hasta que uses ese botón, así un cambio en el catálogo no modifica presupuestos enviados.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.2",
    date: "2026-11-25",
    title: "Precio de venta de repuestos al instante",
    intro: "En el detalle de un repuesto, el equivalente en pesos, el multiplicador aplicado y el precio de venta se actualizan mientras escribís el costo o el multiplicador.",
    sections: [
      {
        title: "En Repuestos",
        items: [
          "Al cambiar la moneda, el costo o el multiplicador ves enseguida cómo queda el precio de venta, con la cotización del dólar configurada.",
          "Los cambios se siguen guardando con «Guardar detalle»: si cerrás sin guardar, el repuesto queda como estaba.",
        ],
      },
    ],
  },
  {
    id: "2026.11.25.1",
    date: "2026-11-25",
    title: "Remito de ingreso de los equipos propios",
    intro: "Un equipo de MG BIO ya no entra con RIS. Si vuelve de un alquiler entra con RDA, como hasta ahora; por cualquier otro motivo, entra con RDN.",
    sections: [
      {
        title: "Al dar de alta el ingreso",
        items: [
          "Un equipo con número interno de MG BIO (MG, NM, NV o CE) que no figura vendido entra con RDN aunque el motivo sea reparación, service, control u otros.",
          "La validación del remito lo indica al lado del comprobante: «RDN (equipo propio de MG BIO)».",
          "Si el equipo figura alquilado y el motivo no es de alquiler, aparece un aviso: si vuelve de ese alquiler, elegí «reparación alquiler» o «baja alquiler» para que entre con RDA.",
          "Los equipos vendidos, como los MG de NOVAMED, siguen entrando con RIS.",
        ],
      },
      {
        title: "Al registrar un remito hecho en Bejerman",
        items: [
          "Para un equipo propio se pide el RDN. Si se carga un RIS, la validación explica por qué no corresponde.",
          "En Remitos, el filtro por tipo muestra el RDN como «Retorno demo o equipo propio».",
        ],
      },
    ],
  },
  {
    id: "2026.11.19.4",
    date: "2026-11-19",
    title: "Bonificar reparaciones",
    intro: "Se puede dejar en $0 cualquier presupuesto de reparación y conservar los costos de los repuestos para el análisis financiero.",
    sections: [
      {
        title: "Una bonificación para cualquier caso",
        items: [
          "La opción está disponible aunque el equipo esté fuera de garantía.",
          "Al activarla, el presupuesto y su PDF quedan en $0; el costo neto de los repuestos sigue registrado.",
        ],
      },
    ],
  },
  {
    id: "2026.11.19.3",
    date: "2026-11-19",
    title: "Carga técnica más clara en el presupuesto",
    intro: "En la pestaña Presupuesto se distingue la carga técnica actual del alcance guardado en la versión seleccionada.",
    sections: [
      {
        title: "Consultar el alcance de la versión",
        items: [
          "Cuando la carga actual coincide con la guardada, se muestra una sola vez.",
          "Si hay diferencias, podés desplegar el detalle que quedó asociado al presupuesto para comparar ambos alcances.",
        ],
      },
    ],
  },
  {
    id: "2026.11.19.2",
    date: "2026-11-19",
    title: "Historial de paradas y entregas",
    intro: "En Hoja de ruta, el botón Historial permite consultar las paradas anteriores y revisar sus entregas, cancelaciones y reprogramaciones.",
    sections: [
      {
        title: "Consultar lo realizado",
        items: [
          "Buscá por cliente, tarea, dirección u orden vinculada y filtrá por fecha programada o estado.",
          "Cada parada muestra cuándo se completó y quién la confirmó. El detalle permite revisar los cambios registrados, sus fechas y sus responsables.",
          "Las paradas canceladas y reprogramadas también quedan disponibles para consulta.",
        ],
      },
    ],
  },
  {
    id: "2026.11.19.1",
    date: "2026-11-19",
    title: "Paradas atrasadas en Hoja de ruta",
    intro: "Las paradas pendientes de días anteriores aparecen primero en el recorrido de hoy, con la fecha prevista y los días de atraso.",
    sections: [
      {
        title: "Seguimiento del recorrido",
        items: [
          "Las paradas siguen visibles hasta que se completen, cancelen o reprogramen. Las reprogramadas muestran una marca en la nueva fecha.",
          "Si Recepción ya registró la entrega, la parada lo indica y Logística puede confirmar la visita cuando corresponda.",
          "Al confirmar una entrega desde Logística, también se registra en la orden vinculada.",
        ],
      },
    ],
  },
  {
    id: "2026.11.18.1",
    date: "2026-11-18",
    title: "Repuestos: fichas inhabilitadas y responsable sin vencimiento",
    intro: "En Repuestos se pueden ver y volver a habilitar las fichas inhabilitadas, y queda a la vista quién gestiona la sección sin renovar el permiso de 24 h.",
    sections: [
      {
        title: "Fichas inhabilitadas",
        items: [
          "El filtro «Estado de ficha» muestra los repuestos habilitados o los inhabilitados.",
          "Las fichas creadas en NEXORA se vuelven a habilitar con «Habilitar en NEXORA» y el cambio queda en el historial.",
          "Las fichas vinculadas con Bejerman se revisan en Bejerman antes de habilitarlas.",
        ],
      },
      {
        title: "Responsable de repuestos e inventario",
        items: [
          "Para no renovar el permiso de 24 h todos los días, en Usuarios → «Editar permisos» → Repuestos asigná al técnico «Gestionar repuestos y stock sin vencimiento (técnicos)».",
          "El panel de permisos de edición de Repuestos muestra quiénes tienen ese permiso, y el técnico ve «Edición habilitada sin vencimiento».",
          "Ese permiso alcanza por sí solo para gestionar fichas, compras y vínculos con Bejerman. Los costos siguen con su permiso propio.",
        ],
      },
      {
        title: "Nuevos y usados en los buscadores",
        items: [
          "En la carga técnica y en el presupuesto, cada repuesto muestra en gris, al lado del nombre, si es (nuevo) o (usado). Así se distinguen dos fichas que se llaman igual.",
        ],
      },
    ],
  },
  {
    id: "2026.11.16.1",
    date: "2026-11-16",
    title: "Órdenes de producción MoviVac",
    intro: "La orden de producción registra el consumo de componentes y el ingreso del equipo terminado en Bejerman.",
    sections: [
      {
        title: "Al confirmar",
        items: [
          "El técnico carga el NS físico de cada A-550 o A-220 y queda como partida del equipo terminado en VAL.",
          "NEXORA emite la salida de componentes y el ingreso del equipo con causa FAB.",
          "El costo de ingreso es cero provisional hasta implementar el cálculo real con los componentes.",
          "Si falta evidencia o hay una diferencia, la orden queda retenida para revisión y no reenvía comprobantes automáticamente.",
        ],
      },
    ],
  },
  {
    id: "2026.11.14.1",
    date: "2026-11-14",
    title: "Revisión de la carga técnica en presupuestos",
    intro: "La pestaña Presupuesto distingue la carga técnica actual del alcance de la versión seleccionada.",
    sections: [
      {
        title: "Trabajos y presupuesto",
        items: [
          "La carga técnica pendiente aparece primero y el alcance del presupuesto seleccionado queda disponible para consulta.",
          "Los trabajos registrados anteriormente se conservan en una sección desplegable.",
          "Los nuevos PDF muestran los trabajos correspondientes a la versión del presupuesto.",
        ],
      },
    ],
  },
  {
    id: "2026.11.12.3",
    date: "2026-11-12",
    title: "Presupuestos: cobrar por horas o por trabajos",
    intro: "Al revisar la carga técnica, quien presupuesta elige cómo se cobra la reparación. Las dos formas se ven lado a lado, cada una con su total, y en las dos se suman los repuestos.",
    sections: [
      {
        title: "En el presupuesto",
        items: [
          "«Por horas y repuestos» viene marcada de entrada: la mano de obra sale de las horas de trabajo y la tarifa del equipo.",
          "«Por trabajos y repuestos» suma el precio de cada trabajo realizado. Las horas quedan registradas, pero no se cobran.",
          "El precio de cada trabajo se puede corregir en el mismo presupuesto. Si un trabajo no tiene precio, hay que cargarlo antes de emitir.",
          "Los cambios se guardan solos al elegir una forma de cobro o al salir de un campo.",
        ],
      },
      {
        title: "En «Trabajos, tarifas y solicitudes de alta»",
        items: [
          "«Precios finales por reparación» ahora se llama «Precios de los trabajos». Los importes cargados se conservan, pero ya no incluyen los repuestos: revisá los de Polywatch y compresores.",
          "Un trabajo sin precio fijo queda con el importe vacío. Ya no se acepta un precio de $ 0.",
        ],
      },
    ],
  },
  {
    id: "2026.11.12.2",
    date: "2026-11-12",
    title: "Descuentos bien cargados en Bejerman",
    intro: "Los remitos con descuento llegan a Bejerman con el código «D - Descuento %». Al facturar desde el remito, el porcentaje se descuenta en vez de sumarse.",
    sections: [
      {
        title: "Al facturar en Bejerman",
        items: [
          "Ya no hace falta elegir a mano el código «D» en cada renglón: la factura lo trae del remito.",
          "«Corregir precio/plazo» graba el descuento en el remito de Bejerman de la misma forma.",
          "Si facturás un remito con descuento emitido antes de esta actualización, revisá que cada renglón tenga el código «D».",
        ],
      },
    ],
  },
  {
    id: "2026.11.12.1",
    date: "2026-11-12",
    title: "Plazo y TC corregidos, a la vista en NEXORA",
    intro: "Cuando un comercial corrige el plazo o el tipo de cambio de una entrega que ya tiene remito, el cambio se ve en NEXORA, además de llegar el aviso por correo a Cobranzas.",
    sections: [
      {
        title: "En Facturación",
        items: [
          "El detalle del remito pendiente muestra el plazo comercial y el TC vigentes, y quién hizo la última corrección comercial y cuándo.",
          "Al abrir el detalle se cargan los datos actualizados, aunque la pantalla haya quedado abierta desde antes de la corrección.",
        ],
      },
      {
        title: "Al corregir precio o plazo",
        items: [
          "La ventana «Corregir precio/plazo» tiene un campo propio para el TC: cargá ahí el tipo de cambio y dejá en «Plazo comercial» sólo el plazo.",
          "En las órdenes en dólares, el TC tiene que ser un número mayor que cero.",
          "La corrección se guarda sólo con el botón «Guardar corrección»: la tecla Enter ya no la envía a mitad de la carga.",
          "El aviso a Cobranzas informa el TC anterior y el nuevo.",
        ],
      },
      {
        title: "En Órdenes de entrega",
        items: [
          "El detalle de cada orden muestra el plazo comercial, y la columna «Comercial» del listado lo incluye junto al TC.",
        ],
      },
    ],
  },
  {
    id: "2026.11.05.4",
    date: "2026-11-05",
    title: "Presupuestos de equipos vendidos",
    intro: "Al emitir o descargar el presupuesto de un equipo que fue vendido a un cliente, ya no se imprime el número interno MG y se muestra únicamente el número de serie del fabricante.",
    sections: [
      {
        title: "Identificación del equipo en el presupuesto",
        items: [
          "En equipos vendidos, el panel del equipo muestra el encabezado «Número Serie» con el número de serie de fábrica, omitiendo el código interno MG propio.",
          "El nombre del archivo del presupuesto tampoco agrega el sufijo MG, tratándolo como un equipo perteneciente al cliente.",
        ],
      },
    ],
  },
  {
    id: "2026.11.05.3",
    date: "2026-11-05",
    title: "Vendedor comercial en los remitos",
    intro: "Al generar o registrar un remito de venta o cambio, ahora podés elegir el comercial responsable antes de enviarlo a Bejerman.",
    sections: [
      {
        title: "Elegí el vendedor antes de emitir",
        items: [
          "La opción «Vendedor comercial» aparece tanto al generar un remito en Bejerman como al registrar un remito manual.",
          "En ventas y cambios, «Administración» ya no se acepta por defecto: el remito y la orden quedan asignados al comercial elegido.",
        ],
      },
    ],
  },
  {
    id: "2026.11.05.2",
    date: "2026-11-05",
    title: "Corrección al guardar datos de equipos",
    intro: "Al editar los datos de un equipo (como marca, modelo, variante o serie) desde la pantalla de Equipos, el guardado se realiza correctamente sin errores inesperados del servidor.",
    sections: [
      {
        title: "Edición de equipos",
        items: [
          "Ahora podés actualizar la variante, el modelo, la marca y los identificadores de cualquier equipo desde la ventana «Editar datos del equipo» y guardar los cambios de forma inmediata.",
        ],
      },
    ],
  },
  {
    id: "2026.11.05.1",
    date: "2026-11-05",
    title: "Nueva carga técnica para los técnicos",
    intro: "Desde hoy, en la pestaña «Diagnóstico y Reparación», el diagnóstico se completa eligiendo del catálogo los trabajos y los repuestos de cada equipo, en lugar de escribirlos en un texto libre. Con esa carga, jefatura arma el presupuesto.",
    sections: [
      {
        title: "Cargá el diagnóstico",
        items: [
          "Escribí el diagnóstico, agregá los trabajos y los repuestos que lleva el equipo, con sus cantidades, e indicá las horas de mano de obra estimadas. Si el equipo no tiene falla, marcá «No se encontró falla».",
          "No hace falta guardar: lo que cargás se guarda solo, aunque cambies de pestaña o cierres NEXORA.",
          "La carga la edita el técnico asignado a la OS, además del jefe y el jefe suplente. Los demás técnicos y el resto de los usuarios la ven en modo lectura.",
        ],
      },
      {
        title: "Enviá a presupuestar",
        items: [
          "Cuando la carga esté completa, tocá «Enviar a presupuestar». Recién entonces la OS pasa a diagnosticada y le llega a jefatura en Pendientes de presupuesto.",
          "Si durante la reparación hace falta algo más, agregalo y volvé a enviar. Aunque la OS ya esté en reparación, vuelve a Pendientes de presupuesto para que jefatura presupueste la ampliación.",
        ],
      },
      {
        title: "Registrá lo que hiciste",
        items: [
          "A medida que avanzás, marcá cada trabajo como «Realizado» y cada repuesto como «Instalado». Eso es lo que figura como trabajos realizados en la orden de salida y en la facturación.",
        ],
      },
      {
        title: "Si algo no está en el catálogo",
        items: [
          "Usá «Solicitar alta de trabajo o repuesto». Jefatura revisa el pedido y, cuando lo aprueba, el artículo se agrega a tu carga. Mientras haya un pedido pendiente, la carga no se puede enviar.",
          "Si jefatura te habilitó para gestionar Repuestos, también podés dar de alta el repuesto directamente desde la página Repuestos.",
        ],
      },
      {
        title: "Equipos que ya estaban en curso",
        items: [
          "Las OS que ya estaban abiertas se pasaron a la carga técnica a partir de lo que decían sus trabajos realizados. Si al abrir una ves un aviso para revisar, controlá la lista, corregí lo que haga falta y tocá «Ya lo revisé» o enviala a presupuestar.",
        ],
      },
    ],
  },
  {
    id: "2026.11.04.4",
    date: "2026-11-04",
    title: "Nuevo ingreso más ágil",
    intro: "En Nuevo ingreso, el motivo y los accesorios están siempre a la vista, justo debajo de la identificación del equipo.",
    sections: [
      {
        title: "Completá lo necesario y seguí con el próximo equipo",
        items: [
          "Elegí el motivo obligatorio, cargá los accesorios si corresponde y usá «Agregar equipo» desde el mismo bloque. Después de agregarlo, podés escribir directamente la identificación del siguiente.",
          "Al ingresar la serie o el número interno, Enter o Tab autocompleta los datos y te lleva al motivo. Los resúmenes de cliente y equipo permiten revisarlos y abrir sus datos cuando necesites corregirlos.",
        ],
      },
      {
        title: "Accesorios más fáciles de revisar",
        items: [
          "Podés agregar accesorios con Enter, ver cuáles cargaste y quitar cualquiera antes de agregar el equipo. Si queda un accesorio escrito sin agregar, el sistema te avisa para evitar que se pierda.",
        ],
      },
    ],
  },
  {
    id: "2026.11.04.3",
    date: "2026-11-04",
    title: "Dos copias de cada orden de salida en una misma hoja",
    intro: "Cada OS vuelve a ocupar una hoja completa, con dos copias iguales del nuevo formato: una para pegar en el equipo y otra para que Cobranzas la anexe a la factura.",
    sections: [
      {
        title: "La misma información en ambas copias",
        items: [
          "Al imprimir o reimprimir una orden de salida, las dos mitades de la hoja muestran la misma OS, el equipo, su número de serie, los trabajos realizados, la resolución y el costo neto sin IVA. Se conservan también el cliente y los accesorios.",
          "El comprobante mantiene el diseño claro, sin talón ni espacio de firma. El cliente firma en el RSS.",
        ],
      },
      {
        title: "Liberación de varios equipos",
        items: [
          "El PDF agrupado ahora incluye una página por OS, siempre con sus dos copias juntas, aunque la cantidad de equipos sea impar.",
        ],
      },
    ],
  },
  {
    id: "2026.11.04.2",
    date: "2026-11-04",
    title: "Ingreso de equipos que comparten número de serie",
    intro: "En Nuevo ingreso podés cargar equipos de cualquier marca y de distinto tipo con el mismo número de serie. Esta regla se aplica a todos los tipos de equipo.",
    sections: [
      {
        title: "Cada equipo conserva su propia ficha",
        items: [
          "El sistema reconoce el tipo de equipo para usar su ficha existente o crear una nueva cuando corresponda, sin exigir una confirmación adicional por compartir la serie.",
        ],
      },
    ],
  },
  {
    id: "2026.11.04.1",
    date: "2026-11-04",
    title: "Órdenes de salida más claras y con menos papel",
    intro: "La orden de salida ahora es una etiqueta de media hoja para identificar el equipo y preparar su entrega en Recepción. La firma del cliente queda en el RSS.",
    sections: [
      {
        title: "La información del equipo, a simple vista",
        items: [
          "Al imprimir o reimprimir una orden de salida, vas a ver destacados el número de OS, el equipo y su número de serie. También figuran el cliente, los accesorios, los trabajos realizados, la resolución y el costo neto sin IVA.",
          "Se eliminan el original, el duplicado, el talón y el espacio de firma de la orden de salida.",
        ],
      },
      {
        title: "Dos órdenes por hoja",
        items: [
          "Al imprimir varias órdenes juntas, el sistema las acomoda de a dos por página. Si imprimís una sola o queda una última sin pareja, ocupa la mitad superior y deja libre la mitad inferior.",
        ],
      },
    ],
  },
  {
    id: "2026.11.03.2",
    date: "2026-11-03",
    title: "Avisos por correo completos para remitos de alquiler y préstamos",
    intro: "Cobranzas ahora recibe por correo todos los comprobantes de alta y devolución de alquileres y equipos a prueba, sin importar desde qué pantalla se emitan o registren.",
    sections: [
      {
        title: "Devoluciones de alquiler y equipos a prueba (RDA y RDN)",
        items: [
          "Cuando Recepción emite o registra un RDA o un RDN desde «Nuevo ingreso» o desde la hoja de servicio, el correo con los datos del equipo y su comprobante se envía automáticamente a Cobranzas.",
        ],
      },
      {
        title: "Salidas de alquiler y préstamos (RTA y RTN)",
        items: [
          "Los remitos RTA y RTN también envían el aviso por correo tanto al emitirse en línea como al registrarse o asociarse en órdenes de entrega y hojas de servicio.",
        ],
      },
    ],
  },
  {
    id: "2026.11.03.1",
    date: "2026-11-03",
    title: "Ahora NEXORA te cuenta qué cambió",
    intro: "A partir de esta actualización, vas a encontrar acá las novedades y mejoras del sistema.",
    sections: [
      {
        title: "Las novedades, al ingresar",
        items: [
          "Después de instalar una actualización, vas a ver un resumen de los cambios cuando ingreses a NEXORA.",
          "Al tocar «Entendido», el aviso queda leído para tu usuario en este navegador y vuelve a aparecer cuando haya nuevas novedades.",
        ],
      },
      {
        title: "Volvé a consultar los cambios",
        items: [
          "El botón «Novedades», en la barra superior, te permite abrir este resumen cuando lo necesites.",
          "Si hay una versión nueva mientras estás trabajando, NEXORA te avisa para que guardes lo que estés cargando antes de actualizar.",
        ],
      },
    ],
  },
];
