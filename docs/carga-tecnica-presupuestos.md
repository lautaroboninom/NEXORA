# Carga técnica y presupuestos por horas

La rama `feature/presupuestos-carga-tecnica` contiene este desarrollo separado. La emisión requiere revisión humana.

## Entorno de desarrollo

```powershell
docker compose -f docker-compose.technical-dev.yml up -d --build
docker compose -f docker-compose.technical-dev.yml exec -T api python manage.py apply_technical_interventions_schema
docker compose -f docker-compose.technical-dev.yml exec -T api python manage.py seed_technical_dev_preview
```

La interfaz está en http://localhost:5177 y la API en http://localhost:18110. Usuarios de demostración:

| Usuario | Contraseña | Rol |
|---|---|---|
| `presupuestos@tecnica.invalid` | `demo1234` | Jefe |
| `tecnico@tecnica.invalid` | `demo1234` | Técnico |

Cada ejecución del seed vuelve a poner esa contraseña a todos los usuarios `@tecnica.invalid`; con `--password` se puede elegir otra. El seed de demostración incluye clientes, equipos, repuestos y stock ficticios. Las tarifas y los precios completos confirmados por el negocio se instalan con el esquema, mediante un seed separado y versionado. La base `nexora_technical_dev`, su volumen y sus contenedores son exclusivos de este trabajo. No se usan `.env.prod`, trabajadores de correo ni sincronizadores externos. El comando de demostración rechaza otras bases de datos y no reemplaza órdenes ni valores ya cargados.

Las imágenes incorporan el código y el esquema: después de modificar archivos, reconstruir el servicio correspondiente. Esta configuración evita montajes de archivos desde rutas UNC, que Docker Desktop puede interpretar como directorios.

## Casos disponibles para probar

La carga ampliada agrega veinticuatro órdenes, tres clientes y trece repuestos con códigos `DEMO-…`. Conserva la OS 1 y los cambios que ya se hayan realizado: la base actual tiene 25 órdenes. Los números de OS de la tabla corresponden a la base de demostración actual; en una instalación nueva el comando informa sus identificadores. Los ejemplos activos se ubican en Taller para aparecer en las listas de trabajo.

| OS | Caso |
| --- | --- |
| 2 | Ingreso nuevo para diagnosticar y cargar las listas |
| 3 | Ingreso sin técnico asignado |
| 4 | Carga técnica en preparación, aún sin enviar |
| 5 | Revisión de 30 minutos: mínimo de una hora |
| 6 | Revisión de 1 h 20 min, con dos repuestos |
| 7 | Revisión de 2 h 30 min, con turbina y manguera |
| 8 | Solicitud de alta de repuesto pendiente |
| 9 | Solicitud de alta de trabajo pendiente |
| 10 | Sin falla: tarifa general de diagnóstico y limpieza |
| 11 | Sin falla con diagnóstico y limpieza bonificados |
| 12 | Tipo de equipo sin tarifa: emisión bloqueada |
| 13 | Presupuesto emitido, listo para aprobar |
| 14 | Aprobado: completar los trabajos y repuestos |
| 15 | Reparación terminada |
| 16 | Adicional enviado sobre una versión aprobada |
| 17 | CPAP que no enciende, pendiente de diagnóstico |
| 18 | Aspirador con baja succión, pendiente de diagnóstico |
| 19 | Monitor con lectura intermitente, pendiente de diagnóstico |
| 20 | Nebulizador que no nebuliza, pendiente de diagnóstico |
| 21 | Concentrador con alarma, pendiente de diagnóstico |
| 22 | Polywatch: cánula nasal, reparación completa por $35.000 |
| 23 | Polywatch: pila, reparación completa por $30.000 |
| 24 | Polywatch: pila y software, reparación completa por $40.000 |
| 25 | Compresor: reparación completa por $140.000 |

El técnico puede comenzar en http://localhost:5177/ingresos/2?tab=diagnostico. El jefe puede comenzar en http://localhost:5177/pendientes-presupuesto o revisar la OS 6. La preparación instala la [tabla aportada por el negocio con el 34 % confirmado](tarifas-servicio-tecnico-20261016.md), sin depender de cuentas de demostración. El diagnóstico sin falla conserva la configuración administrativa existente. Repetir el seed de demostración no reinicia los casos, no repone stock consumido ni restaura tarifas de ejemplo cuando hay tarifas de tres tramos.

Para empezar desde la lista de trabajo, ingresar como `tecnico@tecnica.invalid` en http://localhost:5177/tecnico. Las OS 17 a 21 tienen diagnóstico vacío y están asignadas a ese técnico. El jefe puede verlas en http://localhost:5177/pendientes; «Mis pendientes» muestra únicamente las asignadas al usuario que inició sesión.

## Operación

1. El técnico asignado abre Diagnóstico y Reparación y completa diagnóstico, trabajos y repuestos de catálogo, una cantidad por artículo y un único campo «Mano de obra (horas)». Admite decimales con coma, por ejemplo `0,5`, `1,25` o `1,5`. Marca «Realizado» en los trabajos terminados e «Instalado» en las piezas colocadas. Los cambios se guardan solos mientras escribe, también al cambiar de pestaña, abrir otra orden o cerrar NEXORA, y confirma «Enviar a presupuestar».
   Ven la intervención todos los que pueden abrir la ficha; la modifican solo el técnico asignado, el jefe y el jefe suplente. En una orden cerrada se muestra solo para consulta.
   Guardar conserva el estado de la orden. El pase inicial a «Diagnosticado» y su fecha automática se registran únicamente al completar el envío, después de las validaciones y de preparar el borrador. Editar los campos de diagnóstico o fecha desde la ficha general tampoco adelanta el estado. Se conservan las fechas cargadas manualmente y los estados posteriores o las resoluciones especiales.
   Cuando el envío termina correctamente, el botón queda gris, deshabilitado y con el texto «Enviado a presupuestar». Se vuelve a habilitar al modificar la carga; si el envío falla, permite reintentarlo.
   «Trabajo del catálogo» es un buscador que muestra primero los trabajos usados en el modelo del equipo de la orden. Al escribir se busca en todo el catálogo. «Repuesto del catálogo» funciona como el selector del presupuesto: muestra primero los repuestos asociados a la marca, el modelo y la variante del equipo, y luego el resto. Cada opción muestra código, descripción y equipos asociados. Esta información no incluye importes.
   Al guardar o enviar la carga, cada trabajo queda asociado a la marca y el modelo, y cada repuesto, también a la variante. Las listas de cada equipo se completan así con el uso. Una asociación de marca abarca todos sus modelos, y una de modelo, todas sus variantes, por lo que no se repiten líneas. Un equipo sin modelo no genera asociaciones. El jefe puede quitar asociaciones incorrectas en «Catálogo de trabajos»; las de los repuestos se corrigen en su catálogo.
2. Si falta un artículo, solicita su alta. El jefe lo crea o identifica en el catálogo y resuelve la solicitud; el artículo aprobado se agrega a la intervención. Las solicitudes pendientes impiden completar el envío. En una orden cerrada no se pueden pedir altas, y las que quedaron pendientes se cierran solas con una respuesta automática.
3. En Pendientes de presupuesto aparecen las órdenes diagnosticadas, es decir, enviadas a presupuestar, con presupuesto pendiente, y las ampliaciones enviadas que todavía no tienen su versión nueva. Lo guardado sin enviar no aparece. El contador del menú usa la misma regla. Se distingue la preparación, las altas pendientes, la revisión y las ampliaciones. Desde «Trabajos, tarifas y solicitudes de alta» se administran los catálogos y los valores monetarios.
4. El jefe revisa los precios de los repuestos y el tiempo facturable. La lista técnica define los artículos; los cambios de alcance se hacen allí y se vuelven a enviar.
5. Una vez emitida, la versión queda cerrada y se conserva el PDF original. Marcar trabajos como realizados o repuestos como instalados no modifica lo cotizado. Un cambio de horas pasa por revisión en una nueva versión.
   «Ver/Descargar PDF» obtiene el nombre de la versión y abre su dirección autenticada, cuyo último tramo es el título completo con extensión `.pdf`, por ejemplo `OS 00021-1 Centro Respiratorio del Sur · DEMO.pdf`. El nombre figura tanto en la URL como en el encabezado de descarga, para los visores que se guían por la dirección. Conserva tildes y punto medio, retirando solo caracteres incompatibles con nombres de archivo. Los PDF anteriores toman el título guardado en el propio documento, sin regenerar sus bytes ni usar el nombre actual de un cliente que haya cambiado.
6. Para un adicional (una ampliación), el técnico modifica el alcance y vuelve a enviarlo. La orden vuelve a «Diagnosticado» y aparece en Pendientes de presupuesto. El jefe crea una nueva versión, la revisa y la emite. La aprobación sustituye la anterior y aplica solamente la diferencia de stock. El Portal Cliente utiliza la misma regla.
   Rechazar la ampliación rechaza todo el presupuesto: la versión aprobada que reemplazaba queda anulada, sus repuestos vuelven al stock y se avisa al técnico que deshaga lo hecho. Si el cliente acepta solo una parte, se quita de la carga lo que no aprueba, se envía y se arma un presupuesto nuevo.
7. Un rechazo se puede revertir mientras la orden no esté cerrada, si el cliente se arrepintió o si fue un error: el presupuesto vuelve a quedar emitido para aprobarlo y se quitan el cobro de la revisión y la resolución «Presupuesto rechazado». Si después del rechazo se encuentra otra solución, el técnico reenvía la carga y el jefe arma la versión nueva.
8. Para modificar un presupuesto emitido o aprobado sin cambios técnicos, primero se anula: la anulación pide el motivo, devuelve el stock, avisa a Cobranzas y deja una versión nueva que copia lo presupuestado (horas revisadas, bonificación y precio final). En una orden cerrada, el jefe puede corregir los importes de esa versión y emitirla.

## Cálculo

Cada tarifa tiene primera hora, valor de la segunda a la sexta y valor desde la séptima, en pesos netos. Se cobra un mínimo de una hora y luego el tiempo proporcional del tramo correspondiente. Por ejemplo, `1,5` horas corresponde a la primera hora más la mitad de la segunda; `6,5` horas corresponde a la primera hora, cinco horas del segundo tramo y media hora del tercero. Las tarifas se configuran por alcance y, para cada equipo, se usa la más específica. De menor a mayor prioridad: tipo de equipo, marca en todos sus tipos (como Inogen), marca en un tipo de equipo, modelo y variante del modelo. Internamente se conserva el almacenamiento en minutos enteros y el resultado monetario se redondea a centavos. Se conserva el tratamiento de IVA existente.

En el cobro por trabajos, el jefe tilda qué trabajos se cobran y escribe el precio de cada uno; los que quedan sin tildar figuran sin cargo. De entrada se cobran todos los trabajos de una reparación. Sin nada tildado, el presupuesto cobra solo los repuestos.

Una orden sin falla (controlado sin defecto) usa la misma pantalla que una reparación. El cobro por trabajos suma un renglón de diagnóstico y limpieza, con la tarifa general común a todos los equipos, y es la forma de cobro de entrada: se cobra solo ese renglón y los trabajos cargados quedan sin tildar. El jefe puede corregir el importe del diagnóstico para esa orden, tildar los trabajos que también se cobran (una calibración o un mantenimiento preventivo, por ejemplo) o destildar todo. Sin cobrarlo, el diagnóstico y limpieza figura como bonificado. Los presupuestos sin falla calculados antes de este cambio se muestran como el cobro por trabajos equivalente y se convierten al guardar cualquier cambio.

«Bonificar reparación» deja todo el presupuesto en $0, repuestos incluidos, y conserva sus costos netos para el análisis financiero. Se usa, por ejemplo, con los equipos en garantía, cuya garantía se indica junto a la opción.

Los técnicos no reciben importes en los recursos de intervención ni de selección de repuestos. Si falta una tarifa, se permite enviar la carga técnica y se bloquea la emisión hasta completarla y actualizar el cálculo.

Los trabajos con precio final configurado cubren la reparación completa: se cobran una sola vez e incluyen todos los repuestos y la mano de obra de la orden. Las horas se registran sin agregarse al importe. El jefe puede elegir y ajustar el precio completo antes de emitir; las piezas siguen detalladas para el stock. Al volver al cobro por horas se recuperan sus precios individuales. En las métricas, los repuestos de una reparación con precio final cuentan a su precio de lista y la mano de obra es lo que resta hasta el precio final. Cuando se seleccionan varios trabajos con precio final, la emisión exige revisar expresamente el modo de cobro.

La acción existente «Controlado sin defecto» también activa esta modalidad. Un artículo desactivado del catálogo conserva su ejecución en las intervenciones donde ya estaba seleccionado. Un repuesto desactivado no se puede presupuestar: el envío avisa que hay que quitarlo de la carga o reactivarlo.

Las versiones guardan las horas de mano de obra, las tarifas y el detalle técnico utilizados. Las órdenes anteriores conservan su texto y sus datos históricos. El PDF de facturación de OS, la orden de salida, el aviso de garantía del último servicio y los avisos patrimoniales muestran ese texto anterior y, a continuación, lo realizado en la carga técnica.

## Verificación

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test_technical_dev.ps1
docker compose -f docker-compose.technical-dev.yml exec -T web npm run build
```

Las pruebas se ejecutan en `test_nexora_technical_dev`, clonada exclusivamente desde la base aislada. El script detiene temporalmente la API de esa configuración para permitir la clonación y luego vuelve a iniciarla. No ejecutar estas pruebas con configuraciones productivas.

La [validación del 15/10/2026](validacion-carga-tecnica-20261015.md) detalla las pruebas ejecutadas y el estado de la demostración.
El [ajuste del 16/10/2026](validacion-carga-tecnica-20261016.md) verifica el campo único de horas con coma decimal.

## Informe de trabajos del último año

El comando `python manage.py report_technical_work_catalog` realiza una transacción de solo lectura y produce CSV con tipo de equipo, texto original y frecuencia. Utiliza fecha de servicio, con fecha de ingreso como respaldo, durante los últimos 365 días. No agrega trabajos automáticamente ni modifica las órdenes históricas.

El informe definitivo debe ejecutarse sobre el histórico real o una copia autorizada de ese histórico. Los datos ficticios del entorno técnico no sirven para definir el catálogo. Los textos requieren revisión para separar tareas generales de cambios de piezas y unificar variantes de escritura.

Se realizó la consulta real del [último año en SERVERDATA](reportes/carga_tecnica_trabajos_ultimo_ano_20261015.md). El parámetro `--proposals` genera las propuestas agrupadas por tipo de equipo. Las propuestas requieren revisión antes de ampliar el catálogo inicial.

## Esquema

`apply_technical_interventions_schema` es idempotente y está incluido en `prepare_production_schema`. El mismo DDL figura en `sql/schema.sql`. Incluye auditoría de alcance, cantidades, tiempos, altas y tarifas. Los documentos emitidos se almacenan aparte para conservar los bytes originales y evitar duplicar contenido binario en la auditoría de cambios.

También instala los datos de negocio iniciales mediante el seed `technical_pricing_20261016_v1`, registrado en `technical_data_seeds`. Incluye los once grupos de horas con sus tres tramos y los cuatro precios completos de Polywatch y compresores. Se ejecuta una sola vez en instalaciones y actualizaciones; conserva configuraciones monetarias previas y no repone valores que el jefe retire después. No crea usuarios, órdenes, repuestos ni movimientos de stock.

La columna `technical_work_catalog.equipos` guarda los equipos asociados a cada trabajo, una línea «Marca | Modelo» por equipo, en el mismo formato que los repuestos. El seed `technical_equipment_usage_20261030_v1` asocia una sola vez los trabajos y repuestos de las cargas existentes con sus equipos; después la asociación se actualiza al guardar cada carga. La [guía del futuro despliegue](despliegue-carga-tecnica.md) describe esta separación y la comprobación de la carga.
