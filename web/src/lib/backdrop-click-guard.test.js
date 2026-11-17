import test from "node:test";
import assert from "node:assert/strict";
import { installBackdropClickGuard, shouldDiscardBackdropClick } from "./backdrop-click-guard.js";

const fondo = { nombre: "fondo" };
const cuadro = { nombre: "cuadro" };
const campo = { nombre: "campo" };
const boton = { nombre: "botón" };
const iconoDelBoton = { nombre: "ícono del botón" };
const esFondo = (element) => element === fondo;

function decidir(target, pressTarget, releaseTarget, detail = 1) {
  return shouldDiscardBackdropClick({ target, pressTarget, releaseTarget, detail, isOverlay: esFondo });
}

test("apretar adentro del cuadro y soltar sobre el fondo no cierra el modal", () => {
  // El caso que molestaba: seleccionar el texto de un campo y soltar afuera.
  assert.equal(decidir(fondo, campo, fondo), true);
});

test("apretar sobre el fondo y soltar adentro del cuadro tampoco lo cierra", () => {
  assert.equal(decidir(fondo, fondo, cuadro), true);
});

test("un click entero sobre el fondo sigue cerrando el modal", () => {
  assert.equal(decidir(fondo, fondo, fondo), false);
});

test("los clicks adentro del cuadro no se tocan", () => {
  assert.equal(decidir(campo, campo, campo), false);
  // Apretar en el ícono y soltar en el texto del mismo botón: el click llega al botón.
  assert.equal(decidir(boton, iconoDelBoton, boton), false);
  // Arrastrar entre dos campos del cuadro: el click llega al cuadro, que no es un fondo.
  assert.equal(decidir(cuadro, campo, boton), false);
});

test("los clicks de teclado o de código no se tocan aunque caigan en el fondo", () => {
  assert.equal(decidir(fondo, campo, fondo, 0), false);
  assert.equal(decidir(fondo, null, null, 0), false);
});

function documentoFalso() {
  const listeners = new Map();
  return {
    listeners,
    addEventListener(type, listener, capture) {
      assert.equal(capture, true, `${type} tiene que escucharse en captura, antes que React`);
      listeners.set(type, listener);
    },
    removeEventListener(type, listener) {
      if (listeners.get(type) === listener) listeners.delete(type);
    },
    disparar(type, target, detail = 1) {
      let cortado = false;
      listeners.get(type)?.({ target, detail, stopPropagation: () => { cortado = true; } });
      return cortado;
    },
  };
}

test("el guardia corta el click que no empezó y terminó en el fondo", () => {
  const doc = documentoFalso();
  installBackdropClickGuard(doc, { isOverlay: esFondo });

  doc.disparar("pointerdown", campo);
  doc.disparar("pointerup", fondo);
  assert.equal(doc.disparar("click", fondo), true);

  doc.disparar("pointerdown", fondo);
  doc.disparar("pointerup", fondo);
  assert.equal(doc.disparar("click", fondo), false);
});

test("un arrastre cancelado no deja marcado el próximo click de teclado", () => {
  const doc = documentoFalso();
  installBackdropClickGuard(doc, { isOverlay: esFondo });

  doc.disparar("pointerdown", campo);
  doc.disparar("pointercancel", campo);
  assert.equal(doc.disparar("click", boton, 0), false);
});

test("desinstalar el guardia saca todos los listeners", () => {
  const doc = documentoFalso();
  const desinstalar = installBackdropClickGuard(doc, { isOverlay: esFondo });
  assert.equal(doc.listeners.size, 4);
  desinstalar();
  assert.equal(doc.listeners.size, 0);
});
