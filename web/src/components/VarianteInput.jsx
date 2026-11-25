import ComboInput from "./ComboInput";

// Campo de variante: muestra todas las variantes del modelo aunque ya haya una cargada.
export default function VarianteInput(props) {
  return (
    <ComboInput
      toggleLabel="Ver las variantes del modelo"
      emptyText="Ninguna variante del modelo coincide con lo escrito."
      {...props}
    />
  );
}
