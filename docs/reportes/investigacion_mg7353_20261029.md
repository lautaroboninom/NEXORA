# Investigación de la serie del MG 7353

Fecha de consulta: 29/10/2026. Equipo: concentrador de oxígeno AIR SEP NEW LIFE, artículo Bejerman 1115007.

## Conclusión

La serie con respaldo documental es **N5168930**. La madre registra **N5169830**, con los dígitos 8 y 9 invertidos. La diferencia ya estaba presente en la madre de 2025 y se conserva en la de 2026.

La conclusión se apoya en el historial técnico anterior al alta en la madre, en la referencia explícita que vincula esa serie con MG 7353 y en los movimientos de Bejerman. No se obtuvo una fotografía de la placa del fabricante: se establece la identidad documental, sin una comprobación física del equipo.

## Antecedentes que identifican la serie

| Fuente | Registro | Evidencia |
| --- | --- | --- |
| `Z:\Servicio Tecnico\1_SISTEMA REPARACIONES\Tablas2018.accdb`, tabla Servicio | OS 20856, ingreso 22/11/2019 | AIR SEP NEW LIFE, cliente REX/RESPIROX, serie N5168930, remito de ingreso 16921. |
| `Z:\Servicio Tecnico\1_SISTEMA REPARACIONES\2025-06\Tablas2025 MG-SEPID 2.0.accdb`, tabla Servicio | OS 27002, ingreso 30/12/2024 | NumeroSerie = MG 7353. El informe preliminar dice: «PARA DIAGNOSTICAR QUEDA PARA MGBIO N5168930». Es la vinculación explícita entre el MG y la serie. Remito de ingreso 24598. |
| Misma base Access de 2025 | OS 20856 y 25738 | Conservan la secuencia 5168930, con el prefijo VN. La OS 25738 tiene fecha de ingreso 09/02/2024 y remito 22425. La diferencia de prefijo debe conservarse como antecedente al revisar las fichas históricas. |
| `Z:\MG BIO\MADRES\MADRE 2025.xlsx`, hoja MGBIO | Fila 2542, G2542:H2542 | N5169830 / MG 7353. La fecha consignada en I2542 es 12/02/2025 y la referencia de origen es RESPIROX. |
| `Z:\MG BIO\MADRES\MADRE 2026.xlsx`, hoja SEPID 2026 | Fila 2435, G2435:H2435 | Repite N5169830 / MG 7353. También aparece en POR MG, fila 5093. |

La fecha de la celda de la madre no permite determinar cuándo ni quién cometió el error de carga. Las bases históricas consultadas son archivos conservados actualmente; sus fechas de ingreso corresponden al antecedente registrado.

## Recorrido en Bejerman

Consultas directas de lectura sobre las bases productivas SBDASEP y SBDAMGBI en SAMTRONIC. Para ambas variantes, sus formas sin prefijo y VN5168930, se encontraron movimientos únicamente en SBDASEP y bajo **N5168930**.

| Fecha del comprobante | Comprobante | Movimiento | Cliente |
| --- | --- | --- | --- |
| 28/10/2025 | ENT 00000750 | +1 en STL | Sin cliente en la cabecera. Observación de partida: MG 7353. |
| 24/10/2025, cargado el 28/10/2025 | RTN R 00001-00025637 | -1 en STL | SIMPLE SALUD SA. |
| 28/04/2026 | RDA R 00004-00004201 | +1 en STR | SIMPLE SALUD SA. |
| 16/06/2026 | TRA 00001520 | -1 en STR y +1 en STL | Transferencia interna. |
| 16/06/2026 | RTA R 00004-00004569 | -1 en STL | GUARDIS RUBEN ALBERTO, nombre comercial Oxigax / C&G. |

La captura corresponde a este último RTA. La partida ya existía con esa misma serie desde octubre de 2025. Al consultar el 29/10/2026, el saldo registrado de N5168930 para el artículo 1115007 es **STR = 0 y STL = 0**. No se encontraron partidas ni movimientos para N5169830 en las dos bases consultadas. Estos saldos y comprobantes describen los registros del ERP, no una comprobación física de ubicación.

## Cómo quedó dividido en NEXORA

Se verificó el runtime de SERVERDATA y se consultó PostgreSQL dentro de `nexora-postgres`, base `servicio_tecnico`, con transacciones READ ONLY, tiempo límite de consulta y ROLLBACK.

1. La ficha **27002** tiene MG 7353 y serie **N5169830**. La auditoría registra que el **31/10/2025 a las 15:22:38** se cambió numero_serie de `MG 7353` a `N5169830`. Ese valor coincide con la madre. El usuario no quedó identificado en esa entrada de auditoría; no se puede atribuir la ejecución a una persona ni a un comando concreto.
2. Su OS **27002** conserva el informe preliminar con **N5168930**. Actualmente está en estado baja, mientras que la ficha conserva datos de alquiler a SIMPLE SALUD SA.
3. El **13/05/2026** se creó la ficha **29017**, con la serie **N5168930** y sin número MG, al registrar la OS **29278**, cuyo ingreso corresponde al 28/04/2026 y al RDA 4201.
4. La OS **29278** figura alquilada con el **RTA R 00004-00004569** del 16/06/2026. El job Bejerman **137**, de entrada a STR, está succeeded, artículo 1115007 y serie N5168930, sin error registrado.
5. La ficha histórica **20856**, con serie VN5168930, reúne las OS 20856 y 25738. También debe tenerse en cuenta si se regulariza la identidad del equipo.

La secuencia es consistente con una incorporación a NEXORA de la serie invertida de la madre y con la creación posterior de otra ficha al recibir el equipo con la serie usada en Bejerman. El cambio de serie y la creación de la segunda ficha están acreditados por auditoría; el mecanismo exacto que ejecutó el cambio de 2025 no quedó acreditado.

Hay además una inconsistencia independiente: NEXORA conserva SIMPLE SALUD SA en la ficha y el alquiler de la OS 29278, pero el último RTA de Bejerman está emitido a GUARDIS RUBEN ALBERTO. No debe suponerse la ubicación o el destinatario actual del equipo a partir de una sola de esas fuentes.

No hay imágenes adjuntas en ingreso_media para las OS 20856, 25738, 27002 y 29278.

## Alcance de una eventual regularización

La investigación respalda corregir la serie de MG 7353 en la madre a **N5168930**. En NEXORA se debe revisar la unificación de la identidad y la conservación de las OS, el MG y los antecedentes históricos antes de cambiar la ficha: asignar la serie directamente produciría un conflicto con la ficha 29017. También se debe conciliar el destinatario del alquiler con el RTA 4569.

Esta tarea no modificó las planillas, las fichas, los comprobantes ni el stock. No se ejecutaron pruebas en producción. Solo se generaron archivos de consulta y evidencia.

Evidencia estructurada: [investigacion_mg7353_20261029_evidencia.json](investigacion_mg7353_20261029_evidencia.json).
