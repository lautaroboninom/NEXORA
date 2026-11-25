import { useEffect, useId, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { etiquetaSubrubro, filtrarSubrubros } from "../lib/subrubros-busqueda";

// Elegir un subrubro escribiendo: filtra por código o nombre mientras se escribe. Con la lista
// cerrada muestra el subrubro elegido; si se escribe algo y no se elige nada, al salir del campo
// vuelve al que estaba. Vaciar el texto deja el subrubro sin elegir.
export default function SubrubroSelect({
  id,
  value,
  onChange,
  options,
  placeholder = "Escribí para buscar un subrubro",
  className = "border rounded p-2",
}) {
  const [open, setOpen] = useState(false);
  // Lo escrito desde que se abrió la lista; mientras sea null se ven todos los subrubros.
  const [typed, setTyped] = useState(null);
  const [highlight, setHighlight] = useState(-1);
  const inputRef = useRef(null);
  const listRef = useRef(null);
  const listId = useId();

  const all = options || [];
  const selected = all.find((row) => row.codigo === value) || null;
  const visible = filtrarSubrubros(all, typed ?? "");
  const showList = open && all.length > 0;

  useEffect(() => {
    if (showList && highlight >= 0) listRef.current?.children[highlight]?.scrollIntoView?.({ block: "nearest" });
  }, [showList, highlight]);

  const openList = () => {
    setTyped(null);
    setHighlight(selected ? all.indexOf(selected) : -1);
    setOpen(true);
  };

  const pick = (row) => {
    onChange(row.codigo);
    setTyped(null);
    setOpen(false);
  };

  const handleKeyDown = (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!showList) {
        openList();
        return;
      }
      if (!visible.length) return;
      const step = e.key === "ArrowDown" ? 1 : -1;
      setHighlight((index) =>
        index < 0 ? (step > 0 ? 0 : visible.length - 1) : (index + step + visible.length) % visible.length
      );
    } else if (e.key === "Enter" && showList) {
      // Con la lista abierta, Enter elige; no debe enviar el formulario.
      e.preventDefault();
      if (highlight >= 0 && highlight < visible.length) pick(visible[highlight]);
      else if (visible.length === 1) pick(visible[0]);
    } else if (e.key === "Escape" && showList) {
      e.preventDefault();
      setOpen(false);
    }
  };

  return (
    <div className="relative">
      <input
        id={id}
        ref={inputRef}
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && highlight >= 0 ? `${listId}-${highlight}` : undefined}
        autoComplete="off"
        className={`${className} w-full pr-8`}
        value={typed ?? (selected ? etiquetaSubrubro(selected) : "")}
        placeholder={placeholder}
        onFocus={(e) => {
          openList();
          // Con el texto seleccionado, lo que se escribe reemplaza al subrubro elegido.
          e.target.select();
        }}
        onClick={() => { if (!open) openList(); }}
        onBlur={() => {
          setOpen(false);
          setTyped(null);
        }}
        onKeyDown={handleKeyDown}
        onChange={(e) => {
          const text = e.target.value;
          setTyped(text);
          setOpen(true);
          setHighlight(filtrarSubrubros(all, text).length ? 0 : -1);
          if (!text.trim() && value) onChange("");
        }}
      />
      <button
        type="button"
        tabIndex={-1}
        aria-label="Ver los subrubros"
        title="Ver los subrubros"
        className="absolute inset-y-0 right-0 flex items-center px-2 text-gray-500 hover:text-gray-800 disabled:opacity-60"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          if (showList) {
            setOpen(false);
            return;
          }
          inputRef.current?.focus();
          openList();
        }}
      >
        <ChevronDown className="h-4 w-4" aria-hidden="true" />
      </button>
      {showList && (
        <ul
          id={listId}
          ref={listRef}
          role="listbox"
          className="absolute z-30 mt-1 w-full max-h-60 overflow-auto rounded border bg-white text-sm font-normal text-gray-900 shadow"
          onMouseDown={(e) => e.preventDefault()}
        >
          {visible.map((row, index) => (
            <li
              key={row.codigo}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={row.codigo === value}
              className={`cursor-pointer px-2 py-1 ${index === highlight ? "bg-gray-100" : ""} ${
                row.codigo === value ? "font-semibold" : ""
              }`}
              onMouseEnter={() => setHighlight(index)}
              onClick={() => pick(row)}
            >
              {etiquetaSubrubro(row)}
            </li>
          ))}
          {!visible.length && (
            <li className="px-2 py-1 text-xs text-gray-500">Ningún subrubro coincide con lo escrito.</li>
          )}
        </ul>
      )}
    </div>
  );
}
