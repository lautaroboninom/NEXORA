# Nombre del PDF de presupuesto

Se trasladó a `main` únicamente la corrección del nombre del PDF, incluida la dirección compatible con visores que toman el nombre desde la URL, como la extensión de Acrobat observada por el usuario.

«Ver/Descargar PDF» consulta el nombre del documento y abre una dirección autenticada que termina en el título completo con extensión `.pdf`, por ejemplo `OS 00021-1 Centro Respiratorio del Sur · DEMO.pdf`. La versión queda fijada por `quote_id`. El encabezado de descarga conserva el mismo nombre, con soporte para tildes y punto medio. Los caracteres incompatibles con nombres de archivo se retiran.

Se mantienen los permisos existentes de `main` y el funcionamiento de la dirección anterior. Un nombre de URL que no coincide con el documento se redirige a la dirección correcta. El título se obtiene del PDF, con el nombre generado como respaldo; no se modifica su contenido por esta corrección.

Este cambio no incorpora la carga técnica, estados de diagnóstico, tarifas, precios completos, seeds ni cambios de estructura de base de datos de la rama experimental. Los cambios locales que ya existían en `main` se conservan separados.

Se verificaron 25 pruebas de títulos, nombres y transporte del PDF, y la compilación del frontend. Las verificaciones se ejecutaron con configuración de desarrollo en contenedores efímeros sin red, sin base de datos ni servicios externos. No se ejecutaron pruebas ni se realizó un despliegue en producción.
