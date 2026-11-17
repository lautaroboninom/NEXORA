# Garantías: implementación y propuestas pendientes

Este documento distingue el comportamiento identificado en el código de desarrollo de las propuestas originales. No acredita que una versión concreta está desplegada en producción.

## Implementado en el código

- La tabla `warranty_rules`, su esquema en `sql/schema.sql` y el comando `apply_warranty_schema` contemplan reglas activas con marca, modelo, prefijo de serie, días y notas. La API permite consultar y crear reglas en `/api/garantias/politicas/`, y actualizar o desactivar reglas por identificador. La consulta requiere autenticación y la escritura está restringida a los roles indicados en `api/service/views/warranty_views.py`.
- `api/service/warranty.py` calcula el plazo a partir de reglas por modelo, marca o prefijo, en ese orden; usa 365 días cuando no encuentra una regla. Sin fecha de venta no determina el vencimiento ni el estado de garantía.
- La consulta `/api/equipos/garantia-fabrica/` utiliza información de ventas de Bejerman. Si no encuentra factura, puede usar un remito y marcar el resultado como estimado. Ver `api/service/views/ingresos_views.py` y `api/service/bejerman_sales.py`.
- La pantalla `/garantias` permite consultar por serie, empresa, marca y modelo, muestra la fuente y ofrece administración de reglas. Nuevo ingreso y la Hoja de Servicio consultan la garantía; cuando la fecha se estima por remito, la decisión de marcarla queda en manos de la persona.
- El código conserva lectores de trazabilidad en Excel y configuración para su ubicación y caché. Su existencia no significa que la consulta actual de garantía use Excel como fuente principal.

## Propuestas originales por evaluar

- Agregar excepciones por serie exacta con plazo, vencimiento opcional y motivo, que prevalezcan sobre las demás reglas. La propuesta original las denominaba `warranty_overrides`; no se identificó esa tabla en el esquema actual.
- Evaluar si hacen falta valores predeterminados de garantía en marca y modelo, además de las reglas existentes y el valor general de 365 días.
- Evaluar la presentación de la regla aplicada y de su fuente en Nuevo ingreso y en la Hoja de Servicio. La pantalla de garantías ya muestra la fuente de la consulta; esto no implica que identifique la regla concreta en todas las pantallas.
- Revisar si se necesitan rangos de serie e índices específicos por prefijo, mencionados en el diseño inicial, antes de proponer cambios de esquema.

Estas propuestas no son compromisos de implementación. Cualquier cambio de esquema requiere actualizar `sql/schema.sql`, aplicar el mecanismo correspondiente en el entorno activo y verificar los objetos creados.
