// node --test tests/web/*.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { conectar } from "../../web/js/conexion.js";

test("un mensaje que no es JSON se ignora, queda en la consola y los siguientes llegan", (t) => {
  let ws;
  globalThis.location = { host: "localhost:1" };
  globalThis.WebSocket = class { constructor() { ws = this; } };
  const consola = t.mock.method(console, "error", () => {});
  const recibidos = [];
  conectar((m) => recibidos.push(m), () => {});

  ws.onmessage({ data: '{"tipo": "elemento", "y": NaN}' });
  ws.onmessage({ data: '{"tipo": "limpiar"}' });

  assert.deepEqual(recibidos, [{ tipo: "limpiar" }]);
  assert.equal(consola.mock.callCount(), 1);
});
