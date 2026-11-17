# Novedades de las actualizaciones

NEXORA muestra las novedades de la versión instalada después de iniciar sesión.
El aviso espera a que se cierren las solicitudes de credenciales y de código de
vendedor Bejerman. Al cerrar el resumen o tocar «Entendido», queda leído para ese
usuario en ese navegador. Otro usuario del mismo equipo tiene su propia lectura.

El botón «Novedades» de la barra superior permite consultar el historial incluido
en la versión instalada. Si una persona se saltea versiones, el aviso reúne las
novedades posteriores a la última que leyó. En el primer ingreso, o si la versión
leída ya no está en el historial, se muestra únicamente la actualización más reciente.

## Preparar una actualización

1. Agregar una entrada al principio de `RELEASE_NOTES` en
   `web/src/data/release-notes.js`, junto con los cambios que se van a publicar.
2. Usar un identificador nuevo, por ejemplo `2026.11.04.1`, y la fecha en formato
   `AAAA-MM-DD`. Para otra actualización el mismo día, incrementar el último número.
3. Completar `title`, `intro` y `sections`. Cada sección tiene `title` e `items`:
   una lista de textos breves que expliquen las novedades desde el uso del sistema.
4. Conservar las entradas anteriores y sus identificadores. Un mismo despliegue
   debe tener un resumen conjunto de sus cambios visibles.
5. Compilar el frontend y publicarlo mediante el procedimiento de despliegue
   habitual. El mensaje queda incluido en esa versión y se muestra al cargarla.

Las pestañas que siguen usando una versión anterior conservan el aviso
«Hay una versión nueva de NEXORA». La persona puede guardar su trabajo y tocar
«Actualizar»; al cargar la nueva versión, verá sus novedades. No se fuerza una recarga.

La lectura se guarda localmente, sin cambios de base de datos. Al cambiar de
navegador, borrar sus datos o bloquear el almacenamiento, el aviso puede volver a
aparecer. La confirmación se respeta durante la sesión aunque falle el almacenamiento.
