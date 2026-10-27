# Solicitudes de alta desde la carga técnica

El técnico asignado puede solicitar un trabajo o repuesto desde la ficha. La
solicitud queda pendiente, bloquea el envío a presupuestar y genera un aviso en
la campana de los usuarios activos con permiso efectivo para administrar
presupuestos. Se respetan las preferencias de notificaciones de cada usuario.

El aviso abre la pestaña Presupuesto, despliega «Trabajos, tarifas y solicitudes
de alta» y selecciona la solicitud. El panel también muestra el contador de
pendientes cuando está cerrado y permite recargar la bandeja.

Administración puede crear el trabajo y agregarlo a la orden en una operación,
vincular un artículo existente o rechazar con un motivo. Un trabajo existente no
se duplica. Para un repuesto ya presente se suma la cantidad solicitada una sola
vez, sin alterar la cantidad instalada ni el stock. Un repuesto nuevo se crea
primero en su catálogo y luego se vincula.

La resolución cierra solamente el aviso de esa solicitud y genera una respuesta
en la campana del solicitante, con acceso a la ficha. La ficha se actualiza al
volver al foco o pulsar «Actualizar carga», sin reemplazar cambios sin guardar.
El técnico debe confirmar después el envío a presupuestar.

Los avisos de este circuito son internos, de campana. No envían correo ni push.
Si hay un presupuesto emitido, la resolución cambia el alcance pendiente de
revisión, conserva la versión y el PDF anteriores y no emite ni aprueba nada.

## Recuperación de solicitudes anteriores

En la futura implementación en otro entorno, después de actualizar el código,
ejecutar una vez:

```console
python manage.py notify_pending_technical_catalog_requests
```

El comando recupera los avisos de solicitudes todavía pendientes. Se puede
repetir: no duplica avisos ni vuelve a abrir los ya leídos y no resuelve pedidos.
No se necesita un cambio de estructura de base de datos para estas claves de
notificación.
