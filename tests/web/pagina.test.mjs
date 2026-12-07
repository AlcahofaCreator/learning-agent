// node --test tests/web/*.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const html = readFileSync(new URL("../../web/index.html", import.meta.url), "utf8");
const etiquetas = html.match(/<(?:script|link|input)\b[^>]*>/g);

// sha384 de cada archivo, igual en su CDN y en el paquete de npm de la misma versión.
const EXTERNOS = {
  "https://cdn.jsdelivr.net/npm/katex@0.16.22/dist/katex.min.css": "5TcZemv2l/9On385z///+d7MSYlvIEw9FuZTIdZ14vJLqWphw7e7ZPuOiCHJcFCP",
  "https://cdn.jsdelivr.net/npm/katex@0.16.22/dist/katex.min.js": "cMkvdD8LoxVzGF/RPUKAcvmm49FQ0oxwDF3BGKtDXcEc+T1b2N+teh/OJfpU0jr6",
  "https://cdn.plot.ly/plotly-2.35.2.min.js": "cCVCZkAjYNxaYKbM8lsArLznDF/SvMFr1jcZrvOpSTCa0W40ZAdLzHCEulnUa5i7",
};

test("lo que se carga de un CDN se verifica con integrity (las fuentes de Google cambian según el navegador)", () => {
  const externas = etiquetas.filter((e) => /(?:src|href)="(?:https?:)?\/\//.test(e) && !/fonts\.(googleapis|gstatic)\.com/.test(e));
  assert.equal(externas.length, Object.keys(EXTERNOS).length);
  for (const e of externas) {
    const url = e.match(/(?:src|href)="([^"]+)"/)[1];
    assert.ok(url in EXTERNOS, `${url} no está en la lista`);
    assert.ok(e.includes(`integrity="sha384-${EXTERNOS[url]}"`), `${url} sin el integrity esperado`);
    assert.ok(e.includes('crossorigin="anonymous"'), `${url} sin crossorigin`);
  }
});

test("la caja de texto no deja escribir más de lo que el servidor lee (MAX_TEXTO en clase.py)", () => {
  const clase = readFileSync(new URL("../../src/tutor/orquestador/clase.py", import.meta.url), "utf8");
  const maximo = clase.match(/^MAX_TEXTO = (\d+)/m)[1];
  assert.ok(etiquetas.find((e) => e.includes('id="caja-texto"')).includes(`maxlength="${maximo}"`));
});
