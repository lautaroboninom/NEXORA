import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { HelpCircle } from "lucide-react";

const GAP = 8;

/**
 * Signo de pregunta con una explicación corta. Se abre al pasar el puntero, con el teclado
 * o tocándolo (en tablets y celulares no hay "pasar el puntero"); un toque lo deja fijo
 * hasta tocar afuera o apretar Escape.
 */
export default function HelpTip({ children, label = "Más información", className = "" }) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [position, setPosition] = useState(null);
  const triggerRef = useRef(null);
  const bubbleRef = useRef(null);
  const id = useId();
  const close = () => { setPinned(false); setOpen(false); setPosition(null); };

  useLayoutEffect(() => {
    if (!open) return;
    const trigger = triggerRef.current?.getBoundingClientRect();
    const bubble = bubbleRef.current?.getBoundingClientRect();
    if (!trigger || !bubble) return;
    const left = Math.max(GAP, Math.min(trigger.left + trigger.width / 2 - bubble.width / 2, window.innerWidth - bubble.width - GAP));
    const above = trigger.top - bubble.height - GAP;
    setPosition({ left, top: above >= GAP ? above : trigger.bottom + GAP });
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    // En captura y cortando la propagación: Escape cierra la ayuda, no el modal de atrás.
    const onKeyDown = (event) => { if (event.key === "Escape") { event.stopPropagation(); close(); } };
    const onPointerDown = (event) => {
      if (!triggerRef.current?.contains(event.target) && !bubbleRef.current?.contains(event.target)) close();
    };
    document.addEventListener("keydown", onKeyDown, true);
    document.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("keydown", onKeyDown, true);
      document.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [open]);

  return <>
    <button ref={triggerRef} type="button" aria-label={label} aria-describedby={open ? id : undefined}
      className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full align-middle text-slate-400 hover:text-blue-600 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${className}`}
      onMouseEnter={() => setOpen(true)} onMouseLeave={() => { if (!pinned) close(); }}
      onFocus={() => setOpen(true)} onBlur={() => { if (!pinned) close(); }}
      onClick={(event) => { event.preventDefault(); event.stopPropagation(); if (pinned) close(); else { setPinned(true); setOpen(true); } }}>
      <HelpCircle size={15} aria-hidden="true" />
    </button>
    {open && createPortal(
      <div ref={bubbleRef} id={id} role="tooltip"
        className="fixed z-[70] w-max rounded-md bg-slate-900 px-3 py-2 text-left text-xs font-normal normal-case leading-relaxed text-white shadow-lg"
        style={{ maxWidth: "min(18rem, calc(100vw - 1rem))", left: position?.left ?? 0, top: position?.top ?? 0, visibility: position ? "visible" : "hidden" }}>
        {children}
      </div>,
      document.body,
    )}
  </>;
}
