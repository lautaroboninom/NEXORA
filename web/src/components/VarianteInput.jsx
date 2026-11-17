import { useId, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";

const normalizeText = (value) =>
  String(value || "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .trim()
    .toLowerCase();

// Campo de variante con lista propia. El <datalist> nativo solo sugiere lo que coincide con el texto
// del campo, así que con una variante ya cargada escondía las demás variantes del modelo.
export default function VarianteInput({
  value,
  onChange,
  options,
  disabled = false,
  placeholder,
  className = "w-full",
  inputClassName = "border rounded p-2",
}) {
  const [open, setOpen] = useState(false);
  // Lo escrito desde que se abrió la lista; mientras sea null se ven todas las variantes.
  const [typed, setTyped] = useState(null);
  const [highlight, setHighlight] = useState(-1);
  const inputRef = useRef(null);
  const listId = useId();

  const all = options || [];
  const needle = normalizeText(typed);
  const visible = needle ? all.filter((option) => normalizeText(option).includes(needle)) : all;
  const current = normalizeText(value);
  const showList = open && !disabled && all.length > 0;

  const openList = () => {
    setTyped(null);
    setHighlight(-1);
    setOpen(true);
  };

  const pick = (option) => {
    onChange(option);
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
    } else if (e.key === "Enter" && showList && highlight >= 0 && highlight < visible.length) {
      e.preventDefault();
      pick(visible[highlight]);
    } else if (e.key === "Escape" && showList) {
      e.preventDefault();
      setOpen(false);
    }
  };

  return (
    <div className={`relative ${className}`}>
      <input
        ref={inputRef}
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && highlight >= 0 ? `${listId}-${highlight}` : undefined}
        autoComplete="off"
        className={`${inputClassName} w-full ${all.length && !disabled ? "pr-8" : ""}`}
        value={value ?? ""}
        placeholder={placeholder}
        disabled={disabled}
        onFocus={openList}
        onBlur={() => setOpen(false)}
        onKeyDown={handleKeyDown}
        onChange={(e) => {
          onChange(e.target.value);
          setTyped(e.target.value);
          setHighlight(-1);
          setOpen(true);
        }}
      />
      {all.length > 0 && !disabled && (
        <button
          type="button"
          tabIndex={-1}
          aria-label="Ver las variantes del modelo"
          title="Ver las variantes del modelo"
          className="absolute inset-y-0 right-0 flex items-center px-2 text-gray-500 hover:text-gray-800"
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
      )}
      {showList && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-30 mt-1 w-full max-h-60 overflow-auto rounded border bg-white text-sm font-normal text-gray-900 shadow"
          onMouseDown={(e) => e.preventDefault()}
        >
          {visible.map((option, index) => (
            <li
              key={`${option}-${index}`}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === highlight}
              className={`cursor-pointer px-2 py-1 ${index === highlight ? "bg-gray-100" : ""} ${
                normalizeText(option) === current ? "font-semibold" : ""
              }`}
              onMouseEnter={() => setHighlight(index)}
              onClick={() => pick(option)}
            >
              {option}
            </li>
          ))}
          {!visible.length && (
            <li className="px-2 py-1 text-xs text-gray-500">Ninguna variante del modelo coincide con lo escrito.</li>
          )}
        </ul>
      )}
    </div>
  );
}
