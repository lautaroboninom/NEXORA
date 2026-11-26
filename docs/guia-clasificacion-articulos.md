# Guía para clasificar un artículo: rubro, subrubro y código

Para quien da de alta artículos en Bejerman o fichas de repuesto en NEXORA. Vigente desde el 26/11/2026.

## La idea

Cada clasificación responde una sola pregunta:

| Pregunta | Dónde se responde |
|---|---|
| ¿Para qué lo tiene la empresa? | Rubro |
| ¿Qué es? | Subrubro |
| ¿En qué equipos va, de qué marca es, es nuevo o usado? | Datos de la ficha: descripción, número de parte, equipos asociados y tipo de artículo en NEXORA |

Cuando un artículo parece entrar en dos subrubros, casi siempre es porque uno de ellos responde otra pregunta.
Por ejemplo, «Acc. Magnamed» dice de qué marca es y «Válvulas» dice qué es: una válvula Magnamed entra en los dos.
Si el subrubro responde solamente «qué es», la duda desaparece.

## Paso 0: ¿ya existe?

- Buscalo en Bejerman y en NEXORA por descripción, por número de parte y por el nombre del equipo.
- Si existe, usá ese artículo, aunque sea de otro rubro o lo vayas a usar para otra cosa. **Un código es un stock.**
- Si encontrás dos códigos para lo mismo, no crees un tercero: avisá para unificarlos. Hoy el labio sello de
  66 mm del JAY-5Q tiene dos códigos (LA001 y 1514004), los dos con stock, y nadie sabe cuántos hay en total.
- Solo se crean dos códigos si son cosas físicamente distintas o que se compran por separado. Ejemplo: el mini
  compresor de 12 V y el de 220 V.

## Paso 1: el rubro (para qué lo tiene la empresa)

Recorré las preguntas en orden. **Gana la primera que da sí.**

| # | Pregunta | Rubro |
|---|---|---|
| 1 | ¿Es un equipo completo que se vende o se alquila? | 11 Equipamiento |
| 2 | ¿Forma parte de algo que fabricamos (está en la lista de materiales del Movi-Vac o de otro producto propio)? | 14 Fabricación |
| 3 | ¿Es un insumo o accesorio que el paciente o el cliente usa y cambia sin abrir el equipo (máscara, cánula, tubuladura, filtro, sensor)? | 12 Insumos |
| 4 | ¿Es una pieza que se coloca abriendo un equipo? | 15 Repuestos |
| 5 | ¿Es un servicio, como una instalación? | 16 Instalación |

El rubro 13 «Alquiler» no tiene artículos: un equipo que se alquila es Equipamiento.

### Artículos con dos usos

- **De producción y también repuesto:** la pregunta 2 va antes que la 4, así que es de Fabricación. El compresor
  del Movi-Vac (1409059) es de Fabricación aunque también se use en reparaciones.
- **Insumo y también repuesto:** la pregunta 3 va antes que la 4, así que es de Insumos. Varios filtros del subrubro
  1208 se usan en presupuestos de reparación y siguen siendo Insumos.
- **El rubro no decide si se puede usar en una reparación.** Eso lo decide la ficha de repuesto en NEXORA (paso 4):
  cualquier artículo, de cualquier rubro, puede tener una.
- **No se crea un segundo código «para repuestos».** Con un solo código, si un compresor va a una reparación, queda
  uno menos para producción, que es lo que pasa en la realidad. Con dos códigos el stock se parte y deja de cerrar.

## Paso 2: el subrubro (qué es)

1. **Solo los subrubros del rubro elegido.** El código del subrubro empieza con los dos dígitos del rubro: un
   repuesto (15) va en un subrubro 15xx. Hay nombres repetidos en rubros distintos; fijate el código:

   | Nombre | Insumos o Equipamiento | Fabricación | Repuestos |
   |---|---|---|---|
   | Conector | 1216 (Insumos) | | 1507 |
   | Capacitor | | 1405 | 1521 |
   | Circuito | 1221, circuito de paciente (Insumos) | 1404, circuito impreso | |
   | Bomba | 1113, el equipo (Equipamiento) | | 1523 |

   Tampoco va una pieza en el subrubro de su equipo: un repuesto de concentrador no va en 1115 «Concentrador de
   oxígeno», que es del rubro 11 y es para el equipo entero.

2. **Elegí según qué es, no según la marca ni el equipo.** Un subrubro con nombre de marca o de equipo, como
   «Acc. Magnamed», no dice qué es el artículo. La marca y el equipo se anotan en la ficha.

3. **Si todavía entra en más de uno, desempatá en este orden:**
   1. **La función antes que la forma o el material.** Un cable de calibración es una herramienta, no un cable.
      Un conector DISS de plástico es una conexión neumática, no material plástico.
   2. **Gana lo más específico.** Un labio de compresor va en «Partes de compresor» y no en un subrubro genérico.
      Los subrubros de «varios» (1199 Equipos varios, 1213 Insumos varios, 1413 Parte suelta, 1517 Repuesto
      genérico) quedan para lo que no entra en ningún otro.
   3. **Un conjunto se clasifica por su pieza principal.** «Canister + válvula» es un canister. Un kit de compresor
      es una parte de compresor.
   4. **Se clasifica lo que se compra y se cuenta.** «Par de canister» es un canister.
   5. **Si sigue empatado, manda el precedente.** Mirá dónde están los artículos parecidos y anotá la decisión en
      los casos resueltos de abajo, para que la próxima persona decida igual. Ser coherente importa más que
      acertar el subrubro ideal.

4. **Si ningún subrubro sirve, pedí que se cree en Bejerman,** con un código que empiece con los dos dígitos del
   rubro. No lo crees solo en NEXORA: un subrubro que existe solo en NEXORA no permite dar de alta el artículo en
   Bejerman y desordena la lista, como pasó con el 1524 «Carcaza».

El subrubro sirve para ordenar, contar y armar reportes. Los técnicos no lo usan para buscar: al presupuestar,
NEXORA busca los repuestos por código o nombre y muestra primero los asociados al equipo de la orden. Para que
encuentren la pieza importan la descripción y los equipos asociados (paso 4).

## Paso 3: el código

- Los cuatro dígitos del subrubro más un número correlativo de tres: 1510011 es el artículo 011 del subrubro 1510.
  Al crear una ficha, NEXORA propone un código provisional armado así.
- Hasta ocho letras o números. Los códigos con letras (LA001, MO001, ET100) son de la numeración anterior; los
  artículos nuevos usan la del subrubro.
- **Si más adelante hay que corregir el subrubro, se cambia el subrubro y se deja el código.** Cambiar un código
  traslada toda su historia de compras, stock y presupuestos: es un trabajo planificado aparte.
- **Los artículos de Fabricación no cambian nunca de código:** las órdenes de producción buscan sus componentes por
  código.

## Paso 4: la descripción y la ficha de NEXORA

- **Descripción:** qué es, marca, equipo o modelo y detalle, en hasta 50 caracteres. Ejemplos: «Compresor LONGFIAN
  JAY-5Q / JAY-5AW», «Labio sello de compresor de 66 MM JAY-5Q / JAY-5AW».
- **Si se usa en reparaciones, necesita su ficha de repuesto en NEXORA:**
  - Los artículos del rubro 15 la reciben solos en la siguiente sincronización del catálogo, que corre cada seis
    horas.
  - Los de otro rubro se agregan a mano: en Repuestos, «Agregar repuesto», «Buscar en Bejerman» y elegir el artículo.
    La ficha queda vinculada y toma el stock de Bejerman.
  - Completá «Equipo (Marca | Modelo | Variante)»: así el repuesto aparece primero al presupuestar ese equipo.
- **Nuevo o usado:** una pieza usada recuperada se carga como ficha de tipo Usado en NEXORA. No se crea un artículo
  en Bejerman y su stock queda en el depósito Taller.
- **Si lo creás desde NEXORA** con «Crear en Bejerman», el artículo copia del artículo modelo el rubro, la clase,
  el proveedor, la moneda, el IVA y los controles de stock y de partida. Elegí un modelo del mismo rubro, y si es
  posible del mismo subrubro. El subrubro es el de la ficha.

## Casos resueltos

| Artículo | Rubro y subrubro | Por qué |
|---|---|---|
| Compresor Movi-Vac WA70DCB12V (1409059) y mini compresores Controls Company de 12 V (1409040) y 220 V (1409049) | 14 Fabricación, 1409 | Son componentes de producción aunque se usen como repuesto (26/11/2026). |
| Las piezas de producción del Movi-Vac que se usan en reparaciones | 14 Fabricación | Tienen ficha de repuesto en NEXORA desde el 27/10/2026, sin cambiar de rubro. |
| Compresores enteros de concentradores (Longfian JAY-5 y JAY-10, Konsung KSOC-5, BMC S01, AirSep New Life) | 15 Repuestos, 1510 Compresores | Se colocan abriendo el equipo y son el compresor entero. |
| Kits de compresor, silenciadores, labios y camisas | 15 Repuestos, 1514 Partes de compresor | Un kit es un conjunto de partes, no un compresor (25/11/2026). |

Agregá una fila cada vez que se resuelva un caso dudoso.
