// node --test tests/web/*.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { partirRenglon } from "../../web/js/renglones.js";

// "palabra" y [fórmula]; "·" = van pegadas (no se puede cortar ahí), "|" = corte sin espacio.
const ver = (tex) => partirRenglon(tex)?.map((p, i) => {
  const union = i === 0 ? "" : p.pegada ? "·" : p.espacio ? " " : "|";
  return union + (p.tipo === "palabra" ? p.tex.replace(/^\\text\{(.*)\}$/s, "$1") : `[${p.tex}]`);
}).join("");

test("el renglón de la captura se parte entre palabras y fórmulas", () => {
  const tex = String.raw`\text{Al mover } \theta \text{ un poquito: es un arco de radio } r = \rho\sin\varphi, \text{ mide } \rho\sin\varphi\, d\theta`;
  assert.equal(ver(tex), String.raw`Al mover [\theta] un poquito: es un arco de radio [r = \rho\sin\varphi,] mide [\rho\sin\varphi\, d\theta]`);
});

test("otros renglones reales de clase", () => {
  assert.equal(ver(String.raw`\rho \ge 0 \;:\; \text{distancia del punto al origen}`),
    String.raw`[\rho \ge 0 \;:\;]|distancia del punto al origen`);
  assert.equal(ver(String.raw`\text{masa} = \text{densidad} \times \text{volumen}`),
    String.raw`masa|[=]|densidad|[\times]|volumen`);
});

test("no se corta antes de una coma o un paréntesis que cierra, ni después de uno que abre", () => {
  assert.equal(ver(String.raw`\text{masa} = \sum (\text{densidad de cada cubito}) \times (\text{su volumen})`),
    String.raw`masa|[= \sum (]·densidad de cada cubito·[) \times (]·su volumen·[)]`);
  assert.equal(ver(String.raw`x\text{, y luego } y`), "[x]·, y luego [y]");
});

test("solo cuentan los \\text de nivel superior", () => {
  assert.equal(partirRenglon(String.raw`\frac{\text{casos a favor}}{\text{casos totales}} = p`), null);
  assert.equal(partirRenglon(String.raw`\left( \text{uno dos} \right) + x`), null);
  assert.equal(partirRenglon(String.raw`f(x) = \begin{cases} 1 \text{ si } x \ge 0 \\ 0 \text{ si no} \end{cases}`), null);
  assert.equal(ver(String.raw`\text{el valor } x_\text{max} \text{ es } \frac{\text{a b}}{2}`),
    String.raw`el valor [x_\text{max}] es [\frac{\text{a b}}{2}]`);
  assert.equal(ver(String.raw`\text{el } \text{área}^2 \text{ total}`), String.raw`el [\text{área}^2] total`);
});

test("sin texto, o si no es seguro partir, devuelve null", () => {
  for (const tex of ["", "x = 1 + 2", String.raw`\text{uno dos`, String.raw`\text{uno dos}}`, String.raw`\text{uno dos} \\ x`,
    String.raw`\text{uno dos} & x`, String.raw`\color{red} \text{uno dos} x`, String.raw`\large \text{uno dos}`,
    String.raw`\text{uno dos} \tag{1}`, String.raw`\text{uno dos} \right) x`, String.raw`\hat\text{uno dos}`,
    String.raw`\text{uno dos} % nota`]) assert.equal(partirRenglon(tex), null, tex);
});

test("llaves escapadas, fórmulas dentro del texto y negritas", () => {
  assert.equal(ver(String.raw`\text{conjunto } \{1, 2\} \text{ con el 5\% extra}`), String.raw`conjunto [\{1, 2\}] con el 5\% extra`);
  assert.equal(ver(String.raw`\text{si $x > 0$ entonces} y`), String.raw`si $x > 0$ entonces|[y]`);
  assert.deepEqual(partirRenglon(String.raw`\textbf{muy importante}`).map((p) => p.tex), [String.raw`\textbf{muy}`, String.raw`\textbf{importante}`]);
});
