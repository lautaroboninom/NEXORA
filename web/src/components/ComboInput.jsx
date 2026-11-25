import { forwardRef, useId, useImperativeHandle, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";

const normalizeText = (value) =>
  String(value ?? "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .trim()
    .toLowerCase();

const toOption = (option) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "");
    return { value, label: String(option.label ?? value), detail: option.detail ? String(option.detail) : "" };
  }
  const value = String(option ?? "");
  return { value, label: value, detail: "" };
};

// Campo de texto con lista de sugerencias propia. Reemplaza al <datalist> nativo, que el navegador
// muestra como un globo oscuro, recorta el texto y esconde las opciones que no coinciden con lo cargado.
// `onChange` recibe el texto, no el evento. Las opciones pueden ser textos o { value, label, detail }.
const ComboInput = forwardRef(function ComboInput(
  {
    value,
    onChange,
    options,
    disabled = false,
    className = "w-full",
    inputClassName = "border rounded p-2",
    toggleLabel = "Ver las opciones",
    emptyText = "Ninguna opción coincide con lo escrito.",
    onFocus,
    onBlur,
    onKeyDown,
    ...inputProps
  },
  ref
) {
  const [open, setOpen] = useState(false);
  // Lo escrito desde que se abrió la lista; mientras sea null se ven todas las opciones.
  const [typed, setTyped] = useState(null);
  const [highlight, setHighlight] = useState(-1);
  const inputRef = useRef(null);
  const listId = useId();
  useImperativeHandle(ref, () => inputRef.current);

  const all = (options || []).map(toOption).filter((option) => option.value !== "");
  const needle = normalizeText(typed);
  const visible = needle
    ? all.filter((option) => normalizeText(`${option.value} ${option.label} ${option.detail}`).includes(needle))
    : all;
  const current = normalizeText(value);
  const showList = open && !disabled && all.length > 0;

  const openList = () => {
    setTyped(null);
    setHighlight(-1);
    setOpen(true);
  };

  const pick = (option) => {
    onChange?.(option.value);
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
      return;
    }
    if (e.key === "Enter" && showList && highlight >= 0 && highlight < visible.length) {
      e.preventDefault();
      pick(visible[highlight]);
      return;
    }
    if (e.key === "Escape" && showList) {
      e.preventDefault();
      setOpen(false);
      return;
    }
    onKeyDown?.(e);
  };

  return (
    <div className={`relative ${className}`}>
      <input
        {...inputProps}
        ref={inputRef}
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && highlight >= 0 ? `${listId}-${highlight}` : undefined}
        autoComplete="off"
        className={`${inputClassName} w-full ${all.length && !disabled ? "pr-8" : ""}`}
        value={value ?? ""}
        disabled={disabled}
        onFocus={(e) => {
          openList();
          onFocus?.(e);
        }}
        onBlur={(e) => {
          setOpen(false);
          onBlur?.(e);
        }}
        onKeyDown={handleKeyDown}
        onChange={(e) => {
          onChange?.(e.target.value);
          setTyped(e.target.value);
          setHighlight(-1);
          setOpen(true);
        }}
      />
      {all.length > 0 && !disabled && (
        <button
          type="button"
          tabIndex={-1}
          aria-label={toggleLabel}
          title={toggleLabel}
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
          className="absolute left-0 z-30 mt-1 min-w-full max-w-[min(32rem,90vw)] max-h-60 overflow-auto rounded border bg-white text-left text-sm font-normal text-gray-900 shadow-lg"
          onMouseDown={(e) => e.preventDefault()}
        >
          {visible.map((option, index) => (
            <li
              key={`${option.value}-${index}`}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === highlight}
              className={`cursor-pointer px-2 py-1 ${index === highlight ? "bg-gray-100" : ""}`}
              onMouseEnter={() => setHighlight(index)}
              onClick={() => pick(option)}
            >
              <div className={`whitespace-normal break-words ${normalizeText(option.value) === current ? "font-semibold" : ""}`}>
                {option.label}
              </div>
              {option.detail && <div className="whitespace-normal text-xs text-gray-500">{option.detail}</div>}
            </li>
          ))}
          {!visible.length && <li className="px-2 py-1 text-xs text-gray-500">{emptyText}</li>}
        </ul>
      )}
    </div>
  );
});

export default ComboInput;
