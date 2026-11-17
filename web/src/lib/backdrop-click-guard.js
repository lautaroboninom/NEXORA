// web/src/lib/backdrop-click-guard.js
//
// Que un modal no se cierre cuando se suelta el click afuera del cuadro.
//
// Casi todos los modales se cierran con un `onClick` en el fondo oscuro (un `fixed inset-0`)
// y el cuadro corta la propagación con `stopPropagation`. Pero si el botón se aprieta adentro
// del cuadro (seleccionando el texto de un campo, por ejemplo) y se suelta sobre el fondo, el
// navegador dispara el `click` en el ancestro común de los dos puntos, que es el fondo: el
// cuadro nunca ve ese click y el modal se cierra.
//
// En vez de corregir cada modal por separado, la página escucha antes que React y un click
// sobre un fondo de modal sólo sigue de largo si se apretó y se soltó sobre ese mismo fondo.
// Cubre los modales que ya existen y los que se agreguen, sin tocarlos.

/**
 * El elemento es un fondo de modal: posición fija y cubriendo la ventana entera.
 * Un botón flotante o un menú desplegable también son fijos, pero no ocupan la pantalla.
 */
export function isViewportOverlay(element) {
  const doc = element?.ownerDocument;
  const view = doc?.defaultView;
  if (!view || typeof element.getBoundingClientRect !== "function") return false;
  if (view.getComputedStyle(element).position !== "fixed") return false;
  const rect = element.getBoundingClientRect();
  // En el celular la barra del navegador cambia el alto de la ventana: se compara contra
  // la medida más chica para que el fondo siga contando como pantalla completa.
  const viewportWidth = Math.min(view.innerWidth, doc.documentElement.clientWidth || view.innerWidth);
  const viewportHeight = Math.min(view.innerHeight, doc.documentElement.clientHeight || view.innerHeight);
  return rect.width >= viewportWidth - 2 && rect.height >= viewportHeight - 2;
}

/**
 * Decide si hay que descartar un click.
 *
 * `target` es donde el navegador entregó el click; `pressTarget` y `releaseTarget`, los
 * elementos donde se apretó y se soltó el botón. `detail` es el del evento: vale 0 cuando
 * el click no viene del mouse ni del dedo (Enter o espacio sobre un botón, `element.click()`),
 * y esos clicks nunca se tocan.
 */
export function shouldDiscardBackdropClick({ target, pressTarget, releaseTarget, detail, isOverlay = isViewportOverlay }) {
  if (!detail) return false;
  if (pressTarget === target && releaseTarget === target) return false;
  return Boolean(target && isOverlay(target));
}

/**
 * Instala el guardia en el documento. Escucha en la fase de captura del documento, que
 * corre antes que los manejadores de React (React escucha en el contenedor raíz).
 * Devuelve la función que lo desinstala.
 */
export function installBackdropClickGuard(doc = globalThis.document, { isOverlay = isViewportOverlay } = {}) {
  if (!doc?.addEventListener) return () => {};
  let pressTarget = null;
  let releaseTarget = null;

  const onPointerDown = (event) => {
    pressTarget = event.target;
    releaseTarget = null;
  };
  const onPointerUp = (event) => {
    releaseTarget = event.target;
  };
  const onPointerCancel = () => {
    pressTarget = null;
    releaseTarget = null;
  };
  const onClick = (event) => {
    const discard = shouldDiscardBackdropClick({
      target: event.target,
      pressTarget,
      releaseTarget,
      detail: event.detail,
      isOverlay,
    });
    pressTarget = null;
    releaseTarget = null;
    if (discard) event.stopPropagation();
  };

  doc.addEventListener("pointerdown", onPointerDown, true);
  doc.addEventListener("pointerup", onPointerUp, true);
  doc.addEventListener("pointercancel", onPointerCancel, true);
  doc.addEventListener("click", onClick, true);
  return () => {
    doc.removeEventListener("pointerdown", onPointerDown, true);
    doc.removeEventListener("pointerup", onPointerUp, true);
    doc.removeEventListener("pointercancel", onPointerCancel, true);
    doc.removeEventListener("click", onClick, true);
  };
}
