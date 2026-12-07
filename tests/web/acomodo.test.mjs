// node --test tests/web/*.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { SEPARACION as S, acomodar } from "../../web/js/lienzo.js";

const ALTO = 700;
const e = (id, w, h, { grupo = null, junto = null, debajo = null } = {}) => ({
  id, w, h, grupo,
  posicion: junto ? { relativo_a: junto, lado: "derecha" } : debajo ? { relativo_a: debajo, lado: "abajo" } : null,
});
const caja = (rs) => {
  const x = Math.min(...rs.map((r) => r.x)), y = Math.min(...rs.map((r) => r.y));
  return { x, y, w: Math.max(...rs.map((r) => r.x + r.w)) - x, h: Math.max(...rs.map((r) => r.y + r.h)) - y };
};
const chocan = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

// Todas puestas, nada encimado y nadie ajeno dentro del rectángulo de un grupo.
function revisar(els, pos) {
  for (const a of els) {
    assert.ok(Number.isFinite(pos[a.id]?.x) && Number.isFinite(pos[a.id]?.y), `falta ${a.id}`);
    for (const b of els) if (a.id < b.id) assert.ok(!chocan(pos[a.id], pos[b.id]), `${a.id} encima de ${b.id}`);
  }
  assert.equal(Object.keys(pos).length, els.length);
  for (const g of new Set(els.map((x) => x.grupo).filter(Boolean))) {
    const c = caja(els.filter((x) => x.grupo === g).map((x) => pos[x.id]));
    for (const x of els) if (x.grupo !== g) assert.ok(!chocan(c, pos[x.id]), `${x.id} se metió en el grupo ${g}`);
  }
}

test("dentro del grupo: una debajo de otra y, si no cabe de alto, columna a la derecha", () => {
  const els = [e("f", 400, 150, { grupo: "g" }), e("p", 500, 250, { grupo: "g" }), e("c", 640, 450, { grupo: "g" })];
  const pos = acomodar(els, ALTO);
  assert.deepEqual(pos.f, { x: 0, y: 0, w: 400, h: 150 });
  assert.deepEqual(pos.p, { x: 0, y: 150 + S, w: 500, h: 250 });
  assert.deepEqual(pos.c, { x: 500 + S, y: 0, w: 640, h: 450 });
});

test("una tarjeta puesta entre dos del grupo no las separa", () => {
  const els = [e("a", 300, 150, { grupo: "g" }), e("x", 300, 150), e("b", 300, 150, { grupo: "g" })];
  const pos = acomodar(els, ALTO);
  revisar(els, pos);
  assert.equal(pos.b.y, 150 + S);
  assert.equal(pos.x.y, 300 + 2 * S);
});

test("junto_a y debajo_de funcionan entre tarjetas del mismo grupo", () => {
  const els = [e("z", 200, 100), e("a", 300, 150, { grupo: "g" }), e("b", 300, 150, { grupo: "g", junto: "a" })];
  const pos = acomodar(els, ALTO);
  revisar(els, pos);
  assert.deepEqual([pos.b.x, pos.b.y], [pos.a.x + 300 + S, pos.a.y]);
});

test("hacia fuera del grupo, solo cuenta la posición de la primera y mueve el bloque entero", () => {
  const els = [e("z", 200, 100), e("y", 200, 100), e("a", 300, 150, { grupo: "g", junto: "z" }),
    e("b", 300, 150, { grupo: "g", debajo: "y" })];
  const pos = acomodar(els, ALTO);
  revisar(els, pos);
  assert.deepEqual([pos.a.x, pos.a.y], [200 + S, 0]);
  assert.deepEqual([pos.b.x, pos.b.y], [200 + S, 150 + S]);
});

test("una tarjeta de fuera junto a una del grupo va junto al bloque entero", () => {
  const els = [e("a", 300, 150, { grupo: "g" }), e("b", 500, 150, { grupo: "g" }),
    e("x", 200, 100, { junto: "a" }), e("y", 200, 100, { debajo: "a" })];
  const pos = acomodar(els, ALTO);
  revisar(els, pos);
  assert.deepEqual([pos.x.x, pos.x.y], [500 + S, 0]);
  assert.deepEqual([pos.y.x, pos.y.y], [0, 300 + 2 * S]);
});

test("un ciclo entre bloques no se queda atorado", () => {
  const els = [e("a", 300, 150, { grupo: "g", junto: "x" }), e("b", 300, 150, { grupo: "g" }), e("x", 200, 100, { junto: "b" })];
  revisar(els, acomodar(els, ALTO));
});

test("un grupo de una sola tarjeta se acomoda igual que sin grupo", () => {
  const con = [e("a", 300, 400), e("b", 300, 200, { grupo: "g" }), e("c", 300, 200, { junto: "b" }), e("d", 300, 200)];
  assert.deepEqual(acomodar(con, ALTO), acomodar(con.map((x) => ({ ...x, grupo: null })), ALTO));
});

test("al azar: nada encimado, los grupos quedan juntos y el resultado es estable", () => {
  let semilla = 7;
  const azar = (n) => (semilla = (semilla * 1103515245 + 12345) % 2147483648) % n;
  for (let vuelta = 0; vuelta < 3000; vuelta++) {
    const els = [];
    const n = 1 + azar(9);
    for (let i = 0; i < n; i++) {
      const otro = `t${azar(n)}`;
      const r = azar(4);
      els.push(e(`t${i}`, 200 + azar(700), 80 + azar(500), {
        grupo: [null, "g1", "g2"][azar(3)], junto: r === 0 && otro !== `t${i}` ? otro : null, debajo: r === 1 && otro !== `t${i}` ? otro : null,
      }));
    }
    const pos = acomodar(els, ALTO);
    revisar(els, pos);
    assert.deepEqual(acomodar(els, ALTO), pos);
  }
});
