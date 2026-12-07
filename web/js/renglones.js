// Renglones de LaTeX (fórmulas y pasos). El que cabe en su tarjeta se dibuja como una sola
// fórmula de KaTeX; el que no cabe se parte entre las palabras de sus \text{…}, como un
// párrafo, y si una fórmula sola es más ancha que la tarjeta se achica solo esa.

const TEXTO = /^\\text(?:rm|bf|it)?\s*\{/;
const COMANDO = /^\\(?:[a-zA-Z]+\*?|[\s\S])/;
// Afectan a lo que sigue (o a todo el renglón): partirlo cambiaría cómo se ve.
const NO_SE_PARTE = /^\\(?:\\|cr|newline|tag\*?|color|def|gdef|newcommand|displaystyle|textstyle|scriptstyle|scriptscriptstyle|tiny|scriptsize|footnotesize|small|normalsize|large|Large|LARGE|huge|Huge|rm|bf|it|sf|tt)$/;
// Toman lo que sigue como argumento aunque no lleve llaves: \hat\text{…}.
const PIDE_ARGUMENTO = /(?:[\^_]|\\(?:[dtc]?frac|[dt]?binom|sqrt|hat|widehat|bar|vec|dot|ddot|tilde|widetilde|overline|underline|overbrace|underbrace|boxed|cancel|bcancel|xcancel|math[a-z]+|operatorname\*?|boldsymbol|bm|not|stackrel|overset|underset))\s*$/;
const LETRA_KATEX = 1.21; // em de .katex en katex.min.css
const SOLO_ESPACIO = /^(?:\\[,;:!> ]|\\q?quad|~|\s)*$/;

// Índice justo después de la llave que cierra la de `i`, o -1.
function finDeLlave(tex, i) {
  let nivel = 0;
  for (; i < tex.length; i++) {
    if (tex[i] === "\\") i++;
    else if (tex[i] === "{") nivel++;
    else if (tex[i] === "}" && --nivel === 0) return i + 1;
  }
  return -1;
}

// Corta por espacios, sin entrar en llaves ni en fórmulas $…$.
function palabrasDe(texto) {
  const palabras = [];
  let actual = "";
  let nivel = 0;
  let formula = false;
  for (let i = 0; i < texto.length; i++) {
    const c = texto[i];
    if (c === "\\") { actual += c + (texto[++i] ?? ""); continue; }
    if (c === "{") nivel++;
    else if (c === "}") nivel--;
    else if (c === "$") formula = !formula;
    if (/\s/.test(c) && nivel === 0 && !formula) {
      if (actual) palabras.push(actual);
      actual = "";
    } else actual += c;
  }
  if (actual) palabras.push(actual);
  return palabras;
}

// Separa un renglón en piezas {tipo: "palabra" | "formula", tex, espacio, pegada}:
// `espacio`, si hay un espacio antes; `pegada`, si no se puede cortar antes de ella.
// null: no hay por dónde partirlo, o no es seguro.
export function partirRenglon(tex) {
  const piezas = [];
  let formula = "";
  let espacio = false;
  let dentro = 0; // \left…\right y entornos abiertos
  let hayTexto = false;

  // `inicio` y `fin`: primer y último carácter visible, para saber si va pegada a su vecina.
  const agregar = (tipo, contenido, texPieza) => {
    const previa = piezas.at(-1);
    const pegada = !!previa && !espacio && (/^[,.;:!?)\]]/.test(contenido) || /[(\[¿¡]$/.test(previa.contenido));
    piezas.push({ tipo, tex: texPieza, espacio, pegada, contenido });
    espacio = false;
  };
  const cerrarFormula = () => {
    const f = formula.trim();
    formula = "";
    if (SOLO_ESPACIO.test(f)) { if (f) espacio = true; }
    else agregar("formula", f, f);
  };

  for (let i = 0; i < tex.length;) {
    const c = tex[i];
    if (c === "&" || c === "%" || c === "}") return null;
    if (c === "{") {
      const fin = finDeLlave(tex, i);
      if (fin < 0) return null;
      formula += tex.slice(i, fin);
      i = fin;
      continue;
    }
    if (c !== "\\") { formula += c; i++; continue; }

    const resto = tex.slice(i);
    const texto = TEXTO.exec(resto);
    if (texto) {
      const abre = i + texto[0].length - 1;
      const fin = finDeLlave(tex, abre);
      if (fin < 0) return null;
      const esArgumento = PIDE_ARGUMENTO.test(formula);
      if (esArgumento && !/[\^_]\s*$/.test(formula)) return null;
      if (dentro || esArgumento || /^\s*[\^_]/.test(tex.slice(fin))) {
        formula += tex.slice(i, fin);
      } else {
        cerrarFormula();
        const contenido = tex.slice(abre + 1, fin - 1);
        const comando = tex.slice(i, abre).trim();
        if (/^\s/.test(contenido)) espacio = true;
        for (const p of palabrasDe(contenido)) {
          agregar("palabra", p, `${comando}{${p}}`);
          espacio = true;
        }
        espacio = /\s$/.test(contenido) || (espacio && !contenido.trim());
        hayTexto = true;
      }
      i = fin;
      continue;
    }
    const comando = COMANDO.exec(resto)?.[0];
    if (!comando) return null;
    if (comando === "\\left" || comando === "\\begin") dentro++;
    else if (comando === "\\right" || comando === "\\end") { if (--dentro < 0) return null; }
    else if (!dentro && NO_SE_PARTE.test(comando)) return null;
    if (dentro && comando === "\\begin") {
      // El entorno completo es una sola pieza: sus & y \\ no parten el renglón.
      const fin = finDeEntorno(tex, i);
      if (fin < 0) return null;
      formula += tex.slice(i, fin);
      i = fin;
      dentro--;
      continue;
    }
    formula += comando;
    i += comando.length;
  }
  if (dentro) return null;
  cerrarFormula();
  if (!hayTexto || piezas.length < 2) return null;
  return piezas.map(({ contenido, ...p }) => p);
}

function finDeEntorno(tex, i) {
  const marca = /\\(begin|end)\s*\{[^}]*\}/g;
  marca.lastIndex = i;
  let nivel = 0;
  for (let m; (m = marca.exec(tex));) {
    nivel += m[1] === "begin" ? 1 : -1;
    if (nivel === 0) return marca.lastIndex;
  }
  return -1;
}

// ---------------------------------------------------------------- página (DOM)

// Dibuja `tex` como una sola fórmula y lo recuerda para poder ajustarlo después.
export function dibujarRenglon(nodo, tex) {
  nodo.dataset.tex = tex;
  delete nodo.dataset.ajustado;
  try {
    katex.render(tex, nodo, { displayMode: true, throwOnError: false });
  } catch {
    nodo.textContent = tex;
    nodo.classList.add("error-latex");
  }
}

// Baja la letra de `el` (hoy de `escala` em) hasta que `medir()` dé `ancho` o menos.
function achicar(el, escala, medir, ancho) {
  for (let i = 0; i < 4 && medir() > ancho + 1; i++) {
    escala *= (ancho / medir()) * 0.995;
    el.style.fontSize = `${escala}em`;
  }
}

function dibujarPartido(nodo, piezas) {
  const p = document.createElement("div");
  p.className = "renglon-partido";
  let unidad = null; // piezas que no se pueden separar (una fórmula y su coma)
  piezas.forEach((pieza, i) => {
    if (!unidad || !pieza.pegada) {
      // <wbr>: aquí se puede cortar aunque no haya espacio.
      if (unidad) p.append(pieza.espacio ? " " : document.createElement("wbr"));
      const caja = document.createElement("span");
      caja.className = "unidad";
      unidad = document.createElement("span");
      caja.append(unidad);
      p.append(caja);
    }
    const span = document.createElement("span");
    // Las {} de los lados conservan el espacio de = y × junto a una palabra.
    const tex = pieza.tipo === "palabra" ? pieza.tex
      : `\\displaystyle ${i > 0 ? "{}" : ""}${pieza.tex}${i < piezas.length - 1 ? "{}" : ""}`;
    katex.render(tex, span, { displayMode: false, throwOnError: true });
    unidad.append(span);
  });
  nodo.replaceChildren(p);
  for (const caja of p.children) {
    if (caja.className === "unidad") achicar(caja.firstChild, 1, () => caja.offsetWidth, p.clientWidth);
  }
}

function ajustarRenglon(nodo) {
  if (nodo.dataset.ajustado) dibujarRenglon(nodo, nodo.dataset.tex);
  const entera = nodo.querySelector(".katex-display");
  if (!entera || entera.scrollWidth <= entera.clientWidth + 1) return;
  nodo.dataset.ajustado = "si";
  const piezas = partirRenglon(nodo.dataset.tex);
  if (piezas) {
    try {
      dibujarPartido(nodo, piezas);
      return;
    } catch {
      dibujarRenglon(nodo, nodo.dataset.tex); // una pieza no se entiende sola: se achica entero
      nodo.dataset.ajustado = "si";
    }
  }
  const el = nodo.querySelector(".katex-display > .katex");
  if (!el) return;
  const caja = el.parentElement;
  achicar(el, LETRA_KATEX, () => caja.scrollWidth, caja.clientWidth);
}

// Ajusta los renglones de `raiz` (una tarjeta o todo el pizarrón) que no caben. La tarjeta ya
// debe estar en la página, porque se mide.
export function ajustarRenglones(raiz) {
  for (const nodo of raiz.querySelectorAll("[data-tex]")) ajustarRenglon(nodo);
}
