// Búsqueda de subrubros al escribir: cada palabra por separado, en el código o en el nombre,
// sin importar mayúsculas ni acentos («pila 3v» encuentra «1509 - PILAS Y BATERÍAS 3V»).
import { palabras, plano } from "./repuestos-filtro.js";

export const etiquetaSubrubro = (row) =>
  row?.nombre ? `${row.codigo} - ${row.nombre}` : String(row?.codigo ?? "");

export function filtrarSubrubros(subrubros, texto) {
  const lista = subrubros || [];
  const buscadas = palabras(texto);
  if (!buscadas.length) return lista;
  return lista.filter((row) => {
    const etiqueta = plano(etiquetaSubrubro(row));
    return buscadas.every((palabra) => etiqueta.includes(palabra));
  });
}
